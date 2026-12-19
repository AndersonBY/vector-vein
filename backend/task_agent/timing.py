"""Deterministic wall-clock timing projection for Task Agent Insights."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
import time


def _milliseconds(value):
    if isinstance(value, (int, float)):
        return round(value * 1000) if abs(value) < 10**12 else round(value)
    if isinstance(value, str) and value:
        try:
            return round(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() * 1000)
        except ValueError:
            return None
    return None


def _duration(start, end):
    if start is None or end is None or end < start:
        return None
    return max(0, round(end - start))


def _event_cycle(event):
    value = event.get("cycle_index", event.get("cycle"))
    return int(value) if isinstance(value, (int, float)) else None


def _event_kind(event):
    kind = event.get("kind", event.get("type"))
    return {
        "model_call_started": "model_started",
        "model_call_completed": "model_success",
        "model_call_failed": "model_failure",
    }.get(kind, kind)


def _segment_partition(spans, start, end, gap_ranges):
    points = {start, end}
    confirmed = [span for span in spans if span.get("confirmed", True) and span["end"] >= span["start"]]
    for span in confirmed:
        points.add(max(start, min(end, span["start"])))
        points.add(max(start, min(end, span["end"])))
    for gap_start, gap_end, _ in gap_ranges:
        points.add(max(start, min(end, gap_start)))
        points.add(max(start, min(end, gap_end)))
    ordered = sorted(points)
    segments = []
    for left, right in zip(ordered, ordered[1:]):
        if right <= left:
            continue
        active = [span for span in confirmed if span["start"] < right and span["end"] > left]
        if active:
            kinds = {span["kind"] for span in active}
            kind = next(iter(kinds)) if len(kinds) == 1 else "parallel"
            refs = [span["id"] for span in active[:5]]
        else:
            kind = "unattributed"
            refs = []
            for gap_start, gap_end, gap_kind in gap_ranges:
                if left >= gap_start and right <= gap_end:
                    kind = gap_kind
                    break
        segments.append({"id": f"segment:{left}:{right}", "start": left, "end": right,
                         "kind": kind, "refs": refs, "confirmed": kind not in {"unattributed", "handoff", "cycle_tail", "startup"}})
    return segments


def build_timing(events, task):
    origin = _milliseconds(task.get("created_at"))
    if origin is None:
        origin = _milliseconds(task.get("updated_at")) or round(time.time() * 1000)
    terminal = str(task.get("status", "")).upper() in {"COMPLETED", "FAILED", "INTERRUPTED", "CANCELLED"}
    task_end = _milliseconds(task.get("updated_at")) if terminal else round(time.time() * 1000)
    task_end = max(origin, task_end or origin)
    request_map, tool_map, child_map = {}, {}, {}
    cycle_points = defaultdict(list)
    normalized_events = []
    for event in events:
        created = _milliseconds(event.get("created_at", event.get("timestamp")))
        cycle = _event_cycle(event)
        turn = event.get("turn_id", event.get("run_id"))
        kind = _event_kind(event)
        if created is not None and cycle is not None:
            cycle_points[(turn, cycle)].append(created)
        normalized_events.append((event, created, cycle, turn, kind))
        if kind in {"model_started", "model_success", "model_failure"}:
            call_id = event.get("call_id") or event.get("operation_id") or event.get("id") or f"request-{len(request_map) + 1}"
            key = (turn, call_id, event.get("attempt", 1))
            request = request_map.setdefault(key, {
                # call_id is scoped to a turn. Keep it for display and derive a unique insight identity.
                "request_id": f"{turn or 'turn'}:{call_id}:{event.get('attempt', 1)}", "call_id": call_id,
                "seq": len(request_map) + 1, "turn_id": turn, "cycle_index": cycle,
                "model": event.get("model"), "operation": event.get("operation"),
                "start": None, "end": None, "duration_ms": None,
                "first_token_ms": None, "first_chunk_ms": None, "first_text_ms": None,
                "status": "UNCONFIRMED", "confirmed": False,
            })
            request["cycle_index"] = cycle if cycle is not None else request["cycle_index"]
            if event.get("model"):
                request["model"] = event["model"]
            if kind == "model_started":
                request["start"] = created
            else:
                request["end"] = created
                request["status"] = "FAILED" if kind == "model_failure" else "COMPLETED"
                explicit = event.get("duration_ms")
                request["duration_ms"] = explicit if isinstance(explicit, (int, float)) and explicit >= 0 else _duration(request["start"], created)
                for metric in ("first_token_ms", "first_chunk_ms", "first_text_ms"):
                    metric_value = event.get(metric)
                    if isinstance(metric_value, (int, float)) and metric_value >= 0:
                        request[metric] = metric_value
                request["confirmed"] = request["start"] is not None and request["duration_ms"] is not None
        elif kind and (kind.startswith("tool_call_") or kind == "tool") and event.get("tool_call_id"):
            key = (turn, event["tool_call_id"])
            tool = tool_map.setdefault(key, {
                "execution_id": f"{turn or 'turn'}:{event['tool_call_id']}", "tool_call_id": event["tool_call_id"],
                "turn_id": turn, "tool_name": event.get("tool_name"), "cycle_index": cycle,
                "planned_at": None, "started_at": None, "completed_at": None, "status": "pending",
            })
            tool["cycle_index"] = cycle if cycle is not None else tool["cycle_index"]
            tool["tool_name"] = event.get("tool_name") or tool["tool_name"]
            if kind == "tool_call_planned":
                tool["planned_at"] = created
            elif kind == "tool_call_started":
                tool["started_at"] = created
            elif kind == "tool":
                tool["planned_at"] = _milliseconds(event.get("planned_at")) or tool["planned_at"] or created
                tool["started_at"] = _milliseconds(event.get("started_at"))
                tool["completed_at"] = _milliseconds(event.get("completed_at"))
                tool["status"] = event.get("status", tool["status"])
                explicit = event.get("duration_ms")
                tool["duration_ms"] = explicit if isinstance(explicit, (int, float)) and explicit >= 0 else _duration(tool["started_at"], tool["completed_at"])
            elif kind == "tool_call_completed":
                tool["completed_at"], tool["status"] = created, event.get("status", "success")
                explicit = event.get("duration_ms")
                tool["duration_ms"] = explicit if isinstance(explicit, (int, float)) and explicit >= 0 else _duration(tool["started_at"], created)
        elif kind in {"sub_run_started", "sub_run_completed", "sub_agent"} and event.get("child_session_id"):
            key = (turn, event["child_session_id"])
            child = child_map.setdefault(key, {
                "id": f"{turn or 'turn'}:{event['child_session_id']}", "child_session_id": event["child_session_id"],
                "turn_id": turn, "cycle_index": cycle, "start": None, "end": None, "status": "running",
            })
            child["cycle_index"] = cycle if cycle is not None else child["cycle_index"]
            if kind == "sub_run_started":
                child["start"] = created
            elif kind == "sub_agent":
                child["start"] = _milliseconds(event.get("started_at")) or created
                child["end"] = _milliseconds(event.get("completed_at"))
                child["status"] = event.get("status", child["status"])
            else:
                child["end"], child["status"] = created, event.get("status", "completed")

    spans, requests = [], []
    for request in sorted(request_map.values(), key=lambda row: (row["start"] if row["start"] is not None else row["end"] if row["end"] is not None else origin, row["seq"])):
        if request["start"] is None and request["end"] is not None:
            request["start"] = request["end"]
        if request["start"] is None:
            continue
        if request["end"] is None:
            request["end"] = task_end
        if not request["confirmed"]:
            request["duration_ms"] = None
        requests.append(request)
        spans.append({"id": f"request:{request['turn_id'] or 'turn'}:{request['request_id']}:{request['seq']}", "kind": "llm", "start": request["start"], "end": request["end"],
                      "cycle_index": request["cycle_index"], "turn_id": request["turn_id"], "request_id": request["request_id"], "confirmed": request["confirmed"]})
    tools = []
    for tool in sorted(tool_map.values(), key=lambda row: row["planned_at"] if row["planned_at"] is not None else row["started_at"] if row["started_at"] is not None else origin):
        tool["queue_ms"] = _duration(tool["planned_at"], tool["started_at"])
        if "duration_ms" not in tool:
            tool["duration_ms"] = _duration(tool["started_at"], tool["completed_at"])
        tools.append(tool)
        if tool["queue_ms"] is not None:
            spans.append({"id": f"tool:{tool['execution_id']}:queue", "kind": "tool_queue", "start": tool["planned_at"], "end": tool["started_at"], "cycle_index": tool["cycle_index"], "turn_id": tool["turn_id"], "execution_id": tool["execution_id"], "confirmed": True})
        if tool["started_at"] is not None:
            spans.append({"id": f"tool:{tool['execution_id']}", "kind": "tool", "start": tool["started_at"], "end": tool["completed_at"] if tool["completed_at"] is not None else task_end, "cycle_index": tool["cycle_index"], "turn_id": tool["turn_id"], "execution_id": tool["execution_id"], "tool_name": tool["tool_name"], "confirmed": tool["completed_at"] is not None})
    children = []
    for child in child_map.values():
        if child["start"] is None:
            continue
        child["end"] = child["end"] if child["end"] is not None else task_end
        child["confirmed"] = child["status"] != "running"
        children.append(child)
        spans.append({"id": f"child:{child['id']}", "kind": "child", "start": child["start"], "end": child["end"], "cycle_index": child["cycle_index"], "turn_id": child["turn_id"], "child_id": child["id"], "confirmed": child["confirmed"]})

    cycles = []
    for (turn, cycle_index), points in sorted(cycle_points.items(), key=lambda item: min(item[1])):
        related = [span for span in spans if span.get("turn_id") == turn and span.get("cycle_index") == cycle_index and span.get("confirmed")]
        start = min(points)
        end = max([point for point in points] + [span["end"] for span in related])
        cycles.append({"id": f"cycle:{turn or 'turn'}:{cycle_index}", "turn_id": turn, "cycle_index": cycle_index,
                       "start": start, "end": end, "duration_ms": end - start, "end_confirmed": True})
    if cycles:
        gap_ranges = []
        first = min(cycles, key=lambda row: row["start"])
        if origin < first["start"]:
            gap_ranges.append((origin, first["start"], "startup"))
        ordered = sorted(cycles, key=lambda row: row["start"])
        for index, cycle in enumerate(ordered):
            next_start = ordered[index + 1]["start"] if index + 1 < len(ordered) else task_end
            if cycle["end"] < next_start:
                gap_ranges.append((cycle["end"], next_start, "handoff" if index + 1 < len(ordered) else "cycle_tail"))
    else:
        gap_ranges = [(origin, task_end, "startup")] if task_end > origin else []
    start = min([origin] + [cycle["start"] for cycle in cycles])
    end = max([task_end] + [span["end"] for span in spans] + [origin])
    segments = _segment_partition(spans, start, end, gap_ranges)
    totals = defaultdict(int)
    for segment in segments:
        totals[segment["kind"]] += segment["end"] - segment["start"]
    return {"version": 1, "origin": origin, "start": start, "end": end, "task_wall_ms": task_end - origin, "wall_ms": end - start,
            "cycles": cycles, "requests": requests, "tools": tools, "children": children, "spans": spans, "segments": segments,
            "totals": dict(totals), "llm_work_ms": sum(row["duration_ms"] or 0 for row in requests),
            "tool_work_ms": sum(row["duration_ms"] or 0 for row in tools),
            "ttft_samples": sum(1 for row in requests if row.get("first_token_ms") is not None),
            "ttfc_samples": sum(1 for row in requests if row.get("first_chunk_ms") is not None)}
