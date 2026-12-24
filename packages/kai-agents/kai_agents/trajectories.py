"""Batch training-trajectory export and compression (JSONL / gzip JSONL)."""
from __future__ import annotations

import gzip
import json
import os
import time
from pathlib import Path
from typing import Any

from .store import PlanStore

TRAJECTORY_SCHEMA = "kai.trajectory.v1"
DEFAULT_TRAJECTORY_LIMIT = 200


def _redact(value: Any) -> Any:
    try:
        from kai_memory import redact_secrets, redact_tool_arguments
        if isinstance(value, dict):
            return redact_tool_arguments(value, None)
        if isinstance(value, list):
            return [_redact(item) for item in value]
        return redact_secrets(str(value if value is not None else ""))
    except Exception:
        return value


def _message_payload(msg: Any) -> dict[str, Any]:
    if isinstance(msg, dict):
        role = str(msg.get("role") or "")
        content = str(msg.get("content") or "")
        calls = msg.get("tool_calls") or []
        call_id = msg.get("tool_call_id")
        name = msg.get("name")
    else:
        role = str(getattr(msg, "role", "") or "")
        content = str(getattr(msg, "content", "") or "")
        calls = [tc.to_dict() for tc in (getattr(msg, "tool_calls", None) or [])]
        call_id = getattr(msg, "tool_call_id", None)
        name = getattr(msg, "name", None)
    item: dict[str, Any] = {"role": role, "content": _redact(content)}
    if calls:
        item["tool_calls"] = _redact(calls)
    if call_id:
        item["tool_call_id"] = call_id
    if name:
        item["name"] = name
    return item


def build_session_trajectory(store: Any, session_id: str) -> dict[str, Any] | None:
    session = store.get_session(session_id) if hasattr(store, "get_session") else None
    if not session:
        return None
    messages = store.get_messages(session_id) if hasattr(store, "get_messages") else []
    evidence_runs = []
    if hasattr(store, "list_session_evidence"):
        try:
            evidence_runs = list(store.list_session_evidence(session_id) or [])
        except Exception:
            evidence_runs = []
    latest = evidence_runs[-1] if evidence_runs else {}
    return {
        "schema": TRAJECTORY_SCHEMA,
        "trajectory_id": f"session:{session_id}",
        "source": "chat",
        "session_id": str(session_id),
        "title": str(session.get("title") or ""),
        "session_source": str(session.get("source") or "chat"),
        "created_at": float(session.get("created_at") or 0.0),
        "updated_at": float(session.get("updated_at") or 0.0),
        "messages": [_message_payload(m) for m in messages],
        "evidence": {
            "status": str(latest.get("status") or ""),
            "entries": _redact(list(latest.get("entries") or [])),
        } if latest else {},
    }


def build_subagent_trajectories(store: Any, *, limit: int = DEFAULT_TRAJECTORY_LIMIT) -> list[dict[str, Any]]:
    if not hasattr(store, "list_subagent_runs"):
        return []
    out: list[dict[str, Any]] = []
    try:
        runs = list(store.list_subagent_runs(limit=max(1, int(limit))))
    except Exception:
        runs = []
    for run in runs:
        if not isinstance(run, dict):
            continue
        out.append({
            "schema": TRAJECTORY_SCHEMA,
            "trajectory_id": f"subagent:{run.get('child_session_id')}",
            "source": "subagent",
            "session_id": str(run.get("child_session_id") or ""),
            "parent_session_id": str(run.get("parent_session_id") or ""),
            "task": _redact(str(run.get("task") or "")),
            "profile_name": str(run.get("profile_name") or ""),
            "model_ref": str(run.get("model_ref") or ""),
            "status": str(run.get("status") or ""),
            "steps": int(run.get("steps") or 0),
            "tool_calls": int(run.get("tool_calls") or 0),
            "output": _redact(str(run.get("output") or "")),
            "error": _redact(str(run.get("error") or "")),
            "created_at": float(run.get("created_at") or 0.0),
            "updated_at": float(run.get("updated_at") or 0.0),
            "effect_fence": _redact(json.loads(run.get("effect_fence_json") or "{}") or {}),
        })
    return out


