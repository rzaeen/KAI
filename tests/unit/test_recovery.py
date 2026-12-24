"""Crash recovery: interrupted states, resumable goals/plans, scheduler at-most-once."""
from __future__ import annotations

import asyncio
import time

import pytest

from kai_agents import PlanStore
from kai_api.container import AppContainer
from kai_gateway import create_app
from kai_scheduler import Scheduler, SchedulerStore
from tests.conftest import ScriptedProvider


def _sample_plan(store):
    return store.create_plan({
        "goal": "Recover me",
        "nodes": [
            {"id": "done_node", "title": "Done", "prompt": "done"},
            {"id": "run_node", "title": "Running", "prompt": "running"},
        ],
        "max_parallel": 1,
    })


def _close_container(c):
    c.memory.close()
    c.plans.close()
    c.scheduler_store.close()
    c.bots.close()


def test_container_recovery_marks_running_and_queued_plan_goal_interrupted(tmp_path):
    data, ws = tmp_path / "data", tmp_path / "ws"
    ws.mkdir()
    store = PlanStore(data / "plans.db")
    plan = _sample_plan(store)
    store.update_node(plan["id"], "done_node", status="done", output="kept", evidence_status="verified",
                      started_at=1.0, finished_at=2.0)
    store.update_node(plan["id"], "run_node", status="running", started_at=3.0)
    store.update_run(plan["id"], status="running")
    queued_plan = _sample_plan(store)
    goal = store.create_goal("Recover goal", "criteria verified", max_rounds=3)
    store.add_goal_round(goal["id"], round_no=1, approach="direct", prompt="p1", output="o1",
                         evidence_status="reported_done", ok=False, failure_signature="evidence:reported_done",
                         tokens=10, seconds=1.0, started_at=1.0, finished_at=2.0)
    store.update_goal(goal["id"], status="running", current_round=1, used_tokens=10,
                      used_seconds=1.0, approach_history=["direct"])
    queued_goal = store.create_goal("Queued goal", "criteria verified")
    store.close()

    c = AppContainer(data, ws, start_scheduler=False, start_channels=False)
    try:
        got_plan = c.plans.get_plan(plan["id"])
        assert got_plan["status"] == "interrupted"
        assert "interrupted" in got_plan["error"].lower()
        nodes = {n["node_id"]: n for n in got_plan["nodes"]}
        assert nodes["done_node"]["status"] == "done" and nodes["done_node"]["output"] == "kept"
        assert nodes["run_node"]["status"] == "skipped" and "interrupted" in nodes["run_node"]["error"].lower()
        assert nodes["run_node"]["finished_at"] is not None
        assert c.plans.get_plan(queued_plan["id"])["status"] == "interrupted"

        got_goal = c.plans.get_goal(goal["id"])
        assert got_goal["status"] == "interrupted"
        assert "interrupted" in got_goal["error"].lower()
        assert len(got_goal["rounds"]) == 1 and got_goal["current_round"] == 1
        assert got_goal["used_tokens"] == 10
        assert c.plans.get_goal(queued_goal["id"])["status"] == "interrupted"
        assert plan["id"] in c.recovery_report["plans"]
        assert goal["id"] in c.recovery_report["goals"]

        # Recovery is idempotent and does not invent extra records.
        assert c.plans.recover_interrupted() == []
        assert c.plans.recover_interrupted_goals() == []
    finally:
        _close_container(c)


