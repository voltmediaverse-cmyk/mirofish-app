"""Tope de 60 rondas en Pro, medidor de costos de IA y soporte OpenRouter."""

from types import SimpleNamespace

import pytest
from flask import g

from app import create_app
from app.config import Config, openai_client_kwargs
from app.models.project import ProjectManager
from app.services import auth_service, llm_usage, plan_guard
from app.services.report_agent import ReportManager
from app.services.simulation_manager import SimulationManager
from app.utils.llm_client import LLMClient

ADMIN_EMAIL = "voltmediaverse@gmail.com"
ADMIN_PASSWORD = "admin-test-password-123"


@pytest.fixture
def app(tmp_path, monkeypatch):
    for name in ("AUTH_DISABLED", "COOKIE_SECURE", "FLASK_ENV"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AUTH_DB_PATH", str(tmp_path / "auth.db"))
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-secret-key")
    monkeypatch.setenv("ADMIN_EMAIL", ADMIN_EMAIL)
    monkeypatch.setenv("ADMIN_PASSWORD", ADMIN_PASSWORD)
    for sub in ("projects", "simulations", "reports"):
        (tmp_path / sub).mkdir()
    monkeypatch.setattr(ProjectManager, "PROJECTS_DIR", str(tmp_path / "projects"))
    monkeypatch.setattr(SimulationManager, "SIMULATION_DATA_DIR", str(tmp_path / "simulations"))
    monkeypatch.setattr(ReportManager, "REPORTS_DIR", str(tmp_path / "reports"))
    auth_service.reset_schema_cache()
    auth_service.login_limiter.reset()
    application = create_app()
    application.config.update(TESTING=True)
    yield application
    auth_service.reset_schema_cache()


@pytest.fixture
def client(app):
    return app.test_client()


def login(client, email, password="password-123"):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def make_user(email, plan):
    return auth_service.create_user(
        email, password="password-123", role="user", plan=plan, subscription_status="active"
    )


# ------------------------------------------------------------------ tope Pro

def test_pro_reports_max_rounds_60(client):
    make_user("pro@example.com", "pro")
    login(client, "pro@example.com")
    me = client.get("/api/auth/me").json
    assert me["features"]["max_rounds"] == 60


def test_pro_round_cap_clamps_missing_and_excessive_rounds(app):
    pro = make_user("pro2@example.com", "pro")
    with app.test_request_context("/"):
        g.current_user = pro
        assert plan_guard.apply_plan_round_cap(None) == 60
        assert plan_guard.apply_plan_round_cap(80) == 60
        assert plan_guard.apply_plan_round_cap(61) == 60
        assert plan_guard.apply_plan_round_cap(60) == 60
        assert plan_guard.apply_plan_round_cap(30) == 30
        assert plan_guard.apply_plan_round_cap(24) == 24


def test_admin_remains_unlimited_in_rounds(app, client):
    login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    me = client.get("/api/auth/me").json
    assert me["features"]["max_rounds"] is None
    admin = auth_service.get_user_by_email(ADMIN_EMAIL)
    with app.test_request_context("/"):
        g.current_user = admin
        assert plan_guard.apply_plan_round_cap(None) is None
        assert plan_guard.apply_plan_round_cap(168) == 168


def test_free_and_starter_keep_24(app):
    free = auth_service.create_user("f@example.com", password="password-123", plan="free", subscription_status="active")
    starter = make_user("s@example.com", "starter")
    with app.test_request_context("/"):
        for user in (free, starter):
            g.current_user = user
            assert plan_guard.apply_plan_round_cap(None) == 24


def test_pro_start_with_many_rounds_is_not_rejected(client):
    make_user("pro3@example.com", "pro")
    login(client, "pro3@example.com")
    res = client.post("/api/simulation/start", json={"simulation_id": "sim_missing", "max_rounds": 120})
    # Se acota a 60 y sigue hasta buscar la simulación (inexistente -> 404), sin 403.
    assert res.status_code == 404


# ------------------------------------------------------------------ medidor

class _Seq:
    def __init__(self, response):
        self.response = response

    def create(self, **kwargs):
        return self.response


def _completion(prompt, completion, cost=None, model="gpt-6-luna"):
    usage = SimpleNamespace(prompt_tokens=prompt, completion_tokens=completion, total_tokens=prompt + completion)
    if cost is not None:
        usage.cost = cost
    return SimpleNamespace(
        model=model,
        usage=usage,
        choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content="hola"))],
    )


def _llm(response, model="gpt-6-luna"):
    llm = object.__new__(LLMClient)
    llm.model = model
    llm.client = SimpleNamespace(chat=SimpleNamespace(completions=_Seq(response)))
    return llm


def _rows():
    with auth_service._db() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM llm_usage ORDER BY id").fetchall()]


