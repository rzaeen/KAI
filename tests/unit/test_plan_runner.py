"""TaskGraphRunner tests: ordering, concurrency cap, dep isolation, failures, verify, stop."""
from __future__ import annotations

import asyncio
import time

import pytest

from kai_agents import PlanStore, TaskGraph, TaskGraphRunner


def make_store(tmp_path):
    return PlanStore(tmp_path / "plans.db")


def create_plan(store, nodes, *, goal="Goal", max_parallel=2):
    return store.create_plan(TaskGraph(goal=goal, nodes=nodes, max_parallel=max_parallel))


@pytest.mark.asyncio
async def test_dependency_order_limited_parallelism_and_dep_output_isolation(tmp_path):
    store = make_store(tmp_path)
    try:
        plan = create_plan(store, [
            {"id": "a", "title": "A", "prompt": "task A"},
            {"id": "b", "title": "B", "prompt": "task B"},
            {"id": "c", "title": "C", "prompt": "task C"},
            {"id": "d", "title": "D", "prompt": "task D", "depends_on": ["a", "b"]},
        ], max_parallel=2)
        active = 0
        peak = 0
        started: dict[str, float] = {}
        finished: dict[str, float] = {}
        prompts: dict[str, str] = {}

        async def fake(prompt, session_id):
            nonlocal active, peak
            node_id = prompt.split("Node: ")[1].split(" (")[1].split(")")[0]
            prompts[node_id] = prompt
            started[node_id] = time.monotonic()
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.03)
            active -= 1
            finished[node_id] = time.monotonic()
            return {"ok": True, "output": f"OUT_{node_id}", "evidence_status": "reported_done"}

        runner = TaskGraphRunner(store, fake)
        result = await runner.run(plan["id"])
        assert result["status"] == "completed" and result["error"] == ""
        statuses = {n["node_id"]: n["status"] for n in result["nodes"]}
        assert statuses == {"a": "done", "b": "done", "c": "done", "d": "done"}
        assert peak <= 2 and peak == 2  # concurrency cap respected and actually parallel
        # D starts only after both declared dependencies finished
        assert started["d"] >= max(finished["a"], finished["b"])
        # prompts include goal/title/prompt and ONLY declared outputs
        assert "Goal" in prompts["a"] and "task A" in prompts["a"]
        assert "OUT_a" in prompts["d"] and "OUT_b" in prompts["d"]
        assert "OUT_c" not in prompts["d"]
        assert "OUT_c" not in prompts["a"] and "OUT_b" not in prompts["a"]
        assert "task C" in prompts["c"]
        sessions = {n["node_id"]: n["started_at"] for n in result["nodes"]}
        assert all(v is not None and v > 0 for v in sessions.values())
    finally:
        store.close()


@pytest.mark.asyncio
async def test_dependency_output_truncation_and_string_results(tmp_path):
    store = make_store(tmp_path)
    try:
        plan = create_plan(store, [
            {"id": "a", "title": "A", "prompt": "A"},
            {"id": "b", "title": "B", "prompt": "B", "depends_on": ["a"]},
        ])
        seen = {}

        async def fake(prompt, session_id):
            if "Task:\nA" in prompt:
                return "X" * 1000
            seen["b"] = prompt
            return "short result"

        runner = TaskGraphRunner(store, fake, dependency_output_chars=100)
        result = await runner.run(plan["id"])
        assert result["status"] == "completed"
        a_out = store.get_node(plan["id"], "a")["output"]
        assert len(a_out) == 1000
        assert "dependency output truncated" in seen["b"]
        assert len(seen["b"]) < 600
        assert store.get_node(plan["id"], "b")["output"] == "short result"
        assert store.get_node(plan["id"], "b")["evidence_status"] == ""
    finally:
        store.close()


@pytest.mark.asyncio
async def test_failed_node_skips_dependents_but_independent_nodes_run(tmp_path):
    store = make_store(tmp_path)
    try:
        plan = create_plan(store, [
            {"id": "a", "title": "A", "prompt": "fail A"},
            {"id": "b", "title": "B", "prompt": "B", "depends_on": ["a"]},
            {"id": "c", "title": "C", "prompt": "C", "depends_on": ["b"]},
            {"id": "d", "title": "D", "prompt": "independent D"},
        ], max_parallel=2)
        called = []

        async def fake(prompt, session_id):
            node_id = prompt.split("Node: ")[1].split(" (")[1].split(")")[0]
            called.append(node_id)
            if node_id == "a":
                return {"ok": False, "output": "partial A", "error": "boom A", "evidence_status": "reported_done"}
            return {"ok": True, "output": f"ok {node_id}", "evidence_status": "reported_done"}

        runner = TaskGraphRunner(store, fake)
        result = await runner.run(plan["id"])
        assert result["status"] == "failed"
        assert "a" in result["error"] and "boom A" in result["error"]
        by_id = {n["node_id"]: n for n in result["nodes"]}
        assert by_id["a"]["status"] == "failed" and by_id["a"]["output"] == "partial A"
        assert by_id["a"]["error"] == "boom A"
        assert by_id["b"]["status"] == "skipped" and "dependency" in by_id["b"]["error"]
        assert by_id["c"]["status"] == "skipped"
        assert by_id["d"]["status"] == "done" and by_id["d"]["output"] == "ok d"
        assert "b" not in called and "c" not in called and "d" in called
    finally:
        store.close()


