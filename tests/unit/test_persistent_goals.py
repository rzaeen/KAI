"""Persistent goals: validation, store persistence, runner strategies, budgets, pause/stop."""
from __future__ import annotations

import asyncio
import sqlite3
import time

import pytest

from kai_agents import (
    GOAL_APPROACHES,
    GOAL_STATUSES,
    GoalNotFound,
    GoalValidationError,
    PersistentGoalRunner,
    PlanStore,
)
from kai_agents.store import validate_goal_input


def make_store(tmp_path):
    return PlanStore(tmp_path / "plans.db")


# ---------------------------------------------------------------- store/validation
def test_goal_validation_limits_and_defaults(tmp_path):
    store = make_store(tmp_path)
    try:
        assert GOAL_STATUSES == ("queued", "running", "paused", "completed", "completed_unverified", "failed", "stopped")
        assert GOAL_APPROACHES == ("direct", "stepwise", "verify-first")
        goal = store.create_goal("  My goal  ", "  Done when tested  ")
        assert goal["goal"] == "My goal" and goal["done_criteria"] == "Done when tested"
        assert goal["max_rounds"] == 3 and goal["max_seconds"] == 300.0 and goal["max_tokens"] == 50000
        assert goal["status"] == "queued" and goal["current_round"] == 0
        assert goal["used_seconds"] == 0.0 and goal["used_tokens"] == 0
        assert goal["approach_history"] == [] and goal["approach_history_json"] == "[]"
        assert goal["rounds"] == [] and goal["error"] == ""
        assert goal["created_at"] > 0 and goal["updated_at"] > 0

        for goal_text, criteria, kw in [
            ("", "c", {}), ("   ", "c", {}), ("x" * 2001, "c", {}), (None, "c", {}), (123, "c", {}),
            ("g", "", {}), ("g", "x" * 2001, {}), ("g", None, {}),
            ("g", "c", {"max_rounds": 0}), ("g", "c", {"max_rounds": 11}),
            ("g", "c", {"max_rounds": True}), ("g", "c", {"max_rounds": "3"}),
            ("g", "c", {"max_seconds": 29}), ("g", "c", {"max_seconds": 3601}),
            ("g", "c", {"max_seconds": True}), ("g", "c", {"max_seconds": "300"}),
            ("g", "c", {"max_tokens": 999}), ("g", "c", {"max_tokens": 500001}),
            ("g", "c", {"max_tokens": True}), ("g", "c", {"max_tokens": 1000.0}),
        ]:
            with pytest.raises(GoalValidationError):
                store.create_goal(goal_text, criteria, **kw)
        # valid boundaries
        ok1 = store.create_goal("g", "c", max_rounds=1, max_seconds=30, max_tokens=1000)
        ok2 = store.create_goal("g2", "c2", max_rounds=10, max_seconds=3600, max_tokens=500000)
        assert ok1["max_rounds"] == 1 and ok2["max_tokens"] == 500000
        assert validate_goal_input("g", "c")["max_rounds"] == 3
        assert store.get_goal(999) is None
    finally:
        store.close()