def test_api_resume_interrupted_goal_and_rerun_interrupted_plan(tmp_path):
    from fastapi.testclient import TestClient

    data, ws = tmp_path / "data", tmp_path / "ws"
    ws.mkdir()
    store = PlanStore(data / "plans.db")
    goal = store.create_goal("Resume goal", "criteria verified", max_rounds=3)
    gid = goal["id"]
    store.add_goal_round(gid, round_no=1, approach="direct", prompt="p1", output="o1",
                         evidence_status="reported_done", ok=False, failure_signature="evidence:reported_done",
                         tokens=10, seconds=1.0, started_at=1.0, finished_at=2.0)
    store.update_goal(gid, status="running", current_round=1, used_tokens=10,
                      used_seconds=1.0, approach_history=["direct"])
    plan = _sample_plan(store)
    pid = plan["id"]
    store.update_run(pid, status="running")
    store.update_node(pid, "run_node", status="running")
    store.close()

    c = AppContainer(data, ws, start_scheduler=False, start_channels=False)
    c.router.register("fake", ScriptedProvider())
    c.router.set_active("fake", "fake-1")
    c.settings["active_provider"] = "fake"
    c.settings["active_model"] = "fake-1"
    seen_prompts: list[str] = []

    async def goal_runner(prompt, session_id):
        seen_prompts.append(prompt)
        return {"evidence_status": "verified", "output": "goal fixed", "tokens": 5, "seconds": 1}

    async def plan_runner(prompt, session_id):
        return {"ok": True, "output": "node rerun", "evidence_status": "verified"}

    c.goal_runner.runner = goal_runner
    c.plan_runner.runner = plan_runner
    with TestClient(create_app(c)) as client:
        assert client.get(f"/api/goals/{gid}").json()["goal"]["status"] == "interrupted"
        assert client.get(f"/api/plans/{pid}").json()["plan"]["status"] == "interrupted"
        resumed = client.post(f"/api/goals/{gid}/resume")
        assert resumed.status_code == 200 and resumed.json()["goal"]["status"] in ("running", "completed")
        deadline = time.monotonic() + 5
        final_goal = None
        while time.monotonic() < deadline:
            final_goal = client.get(f"/api/goals/{gid}").json()["goal"]
            if final_goal["status"] == "completed":
                break
            time.sleep(0.02)
        assert final_goal and final_goal["status"] == "completed"
        assert [r["round_no"] for r in final_goal["rounds"]] == [1, 2]
        assert final_goal["used_tokens"] == 15
        assert seen_prompts and "Round 1" in seen_prompts[0]

        rerun = client.post(f"/api/plans/{pid}/resume")
        assert rerun.status_code == 200
        deadline = time.monotonic() + 5
        final_plan = None
        while time.monotonic() < deadline:
            final_plan = client.get(f"/api/plans/{pid}").json()["plan"]
            if final_plan["status"] in ("completed", "verified", "failed", "stopped"):
                break
            time.sleep(0.02)
        assert final_plan and final_plan["status"] == "completed"
        assert all(n["status"] == "done" and n["output"] == "node rerun" for n in final_plan["nodes"])


@pytest.mark.asyncio
async def test_graceful_shutdown_marks_active_goal_and_plan_interrupted(tmp_path):
    data, ws = tmp_path / "data", tmp_path / "ws"
    ws.mkdir()
    c = AppContainer(data, ws, start_scheduler=False, start_channels=False)
    goal_started = asyncio.Event()
    plan_started = asyncio.Event()

    async def blocking_goal(prompt, session_id):
        goal_started.set()
        await asyncio.sleep(60)
        return {"evidence_status": "verified", "output": "never"}

    async def blocking_plan(prompt, session_id):
        plan_started.set()
        await asyncio.sleep(60)
        return {"ok": True, "output": "never", "evidence_status": "verified"}

    c.goal_runner.runner = blocking_goal
    c.plan_runner.runner = blocking_plan
    goal = c.plans.create_goal("Shutdown goal", "criteria", max_rounds=2)
    plan = c.plans.create_plan({
        "goal": "Shutdown plan",
        "nodes": [{"id": "a", "title": "A", "prompt": "wait"}],
    })
    c.goal_runner.start(goal["id"])
    c.plan_runner.start(plan["id"])
    await asyncio.wait_for(asyncio.gather(goal_started.wait(), plan_started.wait()), timeout=3)
    await c.shutdown()

    store = PlanStore(data / "plans.db")
    try:
        g = store.get_goal(goal["id"])
        p = store.get_plan(plan["id"])
        assert g["status"] == "interrupted" and "interrupted" in g["error"].lower()
        assert p["status"] == "interrupted" and "interrupted" in p["error"].lower()
        assert p["nodes"][0]["status"] == "skipped"
        assert "interrupted" in p["nodes"][0]["error"].lower()
    finally:
        store.close()