@pytest.mark.asyncio
async def test_verify_nodes_require_verified_evidence(tmp_path):
    store = make_store(tmp_path)
    try:
        # verify node receives reported_done -> fails; independent result kept
        plan = create_plan(store, [
            {"id": "work", "title": "Work", "prompt": "work"},
            {"id": "check", "title": "Check", "prompt": "check", "depends_on": ["work"], "verify": True},
        ])
        results = {
            "work": {"ok": True, "output": "result", "evidence_status": "reported_done"},
            "check": {"ok": True, "output": "tests passed", "evidence_status": "reported_done"},
        }

        async def fake(prompt, session_id):
            node_id = prompt.split("Node: ")[1].split(" (")[1].split(")")[0]
            return results[node_id]

        result = await TaskGraphRunner(store, fake).run(plan["id"])
        assert result["status"] == "failed"
        nodes = {n["node_id"]: n for n in result["nodes"]}
        assert nodes["work"]["status"] == "done" and nodes["work"]["output"] == "result"
        assert nodes["check"]["status"] == "failed"
        assert "verified" in nodes["check"]["error"]
        assert nodes["check"]["output"] == "tests passed"
        assert nodes["check"]["evidence_status"] == "reported_done"

        # verify node with verified evidence succeeds -> run verified
        plan2 = create_plan(store, [
            {"id": "work", "title": "Work", "prompt": "work"},
            {"id": "check", "title": "Check", "prompt": "check", "depends_on": ["work"], "verify": True},
        ])
        results2 = {
            "work": {"ok": True, "output": "result", "evidence_status": "reported_done"},
            "check": {"ok": True, "output": "2 passed", "evidence_status": "verified"},
        }

        async def fake2(prompt, session_id):
            node_id = prompt.split("Node: ")[1].split(" (")[1].split(")")[0]
            return results2.get(node_id, {"ok": True, "output": "solo done", "evidence_status": "reported_done"})

        result2 = await TaskGraphRunner(store, fake2).run(plan2["id"])
        assert result2["status"] == "verified"
        assert {n["node_id"]: n["status"] for n in result2["nodes"]} == {"work": "done", "check": "done"}

        # no verify nodes -> completed
        plan3 = create_plan(store, [{"id": "solo", "title": "Solo", "prompt": "solo"}])
        result3 = await TaskGraphRunner(store, fake2).run(plan3["id"])
        assert result3["status"] == "completed"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_verify_failure_keeps_independent_node_results_and_dependents_skipped(tmp_path):
    store = make_store(tmp_path)
    try:
        plan = create_plan(store, [
            {"id": "check", "title": "Check", "prompt": "verify", "verify": True},
            {"id": "after", "title": "After", "prompt": "after", "depends_on": ["check"]},
            {"id": "other", "title": "Other", "prompt": "other"},
        ], max_parallel=2)

        async def fake(prompt, session_id):
            node_id = prompt.split("Node: ")[1].split(" (")[1].split(")")[0]
            if node_id == "check":
                return {"ok": False, "output": "not verified output", "error": "tests failed", "evidence_status": "reported_done"}
            return {"ok": True, "output": "other result", "evidence_status": "reported_done"}

        result = await TaskGraphRunner(store, fake).run(plan["id"])
        assert result["status"] == "failed"
        nodes = {n["node_id"]: n for n in result["nodes"]}
        assert nodes["check"]["status"] == "failed" and nodes["check"]["output"] == "not verified output"
        assert nodes["after"]["status"] == "skipped"
        assert nodes["other"]["status"] == "done" and nodes["other"]["output"] == "other result"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_stop_cancels_running_nodes_and_marks_stopped(tmp_path):
    store = make_store(tmp_path)
    try:
        plan = create_plan(store, [
            {"id": "a", "title": "A", "prompt": "A"},
            {"id": "b", "title": "B", "prompt": "B", "depends_on": ["a"]},
        ], max_parallel=1)
        started = asyncio.Event()

        async def blocking(prompt, session_id):
            started.set()
            await asyncio.sleep(60)
            return "never"

        runner = TaskGraphRunner(store, blocking)
        task = runner.start(plan["id"])
        await asyncio.wait_for(started.wait(), timeout=2)
        assert store.get_plan(plan["id"])["status"] == "running"
        stopped = await runner.stop(plan["id"])
        assert stopped["status"] == "stopped" and "stopped" in stopped["error"]
        nodes = {n["node_id"]: n for n in stopped["nodes"]}
        assert nodes["a"]["status"] == "skipped" and nodes["a"]["error"] == "plan stopped"
        assert nodes["b"]["status"] == "skipped"
        assert task.done()
        # stopping a terminal plan returns it unchanged
        again = await runner.stop(plan["id"])
        assert again["status"] == "stopped"
        with pytest.raises(Exception):
            await runner.stop(999)
    finally:
        store.close()


@pytest.mark.asyncio
async def test_runner_invalid_signature_variants_and_missing_plan(tmp_path):
    store = make_store(tmp_path)
    try:
        plan = create_plan(store, [{"id": "a", "title": "A", "prompt": "p"}])
        seen = []

        async def one_arg(prompt):
            seen.append(prompt)
            return {"ok": True, "output": "x", "evidence_status": "reported_done"}

        result = await TaskGraphRunner(store, one_arg).run(plan["id"])
        assert result["status"] == "completed" and seen and "Task:" in seen[0]
        with pytest.raises(Exception):
            await TaskGraphRunner(store, one_arg).run(9999)
    finally:
        store.close()
