from task_agent.timing import build_timing

BASE_MS = 1767225600000


def event(kind, timestamp, *, turn="turn-a", cycle=1, **fields):
    return {
        "kind": kind,
        "created_at": f"2026-01-01T00:00:{timestamp:02d}Z",
        "turn_id": turn,
        "cycle_index": cycle,
        **fields,
    }


def task(status="COMPLETED", updated=10):
    return {
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": f"2026-01-01T00:00:{updated:02d}Z",
        "status": status,
    }


def test_completion_without_start_is_retained_as_unconfirmed_zero_span():
    result = build_timing([
        event("model_call_completed", 2, call_id="call-1", model="m"),
    ], task())

    assert len(result["requests"]) == 1
    request = result["requests"][0]
    assert request["duration_ms"] is None
    assert request["confirmed"] is False
    assert request["start"] == request["end"] == BASE_MS + 2_000
    assert result["spans"][0]["start"] == result["spans"][0]["end"]


def test_request_ids_and_cycles_are_isolated_by_turn():
    result = build_timing([
        event("model_call_started", 1, turn="turn-a", cycle=1, call_id="same"),
        event("model_call_completed", 2, turn="turn-a", cycle=1, call_id="same"),
        event("model_call_started", 5, turn="turn-b", cycle=1, call_id="same"),
        event("model_call_completed", 6, turn="turn-b", cycle=1, call_id="same"),
    ], task(updated=7))

    assert len({request["request_id"] for request in result["requests"]}) == 2
    assert len(result["cycles"]) == 2
    assert len({cycle["id"] for cycle in result["cycles"]}) == 2
    assert {cycle["turn_id"] for cycle in result["cycles"]} == {"turn-a", "turn-b"}
    assert all(cycle["end"] < BASE_MS + 7_000 for cycle in result["cycles"])


def test_timing_keeps_zero_duration_tool_and_real_gap_spans():
    result = build_timing([
        event("tool_call_planned", 2, tool_call_id="zero", tool_name="echo"),
        event("tool_call_started", 2, tool_call_id="zero", tool_name="echo"),
        event("tool_call_completed", 2, tool_call_id="zero", tool_name="echo", status="success", duration_ms=0),
        event("tool_call_planned", 6, turn="turn-b", cycle=2, tool_call_id="later", tool_name="echo"),
        event("tool_call_started", 6, turn="turn-b", cycle=2, tool_call_id="later", tool_name="echo"),
        event("tool_call_completed", 7, turn="turn-b", cycle=2, tool_call_id="later", tool_name="echo", status="success", duration_ms=1000),
    ], task(updated=10))

    zero = next(tool for tool in result["tools"] if tool["tool_call_id"] == "zero")
    assert zero["duration_ms"] == 0
    assert any(span["kind"] == "tool" and span["start"] == span["end"] for span in result["spans"])
    gap_kinds = {segment["kind"] for segment in result["segments"]}
    assert "startup" in gap_kinds
    assert "handoff" in gap_kinds
    assert "cycle_tail" in gap_kinds


def test_open_request_does_not_extend_cycle_to_task_end():
    result = build_timing([
        event("model_call_started", 3, call_id="open", model="m"),
    ], task(status="COMPLETED", updated=10))

    assert result["cycles"][0]["start"] == BASE_MS + 3_000
    assert result["cycles"][0]["end"] == BASE_MS + 3_000
    assert result["requests"][0]["confirmed"] is False
    assert result["requests"][0]["end"] == BASE_MS + 10_000