def test_llm_client_records_usage_with_luna_price(app):
    llm_usage.set_usage_context(stage="ontology", project_id="proj_1")
    llm = _llm(_completion(1_000_000, 1_000_000))
    assert llm.chat([{"role": "user", "content": "hola"}]) == "hola"
    rows = _rows()
    assert len(rows) == 1
    assert rows[0]["stage"] == "ontology"
    assert rows[0]["project_id"] == "proj_1"
    assert rows[0]["total_tokens"] == 2_000_000
    assert rows[0]["estimated_cost_usd"] == pytest.approx(0.60)


def test_openrouter_direct_cost_is_preferred(app):
    llm_usage.set_usage_context(stage="report", simulation_id="sim_9")
    llm = _llm(_completion(1000, 1000, cost=0.0123), model="openai/gpt-6-luna")
    llm.chat([{"role": "user", "content": "hola"}])
    rows = _rows()
    assert rows[-1]["estimated_cost_usd"] == pytest.approx(0.0123)
    assert rows[-1]["simulation_id"] == "sim_9"


def test_usage_recording_failure_never_breaks_call(app, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("db down")

    monkeypatch.setattr(auth_service, "_db", boom)
    llm = _llm(_completion(10, 10))
    assert llm.chat([{"role": "user", "content": "hola"}]) == "hola"


def test_admin_costs_endpoint_permissions_and_shape(app, client):
    user = make_user("u@example.com", "pro")
    llm_usage.set_usage_context(stage="profiles", project_id="proj_a", simulation_id="sim_a", user_id=user["id"])
    llm_usage.record_response(_completion(1000, 500), "gpt-6-luna")
    llm_usage.reset_usage_context()
    llm_usage.set_usage_context(stage="report", project_id="proj_b")
    llm_usage.record_response(_completion(2000, 1000), "gpt-6-luna")

    anon = client.get("/api/auth/admin/costs")
    assert anon.status_code in (401, 403)

    login(client, "u@example.com")
    denied = client.get("/api/auth/admin/costs")
    assert denied.status_code == 403

    client.post("/api/auth/logout")
    login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    ok = client.get("/api/auth/admin/costs")
    assert ok.status_code == 200
    body = ok.json
    assert body["success"] is True
    expected = (1500 * 0 + (1000 * 0.10 + 500 * 0.50) + (2000 * 0.10 + 1000 * 0.50)) / 1_000_000
    assert body["all_time_total_usd"] == pytest.approx(expected)
    assert body["month_total_usd"] == pytest.approx(expected)
    assert body["total_tokens"] == 4500
    stages = {s["stage"]: s for s in body["by_stage"]}
    assert stages["profiles"]["calls"] == 1
    assert stages["report"]["tokens"] == 3000
    runs = {r["key"]: r for r in body["recent_runs"]}
    assert runs["sim_a"]["user_email"] == "u@example.com"
    assert runs["sim_a"]["stages"] == ["profiles"]
    assert runs["proj_b"]["stages"] == ["report"]
    assert body["simulation_rounds_included"] is False
    assert "coverage_note" in body


# --------------------------------------------------------- OpenRouter / informe

def test_openrouter_headers_only_for_openrouter():
    kw = openai_client_kwargs("k", "https://openrouter.ai/api/v1")
    assert kw["default_headers"] == {"HTTP-Referer": "https://ensayia.com", "X-Title": "Ensayia"}
    assert "default_headers" not in openai_client_kwargs("k", "https://api.openai.com/v1")


def test_llm_client_passes_openrouter_headers(monkeypatch):
    captured = {}

    class FakeOpenAI:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr("app.utils.llm_client.OpenAI", FakeOpenAI)
    LLMClient(api_key="k", base_url="https://openrouter.ai/api/v1", model="openai/gpt-6-luna")
    assert captured["default_headers"]["X-Title"] == "Ensayia"


def test_report_agent_uses_report_model_with_fallback(monkeypatch):
    from app.services import report_agent as ra

    created = []

    class FakeLLM:
        def __init__(self, api_key=None, base_url=None, model=None):
            created.append((api_key, base_url, model))

    monkeypatch.setattr(ra, "LLMClient", FakeLLM)
    monkeypatch.setattr(ra, "ZepToolsService", lambda **kw: SimpleNamespace(**kw))
    monkeypatch.setattr(ra.ReportAgent, "_define_tools", lambda self: [])

    monkeypatch.setattr(Config, "REPORT_LLM_MODEL_NAME", None)
    monkeypatch.setattr(Config, "REPORT_LLM_BASE_URL", None)
    monkeypatch.setattr(Config, "REPORT_LLM_API_KEY", None)
    ra.ReportAgent(graph_id="g", simulation_id="s", simulation_requirement="x")
    assert created[-1] == (None, None, None)  # LLMClient cae a LLM_*

    monkeypatch.setattr(Config, "REPORT_LLM_MODEL_NAME", "anthropic/claude-sonnet-4")
    agent = ra.ReportAgent(graph_id="g", simulation_id="s", simulation_requirement="x")
    assert created[-1] == (None, None, "anthropic/claude-sonnet-4")
    assert agent.zep_tools.llm_client is agent.llm