@pytest.mark.asyncio
async def test_scheduler_restart_restores_active_next_run_and_never_double_runs(tmp_path):
    data, ws = tmp_path / "data", tmp_path / "ws"
    ws.mkdir()
    store = SchedulerStore(data / "scheduler.db")
    active = store.create_task("persisted-active", "do", "interval", "60")
    persisted_next = time.time() - 5.0
    store._conn.execute("UPDATE tasks SET next_run_at=? WHERE id=?", (persisted_next, active.id))
    running = store.create_task("was-running", "do", "interval", "60")
    store._conn.execute("UPDATE tasks SET status='running', next_run_at=NULL WHERE id=?", (running.id,))
    store._conn.commit()
    store.close()

    c = AppContainer(data, ws, start_scheduler=False, start_channels=False)
    try:
        # Active task keeps its persisted next_run (no reset/no loss) and was not run yet.
        still_active = c.scheduler_store.get_task(active.id)
        assert still_active.status == "active" and still_active.next_run_at == pytest.approx(persisted_next)
        # Running task becomes active again but the interrupted record is explicit and never re-executed.
        recovered = c.scheduler_store.get_task(running.id)
        assert recovered.status == "active" and recovered.next_run_at and recovered.next_run_at > time.time()
        runs = c.scheduler_store.list_runs(running.id)
        assert len(runs) == 1 and runs[0]["status"] == "interrupted"
        assert "interrupted" in runs[0]["error"].lower()
        # Second recovery pass does nothing (idempotent, no duplicate runs).
        c._recover_interrupted_state()
        assert len(c.scheduler_store.list_runs(running.id)) == 1

        executed: list[int] = []

        async def fake_executor(task):
            executed.append(task.id)
            return "ran once"

        sched = Scheduler(c.scheduler_store, fake_executor, tick_interval=10)
        assert await sched.tick(now=time.time()) == 1
        assert executed == [active.id]  # interrupted task is not re-run
        after = c.scheduler_store.get_task(active.id)
        assert after.run_count == 1 and after.next_run_at > time.time()
        assert len(c.scheduler_store.list_runs(active.id)) == 1
        # Immediate second tick / restart sees the persisted future next_run: no duplicate.
        assert await sched.tick(now=time.time()) == 0
        assert len(c.scheduler_store.list_runs(active.id)) == 1
        reopened = SchedulerStore(data / "scheduler.db")
        try:
            again = reopened.get_task(active.id)
            assert again.run_count == 1 and again.next_run_at > time.time()
            assert len(reopened.list_runs(running.id)) == 1
        finally:
            reopened.close()
    finally:
        _close_container(c)


@pytest.mark.asyncio
async def test_scheduler_stop_marks_running_task_interrupted_not_success(tmp_path):
    store = SchedulerStore(tmp_path / "scheduler.db")
    started = asyncio.Event()
    ran: list[int] = []

    async def blocking(task):
        ran.append(task.id)
        started.set()
        await asyncio.sleep(60)
        return "never"

    task = store.create_task("stop-me", "do", "interval", "60")
    store._conn.execute("UPDATE tasks SET next_run_at=? WHERE id=?", (time.time() - 1, task.id))
    store._conn.commit()
    sched = Scheduler(store, blocking, tick_interval=10)
    sched.start()
    await asyncio.wait_for(started.wait(), timeout=2)
    await sched.stop()
    runs = store.list_runs(task.id)
    assert len(runs) == 1 and runs[0]["status"] == "interrupted"
    assert "interrupted" in runs[0]["error"].lower()
    row = store.get_task(task.id)
    assert row.status == "active" and row.next_run_at and row.next_run_at > time.time()
    # A new scheduler recovers nothing (task no longer running) and does not re-run until due.
    assert await Scheduler(store, blocking).tick(now=time.time()) == 0
    assert len(ran) == 1
    store.close()