def export_trajectories(data_dir: str | Path, store: Any, *, compress: bool = False,
                        limit: int = DEFAULT_TRAJECTORY_LIMIT, session_id: str | None = None,
                        include_subagents: bool = True, now: float | None = None,
                        subagent_store: Any | None = None) -> dict[str, Any]:
    data = Path(data_dir)
    out_dir = data / "trajectories"
    out_dir.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    if session_id:
        traj = build_session_trajectory(store, session_id)
        if traj is not None:
            records.append(traj)
    else:
        sessions = []
        if hasattr(store, "list_sessions"):
            try:
                sessions = list(store.list_sessions(include_subagents=True) or [])
            except Exception:
                sessions = []
        for row in sessions[: max(1, int(limit))]:
            sid = str(row.get("id") or "") if isinstance(row, dict) else str(getattr(row, "id", ""))
            if not sid:
                continue
            traj = build_session_trajectory(store, sid)
            if traj is not None:
                records.append(traj)
    if include_subagents:
        agent_store = subagent_store if subagent_store is not None else store
        auto_plans = None
        if not hasattr(agent_store, "list_subagent_runs"):
            candidate = Path(data_dir) / "plans.db"
            if candidate.is_file():
                try:
                    auto_plans = PlanStore(candidate)
                    agent_store = auto_plans
                except Exception:
                    agent_store = store
        try:
            if hasattr(agent_store, "list_subagent_runs"):
                records.extend(build_subagent_trajectories(agent_store, limit=limit))
        finally:
            if auto_plans is not None:
                try:
                    auto_plans.close()
                except Exception:
                    pass
    if not records:
        return {"path": None, "count": 0, "compressed": bool(compress), "bytes": 0, "trajectories": []}
    ts = float(now if now is not None else time.time())
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(ts))
    name = f"kai-trajectories-{stamp}.jsonl" + (".gz" if compress else "")
    target = out_dir / name
    idx = 1
    while target.exists():
        name = f"kai-trajectories-{stamp}-{idx}.jsonl" + (".gz" if compress else "")
        target = out_dir / name
        idx += 1
    lines = [json.dumps(item, ensure_ascii=False) for item in records]
    payload = ("\n".join(lines) + "\n").encode("utf-8")
    if len(payload) > 20 * 1024 * 1024:
        # Defensive cap for very large batches: trim oldest beyond limit.
        payload = ("\n".join(lines[-max(1, int(limit)):]) + "\n").encode("utf-8")
    tmp = target.with_name(target.name + f".tmp-{os.getpid()}")
    try:
        if compress:
            tmp.write_bytes(gzip.compress(payload, compresslevel=6))
        else:
            tmp.write_bytes(payload)
        os.replace(tmp, target)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            pass
    return {
        "path": str(target),
        "count": len(records) if len(payload) else 0,
        "compressed": bool(compress),
        "bytes": target.stat().st_size,
        "trajectories": [item.get("trajectory_id") for item in records],
    }


def list_trajectory_files(data_dir: str | Path) -> list[dict[str, Any]]:
    folder = Path(data_dir) / "trajectories"
    if not folder.is_dir():
        return []
    out = []
    for path in sorted(folder.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if not path.is_file() or not (path.name.endswith(".jsonl") or path.name.endswith(".jsonl.gz")):
            continue
        out.append({
            "name": path.name,
            "path": str(path),
            "size": path.stat().st_size,
            "compressed": path.name.endswith(".gz"),
            "modified_at": path.stat().st_mtime,
        })
    return out


__all__ = [
    "TRAJECTORY_SCHEMA", "DEFAULT_TRAJECTORY_LIMIT", "build_session_trajectory",
    "build_subagent_trajectories", "export_trajectories", "list_trajectory_files",
]
