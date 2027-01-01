"""Regresión: el hilo de preparación (paso 2) no debe morir por scoping de variables.

El commit c1cdba2 agregó en run_prepare una lectura de `state.project_id` para el
medidor de costos, pero run_prepare reasigna `state` más abajo, así que `state`
es local y el hilo moría con UnboundLocalError antes de marcar la tarea como
"processing": la preparación quedaba en "pending" para siempre.
"""

import threading
import time

import pytest

from app import create_app
from app.api import simulation as simulation_api
from app.config import Config
from app.models.project import ProjectManager
from app.models.task import TaskManager
from app.services import llm_usage
from app.services.simulation_manager import SimulationManager, SimulationStatus
from app.services.zep_entity_reader import FilteredEntities


class _SyncThread:
    """Ejecuta el target en el mismo hilo para que el test sea determinista."""

    def __init__(self, target=None, args=(), kwargs=None, daemon=None):
        self._target = target
        self._args = args
        self._kwargs = kwargs or {}

    def start(self):
        self._target(*self._args, **self._kwargs)


class _Reader:
    def filter_defined_entities(self, **kwargs):
        return FilteredEntities(entities=[], entity_types=set(), total_count=0, filtered_count=0)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(ProjectManager, "PROJECTS_DIR", str(tmp_path / "projects"))
    monkeypatch.setattr(SimulationManager, "SIMULATION_DATA_DIR", str(tmp_path / "simulations"))
    monkeypatch.setattr(Config, "OASIS_SIMULATION_DATA_DIR", str(tmp_path / "simulations"))
    monkeypatch.setattr(simulation_api, "ZepEntityReader", _Reader)
    monkeypatch.setattr(threading, "Thread", _SyncThread)
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def _new_simulation():
    project = ProjectManager.create_project(name="Regresión prepare")
    project.simulation_requirement = "Compará Opción A vs. Opción B"
    ProjectManager.save_project(project)
    state = SimulationManager().create_simulation(project_id=project.project_id, graph_id="graph_test")
    return project, state


def test_prepare_thread_starts_and_records_usage_context(env, monkeypatch):
    project, state = _new_simulation()
    seen = {}

    def fake_prepare(self, simulation_id, **kwargs):
        # Simula una llamada de IA de perfiles dentro del hilo de preparación.
        llm_usage.record_response(
            type("R", (), {"model": "openai/gpt-6-luna", "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15, "cost": 0.0001}})(),
            "openai/gpt-6-luna",
        )
        seen["ctx"] = llm_usage.get_usage_context()
        result = self.get_simulation(simulation_id)
        result.status = SimulationStatus.READY
        self._save_simulation_state(result)
        return result

    monkeypatch.setattr(SimulationManager, "prepare_simulation", fake_prepare)

    res = env.post("/api/simulation/prepare", json={"simulation_id": state.simulation_id})
    assert res.status_code == 200, res.json
    task_id = res.json["data"]["task_id"]

    status = env.post(
        "/api/simulation/prepare/status",
        json={"simulation_id": state.simulation_id, "task_id": task_id},
    ).json["data"]
    assert status["status"] == "completed", status
    assert seen["ctx"].get("project_id") == project.project_id
    assert seen["ctx"].get("simulation_id") == state.simulation_id
    assert seen["ctx"].get("stage") == "profiles"


def test_prepare_thread_failure_marks_task_failed(env, monkeypatch):
    project, state = _new_simulation()

    def boom(self, simulation_id, **kwargs):
        raise RuntimeError("fallo simulado")

    monkeypatch.setattr(SimulationManager, "prepare_simulation", boom)

    res = env.post("/api/simulation/prepare", json={"simulation_id": state.simulation_id})
    assert res.status_code == 200, res.json
    task_id = res.json["data"]["task_id"]
    task = TaskManager().get_task(task_id)
    # Con el bug, la tarea quedaba en "pending" y la simulación en "preparing".
    assert task.status.value == "failed"
    assert SimulationManager().get_simulation(state.simulation_id).status == SimulationStatus.FAILED


def test_report_thread_records_usage_context(env, monkeypatch):
    """El hilo del informe (paso 4) debe conservar proyecto y simulación en el medidor."""
    from app.api import report as report_api

    from app.models.project import ProjectStatus

    project, state = _new_simulation()
    project.status = ProjectStatus.GRAPH_COMPLETED
    project.graph_id = "graph_test"
    ProjectManager.save_project(project)
    seen = {}

    class FakeAgent:
        def __init__(self, **kwargs):
            pass

        def generate_report(self, progress_callback=None, report_id=None):
            seen["ctx"] = llm_usage.get_usage_context()
            from app.services.report_agent import ReportStatus
            return type("Rep", (), {"status": ReportStatus.COMPLETED, "report_id": report_id})()

    monkeypatch.setattr(report_api, "ReportAgent", FakeAgent)
    monkeypatch.setattr(report_api.ReportManager, "save_report", staticmethod(lambda report: None))
    monkeypatch.setattr(report_api, "register_graph_reader", lambda *a, **k: None)
    monkeypatch.setattr(report_api, "unregister_graph_reader", lambda *a, **k: None)
    from types import SimpleNamespace
    from app.services.simulation_runner import RunnerStatus

    monkeypatch.setattr(
        report_api.SimulationRunner,
        "get_run_state",
        classmethod(lambda cls, sid: SimpleNamespace(runner_status=RunnerStatus.COMPLETED)),
    )

    res = env.post("/api/report/generate", json={"simulation_id": state.simulation_id})
    assert res.status_code == 200, res.json
    deadline = time.time() + 5
    while "ctx" not in seen and time.time() < deadline:
        time.sleep(0.05)
    assert seen["ctx"].get("stage") == "report"
    assert seen["ctx"].get("project_id") == project.project_id
    assert seen["ctx"].get("simulation_id") == state.simulation_id
