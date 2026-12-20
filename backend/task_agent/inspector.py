"""Per-request LLM context and compaction inspector built from durable S1 records."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from .projection import event_time
from .usage import clean_usage, count as clean_count

CATEGORIES = ("system", "tools", "user", "assistant", "results", "summary", "unclassified")
_MAX_PREVIEW_CHARS = 240
_MAX_DETAIL_TEXT_CHARS = 120_000


def _iso_to_ms(value: Any) -> int | None:
    if isinstance(value, (int, float)):
        return int(value)
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return int(parsed.timestamp() * 1000)


def _estimate_text_tokens(text: str, model: str = "") -> int:
    if not text:
        return 0
    try:
        from vv_agent._token_counting import count_tokens

        counted = count_tokens(text, model=model)
        if isinstance(counted, int) and counted >= 0:
            return counted
    except Exception:
        pass
    cjk = sum(
        1 for ch in text
        if "\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f" or "\uff00" <= ch <= "\uffef"
    )
    return max(1, int(cjk * 1.5 + (len(text) - cjk) * 0.25))


def _resolve_model_window(model: str, snapshot: dict[str, Any]) -> int | None:
    for candidate in (
        snapshot.get("context_window"),
        (snapshot.get("model_settings") or {}).get("context_window") if isinstance(snapshot.get("model_settings"), dict) else None,
        (snapshot.get("model_settings") or {}).get("context_length") if isinstance(snapshot.get("model_settings"), dict) else None,
    ):
        val = clean_count(candidate)
        if val and val > 0:
            return val
    if not model:
        return None
    try:
        from vv_agent._token_counting import resolve_model_token_limits

        window, _ = resolve_model_token_limits(model)
        return clean_count(window)
    except Exception:
        return None


def _normalize_usage(raw_usage: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(raw_usage, dict):
        return None
    cleaned = clean_usage(raw_usage) if "cache_usage" in raw_usage else {
        "input_tokens": clean_count(raw_usage.get("input_tokens")),
        "output_tokens": clean_count(raw_usage.get("output_tokens")),
        "reasoning_tokens": clean_count(raw_usage.get("reasoning_tokens")),
        "cache_read_tokens": clean_count(raw_usage.get("cache_read_tokens") if raw_usage.get("cache_read_tokens") is not None else raw_usage.get("cached_tokens")),
    }
    if not cleaned:
        return None
    inp = cleaned.get("input_tokens")
    out = cleaned.get("output_tokens")
    cached = cleaned.get("cache_read_tokens")
    reasoning = cleaned.get("reasoning_tokens")
    if inp is None and out is None and cached is None and reasoning is None:
        return None
    uncached = (inp - cached) if (inp is not None and cached is not None and cached <= inp) else None
    total = (inp + out) if (inp is not None and out is not None) else None
    return {
        "input_tokens": inp,
        "output_tokens": out,
        "cached_tokens": cached,
        "uncached_input_tokens": uncached,
        "reasoning_tokens": reasoning,
        "total_tokens": total,
    }


def _extract_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                if isinstance(block.get("text"), str):
                    parts.append(block["text"])
                elif isinstance(block.get("content"), str):
                    parts.append(block["content"])
                elif block.get("type"):
                    parts.append(f"[{block.get('type')}]")
        return "\n".join(parts)
    if isinstance(content, dict):
        return json.dumps(content, ensure_ascii=False, default=str)
    return "" if content is None else str(content)


def _preview_text(text: str, limit: int = _MAX_PREVIEW_CHARS) -> str:
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[: max(0, limit - 1)].rstrip() + "…"


def _is_compaction_summary(message: dict[str, Any], text: str) -> bool:
    meta = message.get("metadata")
    if isinstance(meta, dict):
        if meta.get("compaction_summary") or meta.get("is_compaction_summary") or meta.get("kind") == "compaction_summary":
            return True
        vv_meta = meta.get("vv_session")
        if isinstance(vv_meta, dict) and (vv_meta.get("compaction_summary") or vv_meta.get("kind") == "compaction_summary"):
            return True
    name = str(message.get("name") or "").lower()
    if "compaction" in name or "summary" == name:
        return True
    trimmed = text.lstrip()
    markers = (
        "<compaction_summary",
        "<conversation_summary",
        "[compaction summary]",
        "## conversation summary",
        "previous conversation summary",
        "summary of previous conversation",
    )
    lower_head = trimmed[:120].lower()
    return any(lower_head.startswith(marker) for marker in markers)


def _classify_message(message: dict[str, Any], text: str) -> str:
    if _is_compaction_summary(message, text):
        return "summary"
    role = str(message.get("role") or "").lower()
    if role in {"system", "developer"}:
        return "system"
    if role == "tool":
        return "results"
    content = message.get("content")
    if isinstance(content, list) and content and all(
        isinstance(item, dict) and str(item.get("type") or "").lower() in {"tool_result", "tool-result"}
        for item in content
    ):
        return "results"
    if role == "assistant":
        return "assistant"
    if role == "user":
        return "user"
    return "unclassified"


def _analyze_request_context(request: dict[str, Any], model: str) -> tuple[dict[str, int], list[dict[str, Any]]]:
    totals = {cat: 0 for cat in CATEGORIES}
    items: list[dict[str, Any]] = []

    def add_item(
        category: str,
        role: str,
        raw_text: str,
        *,
        preview: str | None = None,
        tool_name: str | None = None,
        tool_call_id: str | None = None,
        tool_calls_count: int = 0,
    ) -> None:
        tokens = _estimate_text_tokens(raw_text, model=model)
        totals[category] = totals.get(category, 0) + tokens
        entry: dict[str, Any] = {
            "index": len(items),
            "category": category,
            "role": role,
            "estimated_tokens": tokens,
            "preview": preview if preview is not None else _preview_text(raw_text),
        }
        if tool_name:
            entry["tool_name"] = tool_name
        if tool_call_id:
            entry["tool_call_id"] = tool_call_id
        if tool_calls_count > 0:
            entry["tool_calls_count"] = tool_calls_count
        items.append(entry)

    # Top-level system / instructions fields if present outside messages.
    for sys_key in ("system", "instructions"):
        sys_val = request.get(sys_key)
        if sys_val:
            sys_text = _extract_text(sys_val)
            if sys_text.strip():
                add_item("system", "system", sys_text)

    # Tool definitions.
    tools = request.get("tools")
    if isinstance(tools, list) and tools:
        tool_names = []
        for tool in tools:
            if not isinstance(tool, dict):
                continue
            fn = tool.get("function") if isinstance(tool.get("function"), dict) else tool
            name = fn.get("name") or tool.get("name")
            if isinstance(name, str) and name:
                tool_names.append(name)
        tools_json = json.dumps(tools, ensure_ascii=False, default=str)
        preview = f"{len(tools)} tools" + (f": {', '.join(tool_names[:8])}" if tool_names else "")
        if len(tool_names) > 8:
            preview += f" (+{len(tool_names) - 8})"
        add_item("tools", "tools", tools_json, preview=_preview_text(preview))

    # Messages list.
    messages = request.get("messages")
    if isinstance(messages, list):
        for msg in messages:
            if not isinstance(msg, dict):
                continue
            role = str(msg.get("role") or "unknown")
            text = _extract_text(msg.get("content"))
            reasoning = msg.get("reasoning_content")
            tool_calls = msg.get("tool_calls") if isinstance(msg.get("tool_calls"), list) else []
            parts = [text] if text else []
            if isinstance(reasoning, str) and reasoning:
                parts.append(reasoning)
            if tool_calls:
                parts.append(json.dumps(tool_calls, ensure_ascii=False, default=str))
            raw_combined = "\n".join(parts)
            category = _classify_message(msg, text)
            tool_name = msg.get("name") if isinstance(msg.get("name"), str) else None
            tool_call_id = msg.get("tool_call_id") if isinstance(msg.get("tool_call_id"), str) else None
            preview = _preview_text(text) if text.strip() else ""
            if not preview and tool_calls:
                call_names = [
                    (tc.get("function") or {}).get("name") or tc.get("name") or "tool"
                    for tc in tool_calls if isinstance(tc, dict)
                ]
                preview = _preview_text("Tool calls: " + ", ".join(str(n) for n in call_names))
            elif not preview and isinstance(reasoning, str) and reasoning.strip():
                preview = _preview_text(reasoning)
            add_item(
                category,
                role,
                raw_combined,
                preview=preview,
                tool_name=tool_name,
                tool_call_id=tool_call_id,
                tool_calls_count=len(tool_calls),
            )

    estimated_total = sum(totals.values())
    composition = {**totals, "estimated_total": estimated_total}
    return composition, items


def _sanitize_value(value: Any, *, max_chars: int = _MAX_DETAIL_TEXT_CHARS) -> tuple[Any, bool]:
    truncated = False
    if isinstance(value, str):
        if len(value) > max_chars:
            return value[:max_chars] + f"\n... [truncated {len(value) - max_chars} chars]", True
        return value, False
    if isinstance(value, list):
        out = []
        for item in value:
            clean, item_trunc = _sanitize_value(item, max_chars=max_chars)
            truncated = truncated or item_trunc
            out.append(clean)
        return out, truncated
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            key_lower = str(k).lower()
            if any(secret in key_lower for secret in ("api_key", "authorization", "secret", "password", "token_secret")):
                out[k] = "[redacted]"
                continue
            clean, val_trunc = _sanitize_value(v, max_chars=max_chars)
            truncated = truncated or val_trunc
            out[k] = clean
        return out, truncated
    return value, False


def _requests_from_s1(
    task_root: Path,
    tid: str,
    *,
    request_key: str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any] | None]:
    ledger_path = task_root / "sessions-s1.db"
    if not ledger_path.is_file():
        return [], [], None

    from .session_storage import open_session_store
    from vv_agent.kernel._sql import Conflict
    from vv_agent.session.projection import hydrate_record_payload, hydration_for_session_store
    from vv_agent.session.runtime import model_usage

    try:
        with open_session_store(task_root) as session_store:
            _, records, _ = session_store.read_state(tid)
            hydration = hydration_for_session_store(session_store, tid)
            hydrated_records = [
                (stored, hydrate_record_payload(stored, hydration))
                for stored in records
            ]
    except Conflict as error:
        if str(error) in {"session or cursor not found", "session not found in tenant"}:
            return [], [], None
        raise

    plans: dict[tuple[str, int], dict[str, Any]] = {}
    requests_by_key: dict[str, dict[str, Any]] = {}
    request_order: list[str] = []
    raw_requests: dict[str, dict[str, Any]] = {}
    raw_responses: dict[str, Any] = {}
    compactions: list[dict[str, Any]] = []
    primary_keys_seen: list[str] = []
    pending_compactions: list[dict[str, Any]] = []

    for stored, payload in hydrated_records:
        record = stored.record
        ts_iso = event_time(stored.created_ms / 1000)

        if record.kind == "boundary_recorded" and isinstance(payload, dict):
            stage = payload.get("stage")
            if stage == "memory_completed":
                data = payload.get("data") or {}
                ev = data.get("event") if isinstance(data, dict) else {}
                meta = ev.get("metadata") if isinstance(ev, dict) and isinstance(ev.get("metadata"), dict) else {}
                failed = bool(meta.get("compaction_error"))
                comp = {
                    "id": f"s1:compaction:{record.record_id}:{stored.seq}",
                    "turn_id": record.turn_id,
                    "cycle": ev.get("cycle_index") if isinstance(ev, dict) else None,
                    "created_at": ts_iso,
                    "status": "failed" if failed else "completed",
                    "before_request_key": primary_keys_seen[-1] if primary_keys_seen else None,
                    "after_request_key": None,
                    "replaced_message_count": clean_count(meta.get("replaced_message_count")),
                }
                compactions.append(comp)
                if not failed:
                    pending_compactions.append(comp)
            continue

        if not record.kind.startswith("op_") or record.operation_id is None or record.attempt is None:
            continue

        op_key = (record.operation_id, record.attempt)
        if record.kind == "op_planned" and isinstance(payload, dict):
            plans[op_key] = payload
        elif record.kind == "op_prepared" and isinstance(payload, dict) and op_key in plans:
            plans[op_key] = {
                **plans[op_key],
                "request": payload.get("request", plans[op_key].get("request")),
                "tool": payload.get("tool", plans[op_key].get("tool")),
            }

        plan = plans.get(op_key)
        if not isinstance(plan, dict) or plan.get("op_kind") != "model":
            continue

        req = plan.get("request") if isinstance(plan.get("request"), dict) else {}
        metadata = req.get("metadata") if isinstance(req.get("metadata"), dict) else {}
        vv_session = metadata.get("vv_session") if isinstance(metadata.get("vv_session"), dict) else {}
        purpose = str(plan.get("purpose") or "primary")
        cycle = vv_session.get("cycle_index")
        if cycle is None and purpose not in {"compaction", "session_memory"}:
            tail = str(record.operation_id).rsplit("/", 1)[-1]
            if tail.isdigit():
                cycle = int(tail)
        model_name = str(req.get("model") or "")
        backend = (
            vv_session.get("model_binding", {}).get("backend")
            if isinstance(vv_session.get("model_binding"), dict)
            else None
        ) or plan.get("provider_binding")

        rkey = f"{record.turn_id}:{record.operation_id}:{record.attempt}"
        if rkey not in requests_by_key:
            composition, items = _analyze_request_context(req, model_name)
            entry = {
                "key": rkey,
                "seq": len(request_order) + 1,
                "turn_id": record.turn_id,
                "operation_id": record.operation_id,
                "call_id": f"{record.operation_id}/{record.attempt}",
                "attempt": record.attempt,
                "cycle": cycle,
                "purpose": purpose,
                "model": model_name or None,
                "backend": backend,
                "outcome": "running",
                "started_at": ts_iso,
                "completed_at": None,
                "duration_ms": None,
                "usage": None,
                "error_code": None,
                "composition": composition,
                "items": items,
                "estimated": True,
            }
            requests_by_key[rkey] = entry
            request_order.append(rkey)
            if request_key == rkey:
                raw_requests[rkey] = req
            if purpose == "primary":
                primary_keys_seen.append(rkey)
                if pending_compactions:
                    for comp in pending_compactions:
                        comp["after_request_key"] = rkey
                    pending_compactions.clear()
        elif record.kind == "op_prepared":
            composition, items = _analyze_request_context(req, model_name)
            requests_by_key[rkey]["composition"] = composition
            requests_by_key[rkey]["items"] = items
            if request_key == rkey:
                raw_requests[rkey] = req

        entry = requests_by_key[rkey]
        if record.kind == "op_started":
            entry["started_at"] = ts_iso
        elif record.kind == "op_completed" and isinstance(payload, dict):
            entry["completed_at"] = ts_iso
            start_ms = _iso_to_ms(entry.get("started_at"))
            end_ms = stored.created_ms
            if start_ms is not None and end_ms is not None:
                entry["duration_ms"] = max(0, end_ms - start_ms)
            result = payload.get("result") if isinstance(payload.get("result"), dict) else {}
            if not payload.get("execution_started", True):
                entry["outcome"] = "failed"
                entry["error_code"] = result.get("error_code") or "not_executed"
            elif result.get("error_code"):
                entry["outcome"] = "failed"
                entry["error_code"] = result.get("error_code")
            else:
                entry["outcome"] = "completed"
            raw_usage = payload.get("usage")
            if isinstance(raw_usage, dict):
                if isinstance(raw_usage.get("cache_usage"), dict):
                    usage_dict = raw_usage
                else:
                    projected_usage = model_usage(raw_usage)
                    usage_dict = projected_usage.to_dict() if hasattr(projected_usage, "to_dict") else raw_usage
                entry["usage"] = _normalize_usage(usage_dict)
            if request_key == rkey:
                raw_responses[rkey] = result
        elif record.kind == "op_unknown":
            entry["completed_at"] = ts_iso
            entry["outcome"] = "failed"
            entry["error_code"] = "model_outcome_unknown"

    requests = [requests_by_key[k] for k in request_order]
    selected_detail = None
    if request_key and request_key in requests_by_key:
        raw_req = raw_requests.get(request_key, {})
        raw_res = raw_responses.get(request_key)
        clean_messages, trunc_m = _sanitize_value(raw_req.get("messages") or [])
        clean_tools, trunc_t = _sanitize_value(raw_req.get("tools") or [])
        clean_response, trunc_r = _sanitize_value(raw_res) if raw_res is not None else (None, False)
        selected_detail = {
            "key": request_key,
            "model": requests_by_key[request_key].get("model"),
            "messages": clean_messages,
            "tools": clean_tools,
            "response": clean_response,
            "truncated": bool(trunc_m or trunc_t or trunc_r),
        }

    return requests, compactions, selected_detail


def _requests_from_events(events: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    models: dict[tuple[Any, Any, Any], dict[str, Any]] = {}
    order: list[tuple[Any, Any, Any]] = []
    compactions: list[dict[str, Any]] = []
    primary_keys_seen: list[str] = []
    pending_compactions: list[dict[str, Any]] = []

    for ev in events:
        kind = ev.get("kind")
        if kind == "memory_compact_completed":
            comp = {
                "id": ev.get("id") or f"ev:compaction:{len(compactions) + 1}",
                "turn_id": ev.get("turn_id"),
                "cycle": ev.get("cycle"),
                "created_at": ev.get("created_at"),
                "status": "failed" if ev.get("compaction_failed") else "completed",
                "before_request_key": primary_keys_seen[-1] if primary_keys_seen else None,
                "after_request_key": None,
                "replaced_message_count": None,
            }
            compactions.append(comp)
            if comp["status"] == "completed":
                pending_compactions.append(comp)
            continue

        if kind not in {"model_started", "model_success", "model_failure"}:
            continue

        key = (ev.get("turn_id"), ev.get("call_id") or ev.get("operation_id"), ev.get("attempt", 1))
        operation = str(ev.get("operation") or "agent_cycle")
        purpose = "compaction" if "compact" in operation else ("session_memory" if "memory" in operation else "primary")
        rkey = f"{ev.get('turn_id')}:{ev.get('operation_id') or ev.get('call_id')}:{ev.get('attempt', 1)}"

        if key not in models:
            models[key] = {
                "key": rkey,
                "seq": len(order) + 1,
                "turn_id": ev.get("turn_id"),
                "operation_id": ev.get("operation_id"),
                "call_id": ev.get("call_id"),
                "attempt": ev.get("attempt", 1),
                "cycle": ev.get("cycle"),
                "purpose": purpose,
                "model": ev.get("model"),
                "backend": ev.get("backend"),
                "outcome": "running",
                "started_at": ev.get("created_at"),
                "completed_at": None,
                "duration_ms": None,
                "usage": None,
                "error_code": None,
                "composition": None,
                "items": [],
                "estimated": False,
            }
            order.append(key)
            if purpose == "primary":
                primary_keys_seen.append(rkey)
                if pending_compactions:
                    for comp in pending_compactions:
                        comp["after_request_key"] = rkey
                    pending_compactions.clear()

        entry = models[key]
        if ev.get("model"):
            entry["model"] = ev.get("model")
        if ev.get("backend"):
            entry["backend"] = ev.get("backend")
        if ev.get("cycle") is not None:
            entry["cycle"] = ev.get("cycle")
        if kind == "model_started":
            entry["started_at"] = ev.get("created_at")
        else:
            entry["completed_at"] = ev.get("created_at")
            entry["outcome"] = "completed" if kind == "model_success" else "failed"
            entry["error_code"] = ev.get("error_code")
            start_ms = _iso_to_ms(entry.get("started_at"))
            end_ms = _iso_to_ms(entry.get("completed_at"))
            if start_ms is not None and end_ms is not None:
                entry["duration_ms"] = max(0, end_ms - start_ms)
            if isinstance(ev.get("usage"), dict):
                entry["usage"] = _normalize_usage(ev.get("usage"))

    return [models[k] for k in order], compactions


def build_task_inspector(
    task_root: Path,
    store: Any,
    task: dict[str, Any],
    *,
    request_key: str | None = None,
) -> dict[str, Any]:
    """Assemble per-request context composition, usage, and compaction ledger for Task Insights."""
    tid = task["tid"]
    snapshot = task.get("config_snapshot") if isinstance(task.get("config_snapshot"), dict) else {}
    events = store.events(tid)

    requests, compactions, selected_detail = _requests_from_s1(task_root, tid, request_key=request_key)
    source = "s1_ledger"
    if not requests:
        requests, compactions = _requests_from_events(events)
        source = "events" if requests else "none"
    else:
        # Backfill missing usage from store.events if any request lacked usage in S1.
        event_requests, event_compactions = _requests_from_events(events)
        by_call = {(r.get("turn_id"), r.get("call_id"), r.get("attempt")): r for r in event_requests}
        for req in requests:
            if req.get("usage") is None:
                matched = by_call.get((req.get("turn_id"), req.get("call_id"), req.get("attempt")))
                if matched and matched.get("usage") is not None:
                    req["usage"] = matched["usage"]
        if not compactions and event_compactions:
            compactions = event_compactions

    model_window = _resolve_model_window(str(task.get("model") or ""), snapshot)
    return {
        "task_id": tid,
        "source": source,
        "model": task.get("model"),
        "context_window": model_window,
        "requests": requests,
        "compactions": compactions,
        "selected_request_detail": selected_detail,
    }
