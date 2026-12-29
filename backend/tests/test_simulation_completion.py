"""La corrida pasa a completed cuando ambas plataformas terminaron aunque el proceso siga vivo."""

import json

from app.services.simulation_runner import RunnerStatus, SimulationRunState, SimulationRunner


def _write_end(path, rounds=168):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"event_type": "simulation_end", "total_rounds": rounds, "total_actions": 10}) + "\n",
        encoding="utf-8",
    )


def test_finished_platforms_publish_completed_while_process_waits(monkeypatch, tmp_path):
    simulation_id = "sim_bd4c5bb25f6c"
    monkeypatch.setattr(SimulationRunner, "RUN_STATE_DIR", str(tmp_path))
    _write_end(tmp_path / simulation_id / "twitter" / "actions.jsonl")
    _write_end(tmp_path / simulation_id / "reddit" / "actions.jsonl")

    state = SimulationRunState(
        simulation_id=simulation_id,
        runner_status=RunnerStatus.RUNNING,
        current_round=168,
        total_rounds=168,
        twitter_current_round=168,
        reddit_current_round=168,
        twitter_completed=True,
        reddit_completed=True,
        twitter_running=False,
        reddit_running=False,
        process_pid=101,
    )
    SimulationRunner._save_run_state(state)
    SimulationRunner._graph_memory_enabled.pop(simulation_id, None)

    updated = SimulationRunner.complete_if_platforms_finished(simulation_id)
    assert updated.runner_status == RunnerStatus.COMPLETED
    assert updated.completed_at
    assert updated.process_pid == 101

    persisted = SimulationRunner.get_run_state(simulation_id)
    assert persisted.runner_status == RunnerStatus.COMPLETED


def test_unfinished_platform_stays_running(monkeypatch, tmp_path):
    simulation_id = "sim_partial"
    monkeypatch.setattr(SimulationRunner, "RUN_STATE_DIR", str(tmp_path))
    _write_end(tmp_path / simulation_id / "twitter" / "actions.jsonl")
    reddit = tmp_path / simulation_id / "reddit" / "actions.jsonl"
    reddit.parent.mkdir(parents=True, exist_ok=True)
    reddit.write_text('{"event_type":"round_end","round":10}\n', encoding="utf-8")

    state = SimulationRunState(
        simulation_id=simulation_id,
        runner_status=RunnerStatus.RUNNING,
        total_rounds=168,
        twitter_current_round=168,
        reddit_current_round=10,
        twitter_completed=True,
        reddit_completed=False,
        reddit_running=True,
    )
    SimulationRunner._save_run_state(state)

    updated = SimulationRunner.complete_if_platforms_finished(simulation_id)
    assert updated.runner_status == RunnerStatus.RUNNING
