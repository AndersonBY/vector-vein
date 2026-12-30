"""Small product projections of public App Server RunEvent v6 values."""
from __future__ import annotations

from datetime import datetime, timezone
import json


def event_time(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat() if isinstance(value, (int, float)) else value


def project_event(event: dict) -> dict | None:
    kind = event["type"]
    common = {
        "id": event["event_id"], "turn_id": event["run_id"], "kind": kind,
        "created_at": event_time(event["created_at"]), "cycle": event.get("cycle_index"),
    }
    if kind == "diagnostic" and event.get("code") == "cycle_llm_response":
        details = event.get("details", {})
        text = details.get("assistant_message", "")
        reasoning = details.get("reasoning_content")
        if not text and not reasoning:
            return None
        return {**common, "kind": "assistant", "text": text, "reasoning_content": reasoning}
    if kind in {"reasoning_delta", "assistant_delta"}:
        delta = event.get("delta", "")
        if not isinstance(delta, str) or not delta:
            return None
        return {**common, "kind": "reasoning" if kind == "reasoning_delta" else "assistant_delta", "text": delta, "final": False}
    if kind in {"tool_call_planned", "tool_call_started", "tool_call_completed"}:
        data = {key: event.get(key) for key in (
            "tool_name", "tool_call_id", "arguments", "status", "duration_ms", "error_code",
        ) if key in event}
        if kind == "tool_call_completed":
            data["result"] = event.get("metadata", {}).get("tool_result")
            data["result_event_id"] = event["event_id"]
        return {**common, **data}
    if kind in {"sub_run_started", "sub_run_completed"}:
        return {**common, **{key: event.get(key) for key in (
            "parent_tool_call_id", "child_session_id", "status", "final_output", "error",
        )}}
    if kind in {"model_call_started", "model_call_failed", "model_call_completed"}:
        from .usage import clean_usage
        return {**common, "kind": "model_started" if kind == "model_call_started" else ("model_failure" if kind == "model_call_failed" else "model_success"),
                "call_id": event["call_id"], "operation_id": event["operation_id"], "attempt": event.get("attempt", 1),
                "operation": event.get("operation"), "usage": clean_usage(event.get("usage")),
                "error_code": event.get("error_code"), "outcome": event.get("outcome"),
                "model": event.get("model"), "backend": event.get("backend")}
    if kind == "run_completed":
        return {**common, "kind": "final", "text": event.get("final_output"), "status": event.get("status")}
    if kind == "run_failed":
        return {**common, "kind": "error", "text": event.get("error", ""), "status": "failed"}
    if kind == "host_interaction_requested":
        return {**common, "kind": "question", "text": event.get("prompt", "")}
    if kind in {"approval_requested", "approval_resolved"}:
        return {**common, **{key: event.get(key) for key in ("request_id", "tool_name", "tool_call_id", "message", "action")},
                "arguments": event.get("metadata", {}).get("arguments", {})}
    if kind in {"memory_compact_started", "memory_compact_completed"}:
        import re
        metadata = event.get("metadata") or {}
        return {**common, "compaction_requests": [value for value in metadata.get("requested_by", []) if isinstance(value, str) and re.fullmatch(r"compaction/[0-9a-f]{64}", value)][:16],
                "compaction_failed": bool(metadata.get("compaction_error"))}
    if kind == "diagnostic" and event.get("code") == "context_compaction_failed":
        import re
        return {**common, "kind": "context_compaction_failed", "compaction_failed": True,
                "compaction_requests": [value for value in (event.get("details") or {}).get("request_ids", []) if isinstance(value, str) and re.fullmatch(r"compaction/[0-9a-f]{64}", value)][:16]}
    if kind == "run_cancelled":
        return common
    return None


def build_timeline(events: list[dict]) -> tuple[list[dict], list[dict]]:
    timeline = []
    tools = {}
    todos = []
    children = {}
    last_assistant = {}
    last_reasoning = {}
    models = {}
    for event in events:
        kind = event["kind"]
        turn = event["turn_id"]
        if kind in {"sub_run_started", "sub_run_completed"}:
            key = (turn, event["child_session_id"])
            if key not in children:
                children[key] = {**event, "kind": "sub_agent"}
                timeline.append(children[key])
            children[key].update({k: v for k, v in event.items() if k not in {"id", "created_at", "kind"}})
            if kind == "sub_run_started":
                children[key]["started_at"] = event.get("created_at")
            elif kind == "sub_run_completed":
                children[key]["completed_at"] = event.get("created_at")
                children[key]["duration_ms"] = children[key].get("duration_ms") or _duration_ms(
                    children[key].get("started_at"), children[key].get("completed_at"),
                )
        elif kind.startswith("tool_call_"):
            key = (turn, event["tool_call_id"])
            if key not in tools:
                tools[key] = {**event, "kind": "tool", "status": "pending"}
                timeline.append(tools[key])
            tool = tools[key]
            tool.update({k: v for k, v in event.items() if k not in {"id", "created_at", "kind"}})
            if kind == "tool_call_planned":
                tool.setdefault("planned_at", event.get("created_at"))
            elif kind == "tool_call_started":
                tool["started_at"] = event.get("created_at")
            elif kind == "tool_call_completed":
                tool["completed_at"] = event.get("created_at")
                if tool.get("duration_ms") is None:
                    tool["duration_ms"] = _duration_ms(tool.get("started_at"), tool.get("completed_at"))
            if kind == "tool_call_started":
                tool["status"] = "running"
            if kind == "tool_call_completed" and event.get("status") == "success" and event["tool_name"] == "todo_write":
                todos = tool.get("arguments", {}).get("todos", [])
        elif kind == "reasoning":
            key = (turn, event.get("cycle"))
            previous = last_reasoning.get(key)
            if previous is None:
                previous = {**event, "kind": "reasoning", "text": event.get("text", ""), "final": bool(event.get("final"))}
                if event.get("source") == "durable":
                    assistant_index = next((index for index, item in enumerate(timeline)
                                            if item.get("kind") == "assistant" and item.get("turn_id") == turn
                                            and item.get("cycle") == event.get("cycle")), None)
                    if assistant_index is None:
                        timeline.append(previous)
                    else:
                        timeline.insert(assistant_index, previous)
                else:
                    timeline.append(previous)
                last_reasoning[key] = previous
            else:
                if event.get("source") == "durable":
                    previous["text"] = event.get("text", "")
                    previous["source"] = "durable"
                elif previous.get("source") != "durable" and event.get("text") and event.get("text") != previous.get("text"):
                    previous["text"] = previous.get("text", "") + event.get("text", "")
                previous["final"] = previous.get("final", False) or bool(event.get("final"))
        elif kind == "assistant_delta":
            previous = last_assistant.get(turn)
            if previous is None:
                previous = {**event, "kind": "assistant", "text": event.get("text", ""), "final": False}
                timeline.append(previous)
                last_assistant[turn] = previous
            else:
                previous["text"] = previous.get("text", "") + event.get("text", "")
        elif kind in {"assistant", "final"}:
            text = event.get("text")
            reasoning_content = event.get("reasoning_content")
            if isinstance(reasoning_content, str) and reasoning_content:
                reasoning_key = (turn, event.get("cycle"))
                if reasoning_key not in last_reasoning:
                    reasoning = {**event, "kind": "reasoning", "text": reasoning_content, "final": True}
                    timeline.append(reasoning)
                    last_reasoning[reasoning_key] = reasoning
            if text is None or text == "":
                continue
            if kind == "final" and last_assistant.get(turn, {}).get("text") == text:
                last_assistant[turn]["final"] = True
                continue
            response = {**event, "kind": "assistant", "final": kind == "final"}
            previous = last_assistant.get(turn)
            if previous is not None and (previous.get("text") == text or text.startswith(previous.get("text", ""))):
                previous["text"] = text
                previous["final"] = kind == "final"
            else:
                timeline.append(response)
                last_assistant[turn] = response
            if kind == "final":
                for key, reasoning in reversed(list(last_reasoning.items())):
                    if key[0] == turn:
                        reasoning["final"] = True
                        break
        elif kind in {"model_started", "model_failure", "model_success"}:
            key = (turn, event.get("call_id"), event.get("attempt", 1))
            model = models.get(key)
            if model is None:
                model = {**event, "kind": kind}
                models[key] = model
                timeline.append(model)
            model.update({k: v for k, v in event.items() if k not in {"id", "created_at", "kind"}})
            if kind == "model_started":
                model["started_at"] = event.get("created_at")
            else:
                model["kind"] = kind
                model["completed_at"] = event.get("created_at")
                model["duration_ms"] = model.get("duration_ms") or _duration_ms(model.get("started_at"), model.get("completed_at"))
        elif kind not in {"model_failure", "model_success", "model_started"}:
            timeline.append(event)
    command_states = {}
    command_tools = []
    for tool in tools.values():
        if tool.get("tool_name") not in {"bash", "check_background_command", "stop_background_command"}:
            continue
        result = tool.get("result") or {}
        if result.get("truncated"):
            continue
        try:
            payload = json.loads(result.get("preview", ""))
        except (ValueError, TypeError):
            continue
        if not isinstance(payload, dict):
            continue
        session = payload.get("session_id") or (tool.get("arguments") or {}).get("session_id")
        status = payload.get("status")
        if isinstance(session, str) and status in {"running", "stopping", "unknown", "completed", "failed", "timeout", "stopped"}:
            key = (tool["turn_id"], session)
            command_states[key] = status
            command_tools.append((key, tool))
    ended_turns = {event["turn_id"] for event in events if event["kind"] in {"final", "error", "run_cancelled"}}
    for key, tool in command_tools:
        tool["command_status"] = command_states[key]
        if key[0] in ended_turns and tool["command_status"] in {"running", "stopping"}:
            tool["command_status"] = "unknown"
            tool["command_status_reason"] = "turn_ended_without_terminal_observation"
    return timeline, todos


def _duration_ms(start, end) -> int | None:
    if not isinstance(start, str) or not isinstance(end, str):
        return None
    try:
        value = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() * 1000
    except ValueError:
        return None
    return max(0, round(value))


def durable_reasoning_events(session_store, session_id: str) -> list[dict]:
    """Read completed per-cycle reasoning from vv-agent's signed S1 records."""
    from vv_agent.session.projection import hydrate_record_payload, hydration_for_session_store

    _, records, _ = session_store.read_state(session_id)
    hydration = hydration_for_session_store(session_store, session_id)
    plans = {}
    result = []
    for stored in records:
        record = stored.record
        if record.kind == "op_planned" and record.operation_id is not None:
            payload = hydrate_record_payload(stored, hydration)
            key = (record.operation_id, record.attempt)
            plans[key] = payload
            continue
        if record.kind != "op_completed" or record.operation_id is None:
            continue
        payload = hydrate_record_payload(stored, hydration)
        key = (record.operation_id, record.attempt)
        plan = plans.get(key)
        if not isinstance(plan, dict) or plan.get("op_kind") != "model" or plan.get("purpose") != "primary":
            continue
        response = payload.get("result")
        reasoning = response.get("reasoning_content") if isinstance(response, dict) else None
        if not isinstance(reasoning, str) or not reasoning:
            continue
        request = plan.get("request") if isinstance(plan.get("request"), dict) else {}
        metadata = request.get("metadata") if isinstance(request.get("metadata"), dict) else {}
        session_metadata = metadata.get("vv_session") if isinstance(metadata.get("vv_session"), dict) else {}
        result.append({
            "id": f"s1:reasoning:{record.record_id}:{stored.seq}",
            "turn_id": record.turn_id,
            "kind": "reasoning",
            "text": reasoning,
            "final": True,
            "cycle": session_metadata.get("cycle_index"),
            "created_at": event_time(stored.created_ms / 1000),
            "source": "durable",
        })
    return result
