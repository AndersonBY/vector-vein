from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from task_agent.inspector import build_task_inspector
from task_agent.service import TaskAgentService
from task_agent.store import BusinessStore


def _make_task(store: BusinessStore, tid: str = "task_ins_1", title: str = "Original Title") -> dict:
    task = {
        "tid": tid,
        "thread_id": tid,
        "title": title,
        "goal": "Analyze codebase",
        "status": "COMPLETED",
        "current_turn_id": f"{tid}/turn/t1",
        "model_provider": "openai",
        "model": "gpt-4o",
        "reasoning_effort": "medium",
        "config_snapshot": {"context_window": 128000, "agent_profile": {"agent_id": "general", "name": "General"}},
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
        "project_id": None,
    }
    store.create_task(task)
    return store.get_task(tid)


def test_rename_task_validates_and_updates(tmp_path):
    service = TaskAgentService(tmp_path, data_path=tmp_path)
    _make_task(service.store, "task_rename_1", "Old Title")
    try:
        result = service.rename_task({"task_id": "task_rename_1", "title": "  New   Refined\nTitle  "})
        assert result["task"]["title"] == "New Refined Title"
        assert service.store.get_task("task_rename_1")["title"] == "New Refined Title"

        with pytest.raises(ValueError):
            service.rename_task({"task_id": "task_rename_1", "title": "   "})
        with pytest.raises(ValueError):
            service.rename_task({"task_id": "task_rename_1", "title": "x" * 161})
        with pytest.raises(KeyError):
            service.rename_task({"task_id": "missing_task", "title": "Valid"})
    finally:
        service.stop()


def test_task_inspector_event_fallback_honestly_omits_unmeasured_composition(tmp_path):
    store = BusinessStore(tmp_path / "business.db")
    task = _make_task(store, "task_ev_only")
    with store.connect() as conn:
        events = [
            {
                "id": "e1",
                "turn_id": "t1",
                "kind": "model_started",
                "call_id": "op1/1",
                "operation_id": "op1",
                "attempt": 1,
                "cycle": 1,
                "operation": "agent_cycle",
                "model": "gpt-4o",
                "backend": "openai",
                "created_at": "2026-01-01T00:00:01+00:00",
            },
            {
                "id": "e2",
                "turn_id": "t1",
                "kind": "model_success",
                "call_id": "op1/1",
                "operation_id": "op1",
                "attempt": 1,
                "cycle": 1,
                "operation": "agent_cycle",
                "model": "gpt-4o",
                "backend": "openai",
                "usage": {"input_tokens": 2400, "output_tokens": 350, "cache_read_tokens": 1200, "reasoning_tokens": 40},
                "created_at": "2026-01-01T00:00:03+00:00",
            },
        ]
        for idx, ev in enumerate(events, start=1):
            conn.execute(
                "INSERT INTO task_events VALUES(?,?,?,?,?)",
                ("task_ev_only", ev["id"], idx, 0, json.dumps(ev)),
            )

    payload = build_task_inspector(tmp_path, store, task)
    assert payload["source"] == "events"
    assert payload["context_window"] == 128000
    assert len(payload["requests"]) == 1
    req = payload["requests"][0]
    assert req["composition"] is None
    assert req["estimated"] is False
    assert req["usage"] == {
        "input_tokens": 2400,
        "output_tokens": 350,
        "cached_tokens": 1200,
        "uncached_input_tokens": 1200,
        "reasoning_tokens": 40,
        "total_tokens": 2750,
    }
    assert req["duration_ms"] == 2000


