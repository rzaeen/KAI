"""Subagent delegation and scheduler tests."""
from __future__ import annotations

import asyncio
import time

import pytest

from kai_agents import DelegateTaskTool, DelegationLimits, DelegationManager
from kai_core import ToolContext
from kai_scheduler import Scheduler, SchedulerStore, compute_next, validate_schedule


async def test_delegation_parallel_preserves_order_and_bounds():
    active = 0
    peak = 0

    async def runner(task, sid):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.05)
        active -= 1
        return f"done:{task}:{sid}"

    dm = DelegationManager(runner, DelegationLimits(max_parallel=2, max_tasks=4, timeout_seconds=5))
    results = await dm.run_parallel(["a", "b", "c", "d"], "parent")
    assert [r.output.split(":")[1] for r in results] == ["a", "b", "c", "d"]
    assert all(r.ok and r.child_session_id.startswith("parent-sub-") for r in results)
    assert peak <= 2
    with pytest.raises(ValueError):
        await dm.run_parallel(["a", "b", "c", "d", "e"], "parent")
    assert await dm.run_parallel([], "parent") == []


async def test_delegation_timeout_and_errors_isolated():
    async def runner(task, sid):
        if task == "slow":
            await asyncio.sleep(1)
        if task == "boom":
            raise RuntimeError("child crashed")
        return "ok:" + task

    dm = DelegationManager(runner, DelegationLimits(max_parallel=3, max_tasks=4, timeout_seconds=0.15))
    results = await dm.run_parallel(["slow", "boom", "fine"], "p")
    by = {r.task: r for r in results}
    assert not by["slow"].ok and "timed out" in by["slow"].error
    assert not by["boom"].ok and "child crashed" in by["boom"].error
    assert by["fine"].ok and by["fine"].output == "ok:fine"


async def test_delegate_tool():
    async def runner(task, sid):
        return "result for " + task

    tool = DelegateTaskTool(DelegationManager(runner))
    ctx = ToolContext(workspace=".", session_id="sess")
    r = await tool.execute({"tasks": ["x", "y"]}, ctx)
    assert r.ok and "result for x" in r.output and "result for y" in r.output
    r2 = await tool.execute({"task": "solo"}, ctx)
    assert r2.ok and "result for solo" in r2.output
    r3 = await tool.execute({}, ctx)
    assert not r3.ok and "provide" in r3.error


def test_schedule_validation_and_compute():
    assert validate_schedule("interval", "60") is None
    assert validate_schedule("interval", "1") is not None
    assert validate_schedule("once", "not-a-number") is not None
    assert validate_schedule("cron", "0 9 * * *") is None
    assert validate_schedule("cron", "bad cron") is not None
    assert validate_schedule("weekly", "x") is not None
    now = time.time()
    assert compute_next("interval", "30", after=now) == pytest.approx(now + 30)
    assert compute_next("interval", "1", after=now) == pytest.approx(now + 5)  # safety floor
    nxt = compute_next("cron", "0 9 * * *", after=now)
    assert nxt and nxt > now
    assert compute_next("once", str(now - 10), after=now) is None


async def test_scheduler_lifecycle(tmp_path):
    store = SchedulerStore(tmp_path / "sched.db")
    executed = []

    async def executor(task):
        executed.append(task.id)
        if "fail" in task.prompt:
            raise RuntimeError("executor failed")
        return "output of " + task.prompt

    notified = []
    sched = Scheduler(store, executor, tick_interval=0.05)
    sched.on_run = lambda rec: notified.append(rec)

    t = store.create_task("repeat", "do it", "interval", "60")
    assert t.status == "active" and t.next_run_at > time.time()
    # not due yet
    assert await sched.tick() == 0
    # force due
    store._conn.execute("UPDATE tasks SET next_run_at=? WHERE id=?", (time.time() - 1, t.id)); store._conn.commit()
    assert await sched.tick() == 1
    runs = store.list_runs(t.id)
    assert runs[0]["status"] == "success" and runs[0]["output"] == "output of do it"
    t2 = store.get_task(t.id)
    assert t2.run_count == 1 and t2.status == "active" and t2.next_run_at > time.time()
    assert notified and notified[0]["task_id"] == t.id
    # pause / resume
    assert store.pause_task(t.id) is True
    assert store.get_task(t.id).status == "paused"
    store._conn.execute("UPDATE tasks SET next_run_at=? WHERE id=?", (time.time() - 1, t.id)); store._conn.commit()
    assert await sched.tick() == 0
    resumed = store.resume_task(t.id)
    assert resumed.status == "active"
    # failing recurring task stays active and records error
    f = store.create_task("flaky", "fail please", "interval", "30")
    store._conn.execute("UPDATE tasks SET next_run_at=? WHERE id=?", (time.time() - 1, f.id)); store._conn.commit()
    await sched.tick()
    fr = store.list_runs(f.id)[0]
    assert fr["status"] == "failed" and "executor failed" in fr["error"]
    assert store.get_task(f.id).status == "active"
    # once: completes on success, fails on error
    o = store.create_task("once", "one shot", "once", str(time.time() + 50))
    store._conn.execute("UPDATE tasks SET next_run_at=? WHERE id=?", (time.time() - 1, o.id)); store._conn.commit()
    await sched.tick()
    assert store.get_task(o.id).status == "completed" and store.get_task(o.id).next_run_at is None
    of = store.create_task("once-fail", "fail once", "once", str(time.time() + 50))
    store._conn.execute("UPDATE tasks SET next_run_at=? WHERE id=?", (time.time() - 1, of.id)); store._conn.commit()
    await sched.tick()
    assert store.get_task(of.id).status == "failed"
    # resume completed once task is a no-op
    assert store.resume_task(o.id).status == "completed"
    # delete removes runs
    assert store.delete_task(t.id) is True
    assert store.list_runs(t.id) == []
    # background loop start/stop
    sched.start()
    assert sched.running
    await asyncio.sleep(0.12)
    await sched.stop()
    assert not sched.running
    # invalid task creation
    with pytest.raises(ValueError):
        store.create_task("bad", "p", "once", str(time.time() - 5))
    with pytest.raises(ValueError):
        store.create_task("bad", "", "interval", "30")
    store.close()