def test_goal_tables_rounds_progress_and_persistence(tmp_path):
    db = tmp_path / "plans.db"
    store = PlanStore(db)
    try:
        with sqlite3.connect(str(db)) as raw:
            tables = {r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            assert {"goal_runs", "goal_rounds"} <= tables
            gcols = {r[1] for r in raw.execute("PRAGMA table_info(goal_runs)")}
            assert {"id", "goal", "done_criteria", "max_rounds", "max_seconds", "max_tokens",
                    "used_seconds", "used_tokens", "status", "current_round",
                    "approach_history_json", "error", "created_at", "updated_at"} <= gcols
            rcols = {r[1] for r in raw.execute("PRAGMA table_info(goal_rounds)")}
            assert {"goal_id", "round_no", "approach", "prompt", "output", "evidence_status",
                    "ok", "failure_signature", "tokens", "seconds", "started_at", "finished_at"} <= rcols

        goal = store.create_goal("Build feature", "Tests pass", max_rounds=5, max_seconds=120, max_tokens=5000)
        gid = goal["id"]
        r1 = store.add_goal_round(
            gid, approach="direct", prompt="p1", output="o1", evidence_status="reported_done",
            ok=False, failure_signature="evidence:reported_done", tokens=120, seconds=2.5,
            started_at=10.0, finished_at=12.5,
        )
        assert r1["round_no"] == 1 and r1["ok"] is False and r1["tokens"] == 120 and r1["seconds"] == 2.5
        r2 = store.add_goal_round(
            gid, round_no=2, approach="stepwise", prompt="p2", output="o2",
            evidence_status="verified", ok=True, tokens=80, seconds=1.5,
            started_at=13.0, finished_at=14.5,
        )
        assert r2["round_no"] == 2 and r2["ok"] is True
        with pytest.raises(ValueError):
            store.add_goal_round(gid, round_no=1, approach="direct")
        with pytest.raises(GoalNotFound):
            store.add_goal_round(999, approach="direct")
        assert [r["round_no"] for r in store.list_goal_rounds(gid)] == [1, 2]
        assert store.get_goal_round(gid, 1)["evidence_status"] == "reported_done"
        assert store.get_goal_round(gid, 9) is None

        updated = store.update_goal(
            gid, status="completed", current_round=2, used_tokens=200, used_seconds=4.0,
            approach_history=["direct", "stepwise"], error="",
        )
        assert updated["status"] == "completed" and updated["current_round"] == 2
        assert updated["used_tokens"] == 200 and updated["used_seconds"] == 4.0
        assert updated["approach_history"] == ["direct", "stepwise"]
        assert len(updated["rounds"]) == 2
        assert store.update_goal(999, status="running") is None
        with pytest.raises(ValueError):
            store.update_goal(gid, status="bogus")

        summaries = store.list_goals(limit=50)
        assert len(summaries) == 1
        item = summaries[0]
        assert "rounds" not in item and item["id"] == gid and item["status"] == "completed"
        assert item["progress"] == {
            "current_round": 2, "max_rounds": 5, "used_tokens": 200, "max_tokens": 5000,
            "used_seconds": 4.0, "max_seconds": 120.0,
        }
        assert store.list_goals(limit=0)[0]["id"] == gid
    finally:
        store.close()

    reopened = PlanStore(db)
    try:
        loaded = reopened.get_goal(gid)
        assert loaded["status"] == "completed" and loaded["current_round"] == 2
        assert loaded["approach_history"] == ["direct", "stepwise"]
        assert [r["round_no"] for r in loaded["rounds"]] == [1, 2]
        assert loaded["rounds"][1]["approach"] == "stepwise"
        assert reopened.list_goals()[0]["progress"]["used_tokens"] == 200
    finally:
        reopened.close()


# ---------------------------------------------------------------- runner
@pytest.mark.asyncio
async def test_goal_verified_on_first_round(tmp_path):
    store = make_store(tmp_path)
    try:
        calls = []

        async def fake(prompt, session_id):
            calls.append((prompt, session_id))
            return {"ok": True, "output": "verified result", "evidence_status": "verified",
                    "tokens": 150, "seconds": 2.0}

        runner = PersistentGoalRunner(store, fake)
        goal = runner.create_goal("Ship feature", "Tests pass and evidence verified",
                                  max_rounds=3, max_seconds=300, max_tokens=5000)
        result = await runner.run(goal["id"])
        assert result["status"] == "completed" and result["error"] == ""
        assert result["current_round"] == 1 and result["used_tokens"] == 150
        assert result["used_seconds"] == 2.0 and result["approach_history"] == ["direct"]
        r = result["rounds"][0]
        assert r["approach"] == "direct" and r["evidence_status"] == "verified"
        assert r["ok"] is True and r["failure_signature"] == "" and r["tokens"] == 150
        assert "Ship feature" in calls[0][0] and "Tests pass and evidence verified" in calls[0][0]
        assert "Approach: direct" in calls[0][0]
        assert calls[0][1].startswith(f"goal-{goal['id']}-r1-")
        assert len(calls) == 1
        assert await runner.resume(goal["id"]) == result  # terminal goal unchanged
        assert await runner.stop(goal["id"]) == result
    finally:
        store.close()


@pytest.mark.asyncio
async def test_goal_exhausts_rounds_changes_approach_and_summarizes_previous_rounds(tmp_path):
    store = make_store(tmp_path)
    try:
        prompts = []

        async def fake(prompt, session_id):
            prompts.append(prompt)
            return {"ok": True, "output": f"attempt output {len(prompts)}",
                    "evidence_status": "reported_done", "tokens": 10, "seconds": 1.0}

        runner = PersistentGoalRunner(store, fake)
        goal = runner.create_goal("Fix bug", "Regression test verified", max_rounds=4,
                                  max_seconds=300, max_tokens=5000)
        result = await runner.run(goal["id"])
        assert result["status"] == "completed_unverified"
        assert "max_rounds" in result["error"] and "without verified evidence" in result["error"]
        assert [r["approach"] for r in result["rounds"]] == ["direct", "direct", "stepwise", "verify-first"]
        assert result["approach_history"] == ["direct", "direct", "stepwise", "verify-first"]
        assert all(r["evidence_status"] == "reported_done" and r["ok"] is True for r in result["rounds"])
        assert all(r["failure_signature"] == "evidence:reported_done" for r in result["rounds"])
        assert result["used_tokens"] == 40 and result["used_seconds"] == 4.0
        assert result["current_round"] == 4
        # prompt of round 3 uses changed approach and includes previous rounds summary
        assert "Approach: stepwise" in prompts[2]
        assert "Previous rounds summary" in prompts[2]
        assert "attempt output 2" in prompts[2] and "Round 2" in prompts[2]
        assert "Approach instructions" in prompts[2]
        assert "verify-first" in prompts[3] and "Approach: verify-first" in prompts[3]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_goal_failure_signature_repeat_rules_and_explicit_signature(tmp_path):
    store = make_store(tmp_path)
    try:
        # different signatures each round -> approach never forced to change
        sigs = iter(["error:a", "error:b", "error:c"])

        async def fake_diff(prompt, session_id):
            return {"ok": False, "error": next(sigs), "evidence_status": "reported_done",
                    "tokens": 1, "seconds": 1}

        runner = PersistentGoalRunner(store, fake_diff)
        g1 = runner.create_goal("g1", "c1", max_rounds=3)
        res1 = await runner.run(g1["id"])
        assert res1["status"] == "completed_unverified"
        assert [r["approach"] for r in res1["rounds"]] == ["direct", "direct", "direct"]

        # explicit failure_signature is honored and repeated twice triggers switch
        async def fake_explicit(prompt, session_id):
            return {"ok": False, "error": "tool exploded", "evidence_status": "reported_done",
                    "failure_signature": "tool-fail-X", "tokens": 1, "seconds": 1}

        runner2 = PersistentGoalRunner(store, fake_explicit)
        g2 = runner2.create_goal("g2", "c2", max_rounds=3)
        res2 = await runner2.run(g2["id"])
        assert [r["failure_signature"] for r in res2["rounds"]] == ["tool-fail-X"] * 3
        assert [r["approach"] for r in res2["rounds"]] == ["direct", "direct", "stepwise"]
        assert res2["approach_history"] == ["direct", "direct", "stepwise"]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_goal_budget_tokens_and_seconds_stop_after_one_round_margin(tmp_path):
    store = make_store(tmp_path)
    try:
        calls = []

        async def fake_tokens(prompt, session_id):
            calls.append(1)
            return {"evidence_status": "reported_done", "output": "x", "tokens": 600, "seconds": 1}

        runner = PersistentGoalRunner(store, fake_tokens)
        g1 = runner.create_goal("Token budget", "verified", max_rounds=10, max_seconds=300, max_tokens=1000)
        res1 = await runner.run(g1["id"])
        assert res1["status"] == "completed_unverified"
        assert "max_tokens" in res1["error"] and "without verified evidence" in res1["error"]
        assert len(res1["rounds"]) == 2 and len(calls) == 2
        assert res1["used_tokens"] == 1200  # one in-flight round may exceed by a round margin

        calls2 = []

        async def fake_seconds(prompt, session_id):
            calls2.append(1)
            return {"evidence_status": "reported_done", "output": "x", "tokens": 1, "seconds": 200}

        runner2 = PersistentGoalRunner(store, fake_seconds)
        g2 = runner2.create_goal("Time budget", "verified", max_rounds=10, max_seconds=300, max_tokens=5000)
        res2 = await runner2.run(g2["id"])
        assert res2["status"] == "completed_unverified"
        assert "max_seconds" in res2["error"]
        assert len(res2["rounds"]) == 2 and len(calls2) == 2
        assert res2["used_seconds"] == 400.0

        # verified round wins even if it crosses the budget during that round
        async def fake_verify(prompt, session_id):
            return {"evidence_status": "verified", "output": "done", "tokens": 5000, "seconds": 400}

        runner3 = PersistentGoalRunner(store, fake_verify)
        g3 = runner3.create_goal("Verified over budget", "verified", max_rounds=2, max_seconds=300, max_tokens=1000)
        res3 = await runner3.run(g3["id"])
        assert res3["status"] == "completed" and len(res3["rounds"]) == 1
    finally:
        store.close()


@pytest.mark.asyncio
async def test_goal_pause_finishes_current_round_then_resume_continues(tmp_path):
    store = make_store(tmp_path)
    try:
        started = asyncio.Event()
        release = asyncio.Event()
        calls = []

        async def fake(prompt, session_id):
            calls.append(prompt)
            if len(calls) == 1:
                started.set()
                await release.wait()
                return {"evidence_status": "reported_done", "output": "first round done",
                        "failure_signature": "evidence:reported_done", "tokens": 10, "seconds": 1}
            return {"evidence_status": "verified", "output": "second round verified",
                    "tokens": 12, "seconds": 2}

        runner = PersistentGoalRunner(store, fake)
        goal = runner.create_goal("Pause goal", "criteria", max_rounds=3, max_seconds=300, max_tokens=5000)
        task = runner.start(goal["id"])
        await asyncio.wait_for(started.wait(), timeout=2)
        paused = await runner.pause(goal["id"])
        assert paused["status"] == "paused"
        assert not task.done() and len(calls) == 1  # running round is not killed
        release.set()
        await asyncio.wait_for(task, timeout=2)
        current = store.get_goal(goal["id"])
        assert current["status"] == "paused"
        assert current["current_round"] == 1 and len(current["rounds"]) == 1
        assert current["used_tokens"] == 10 and len(calls) == 1
        # resume continues from round 2 using persisted state
        resumed = await runner.resume(goal["id"])
        assert resumed["status"] == "running"
        final = await runner.run(goal["id"])
        assert final["status"] == "completed"
        assert [r["round_no"] for r in final["rounds"]] == [1, 2]
        assert final["current_round"] == 2 and final["used_tokens"] == 22
        assert "Previous rounds summary" in calls[1] and "first round done" in calls[1]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_goal_stop_cancels_round_and_single_runner_per_goal(tmp_path):
    store = make_store(tmp_path)
    try:
        started = asyncio.Event()
        release = asyncio.Event()
        calls = []

        async def fake(prompt, session_id):
            calls.append(prompt)
            started.set()
            await release.wait()
            return {"evidence_status": "verified", "output": "done", "tokens": 10, "seconds": 1}

        runner = PersistentGoalRunner(store, fake)
        goal = runner.create_goal("Stop goal", "criteria", max_rounds=2)
        t1 = runner.start(goal["id"])
        t2 = runner.start(goal["id"])
        assert t1 is t2  # never more than one active runner per goal
        assert runner.active_goal_ids() == [goal["id"]]
        await asyncio.wait_for(started.wait(), timeout=2)
        stopped = await runner.stop(goal["id"])
        assert stopped["status"] == "stopped" and stopped["error"] == "goal stopped"
        assert len(stopped["rounds"]) == 0 and stopped["current_round"] == 0
        assert t1.done() and len(calls) == 1
        # stopping a terminal goal is a no-op
        again = await runner.stop(goal["id"])
        assert again["status"] == "stopped"

        # stop a queued goal before any runner starts
        g2 = runner.create_goal("Queued stop", "criteria")
        stopped2 = await runner.stop(g2["id"])
        assert stopped2["status"] == "stopped" and stopped2["rounds"] == []
        with pytest.raises(GoalNotFound):
            await runner.stop(9999)
        with pytest.raises(GoalNotFound):
            await runner.pause(9999)
    finally:
        store.close()


@pytest.mark.asyncio
async def test_goal_resume_after_reopen_from_persisted_paused_state(tmp_path):
    db = tmp_path / "plans.db"
    store = PlanStore(db)
    goal = store.create_goal("Persisted goal", "Verified criteria", max_rounds=3,
                             max_seconds=300, max_tokens=5000)
    gid = goal["id"]
    store.add_goal_round(gid, round_no=1, approach="direct", prompt="round1 prompt",
                         output="round1 output", evidence_status="reported_done", ok=False,
                         failure_signature="evidence:reported_done", tokens=50, seconds=3.0,
                         started_at=1.0, finished_at=4.0)
    store.update_goal(gid, status="paused", current_round=1, used_tokens=50, used_seconds=3.0,
                      approach_history=["direct"])
    store.close()

    reopened = PlanStore(db)
    try:
        prompts = []

        async def fake(prompt, session_id):
            prompts.append(prompt)
            return {"evidence_status": "verified", "output": "fixed", "tokens": 20, "seconds": 2}

        runner = PersistentGoalRunner(reopened, fake)
        result = await runner.run(gid)
        assert result["status"] == "completed"
        assert [r["round_no"] for r in result["rounds"]] == [1, 2]
        assert result["rounds"][1]["approach"] == "direct"
        assert result["used_tokens"] == 70 and result["used_seconds"] == 5.0
        assert "round1 output" in prompts[0] and "Round 1" in prompts[0]
    finally:
        reopened.close()


@pytest.mark.asyncio
async def test_goal_runner_exception_is_recorded_and_budget_ends_unverified(tmp_path):
    store = make_store(tmp_path)
    try:
        async def broken(prompt, session_id):
            raise RuntimeError("child crashed")

        runner = PersistentGoalRunner(store, broken)
        goal = runner.create_goal("Crashes", "criteria", max_rounds=2)
        res = await runner.run(goal["id"])
        assert res["status"] == "completed_unverified"
        assert len(res["rounds"]) == 2
        assert all(not r["ok"] and "child crashed" in r["failure_signature"] for r in res["rounds"])
        assert res["approach_history"] == ["direct", "direct"]
    finally:
        store.close()