def test_task_inspector_s1_ledger_extracts_categories_compaction_and_detail(tmp_path, monkeypatch):
    store = BusinessStore(tmp_path / "business.db")
    task = _make_task(store, "task_s1_1")
    (tmp_path / "sessions-s1.db").write_bytes(b"")

    def make_stored(seq: int, kind: str, created_ms: int, payload: dict, *, op_id: str | None = None, attempt: int | None = None):
        rec = SimpleNamespace(
            record_id=f"rec_{seq}",
            kind=kind,
            turn_id="turn_1",
            operation_id=op_id,
            attempt=attempt,
        )
        return SimpleNamespace(seq=seq, created_ms=created_ms, record=rec, _payload=payload)

    records = [
        make_stored(
            1,
            "op_planned",
            1_700_000_001_000,
            {
                "op_kind": "model",
                "purpose": "primary",
                "provider_binding": "openai",
                "request": {
                    "model": "gpt-4o",
                    "metadata": {"vv_session": {"cycle_index": 1}},
                    "tools": [{"type": "function", "function": {"name": "read_file", "description": "Read workspace file"}}],
                    "messages": [
                        {"role": "system", "content": "You are an engineering assistant."},
                        {"role": "user", "content": "Inspect architecture and summarize."},
                        {"role": "assistant", "content": "Reading the main module now.", "tool_calls": [{"id": "tc1", "function": {"name": "read_file", "arguments": "{}"}}]},
                        {"role": "tool", "name": "read_file", "tool_call_id": "tc1", "content": "def main(): return 42"},
                    ],
                },
            },
            op_id="model/1",
            attempt=1,
        ),
        make_stored(2, "op_started", 1_700_000_001_200, {}, op_id="model/1", attempt=1),
        make_stored(
            3,
            "op_completed",
            1_700_000_003_200,
            {
                "execution_started": True,
                "result": {"content": "Summary ready.", "reasoning_content": "Checked main()"},
                "usage": {
                    "prompt_tokens": 1800,
                    "completion_tokens": 220,
                    "prompt_tokens_details": {"cached_tokens": 600},
                },
            },
            op_id="model/1",
            attempt=1,
        ),
        make_stored(
            4,
            "boundary_recorded",
            1_700_000_004_000,
            {
                "stage": "memory_completed",
                "data": {"event": {"cycle_index": 1, "metadata": {"replaced_message_count": 3}}},
            },
        ),
        make_stored(
            5,
            "op_planned",
            1_700_000_005_000,
            {
                "op_kind": "model",
                "purpose": "primary",
                "provider_binding": "openai",
                "request": {
                    "model": "gpt-4o",
                    "metadata": {"vv_session": {"cycle_index": 2}},
                    "messages": [
                        {"role": "system", "content": "You are an engineering assistant."},
                        {"role": "user", "metadata": {"compaction_summary": True}, "content": "<compaction_summary>Earlier steps condensed.</compaction_summary>"},
                        {"role": "user", "content": "Continue with tests."},
                    ],
                },
            },
            op_id="model/2",
            attempt=1,
        ),
        make_stored(
            6,
            "op_completed",
            1_700_000_006_500,
            {
                "execution_started": True,
                "result": {"content": "Tests done."},
                "usage": {"input_tokens": 900, "output_tokens": 110},
            },
            op_id="model/2",
            attempt=1,
        ),
    ]

    class FakeSessionStore:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read_state(self, _sid):
            return None, records, None

    import task_agent.session_storage as session_storage_mod
    import vv_agent.session.projection as vv_proj

    monkeypatch.setattr(session_storage_mod, "open_session_store", lambda _root: FakeSessionStore())
    monkeypatch.setattr(vv_proj, "hydration_for_session_store", lambda _s, _sid: object())
    monkeypatch.setattr(vv_proj, "hydrate_record_payload", lambda stored, _h: stored._payload)

    payload = build_task_inspector(tmp_path, store, task, request_key="turn_1:model/1:1")
    assert payload["source"] == "s1_ledger"
    assert len(payload["requests"]) == 2
    first, second = payload["requests"]
    assert first["composition"]["system"] > 0
    assert first["composition"]["tools"] > 0
    assert first["composition"]["user"] > 0
    assert first["composition"]["assistant"] > 0
    assert first["composition"]["results"] > 0
    assert first["composition"]["estimated_total"] == sum(
        first["composition"][k] for k in ("system", "tools", "user", "assistant", "results", "summary", "unclassified")
    )
    assert first["usage"]["input_tokens"] == 1800
    assert first["usage"]["cached_tokens"] == 600
    assert first["usage"]["uncached_input_tokens"] == 1200
    assert second["composition"]["summary"] > 0
    assert len(payload["compactions"]) == 1
    assert payload["compactions"][0]["before_request_key"] == "turn_1:model/1:1"
    assert payload["compactions"][0]["after_request_key"] == "turn_1:model/2:1"
    assert payload["compactions"][0]["replaced_message_count"] == 3
    assert payload["selected_request_detail"]["key"] == "turn_1:model/1:1"
    assert len(payload["selected_request_detail"]["messages"]) == 4


def test_task_inspector_token_counting_fails_fast_without_heuristic_fallback(monkeypatch):
    import task_agent.inspector as inspector_mod

    monkeypatch.setattr(inspector_mod, "count_tokens", lambda _text, model="": (_ for _ in ()).throw(RuntimeError("tokenizer broken")))
    with pytest.raises(RuntimeError, match="tokenizer broken"):
        inspector_mod._estimate_text_tokens("hello world", model="gpt-4o")

    monkeypatch.setattr(inspector_mod, "count_tokens", lambda _text, model="": -1)
    with pytest.raises(ValueError, match="Invalid token count"):
        inspector_mod._estimate_text_tokens("hello world", model="gpt-4o")

    monkeypatch.setattr(inspector_mod, "resolve_model_token_limits", lambda _model: (_ for _ in ()).throw(RuntimeError("catalog broken")))
    with pytest.raises(RuntimeError, match="catalog broken"):
        inspector_mod._resolve_model_window("gpt-4o", {})
