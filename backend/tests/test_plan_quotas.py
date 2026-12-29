"""Registro gratis y cupos reales por plan."""

import pytest

from app import create_app
from app.models.project import ProjectManager
from app.services import auth_service
from app.services.report_agent import ReportManager
from app.services.simulation_manager import SimulationManager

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


def register(client, email, password="password-123"):
    return client.post("/api/auth/register", json={"email": email, "password": password})


def login(client, email, password):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def make_user(email, plan):
    return auth_service.create_user(
        email,
        password="password-123",
        role="user",
        plan=plan,
        subscription_status="active",
    )


def test_free_registration_creates_active_free_account(client):
    response = register(client, "nuevo@example.com")
    assert response.status_code == 201
    body = response.json
    assert body["authenticated"] is True
    assert body["user"]["plan"] == "free"
    assert body["user"]["simulations_used"] == 0
    assert body["user"]["simulations_limit"] == 1
    assert body["user"]["features"]["deep_mode"] is False
    assert body["user"]["features"]["interviews"] is False

    me = client.get("/api/auth/me").json
    assert me["authenticated"] is True
    assert me["plan"] == "free"
    assert me["simulations_limit"] == 1
    assert me["has_access"] is True

    duplicate = register(client, "nuevo@example.com")
    assert duplicate.status_code == 409
    assert duplicate.json["code"] == "email_taken"


def _seed_usage(email, kind, count, prefix="sim"):
    user = auth_service.get_user_by_email(email)
    for i in range(count):
        auth_service.record_usage(user["id"], f"{prefix}_{kind}_{i}", kind)


def test_free_quota_is_one_simulation_and_blocks_deep_mode_and_interviews(client):
    register(client, "gratis@example.com")
    user = auth_service.get_user_by_email("gratis@example.com")
    auth_service.record_usage(user["id"], "sim_used", "simulation")

    blocked = client.post("/api/simulation/start", json={"simulation_id": "sim_missing"})
    assert blocked.status_code == 403
    assert blocked.json["code"] == "free_quota_exceeded"
    assert "gratuita" in blocked.json["error"]

    deep = client.post(
        "/api/simulation/start",
        json={"simulation_id": "sim_missing", "max_rounds": 40},
    )
    assert deep.status_code == 403
    assert deep.json["code"] == "deep_mode_requires_pro"

    interview = client.post(
        "/api/simulation/interview",
        json={"simulation_id": "sim_missing", "agent_id": 0, "prompt": "hola"},
    )
    assert interview.status_code == 403
    assert interview.json["code"] == "interviews_require_pro"

    project = ProjectManager.create_project(name="audiencia")
    reuse = client.post(
        "/api/simulation/create",
        json={"project_id": project.project_id, "graph_id": "mirofish_test", "simulation_requirement": "otra pregunta"},
    )
    assert reuse.status_code == 403
    assert reuse.json["code"] == "reuse_requires_starter"


def test_starter_allows_five_monthly_simulations_and_blocks_pro_features(client):
    make_user("starter@example.com", "starter")
    login(client, "starter@example.com", "password-123")
    me = client.get("/api/auth/me").json
    assert me["plan"] == "starter"
    assert me["simulations_limit"] == 5
    assert me["features"]["deep_mode"] is False
    assert me["features"]["reuse_limit"] == 2

    _seed_usage("starter@example.com", "simulation", 5)
    blocked = client.post("/api/simulation/start", json={"simulation_id": "sim_missing"})
    assert blocked.status_code == 403
    assert blocked.json["code"] == "starter_quota_exceeded"

    deep = client.post(
        "/api/simulation/start",
        json={"simulation_id": "sim_missing", "max_rounds": 80},
    )
    assert deep.status_code == 403
    assert deep.json["code"] == "deep_mode_requires_pro"

    interview = client.post(
        "/api/simulation/interview/batch",
        json={"simulation_id": "sim_missing", "interviews": []},
    )
    assert interview.status_code == 403
    assert interview.json["code"] == "interviews_require_pro"

    _seed_usage("starter@example.com", "reuse", 2, prefix="reuse")
    project = ProjectManager.create_project(name="audiencia")
    reuse = client.post(
        "/api/simulation/create",
        json={"project_id": project.project_id, "graph_id": "mirofish_test", "simulation_requirement": "variante"},
    )
    assert reuse.status_code == 403
    assert reuse.json["code"] == "starter_reuse_exceeded"


def test_pro_allows_deep_mode_and_interviews_until_fifteen(client):
    make_user("pro@example.com", "pro")
    login(client, "pro@example.com", "password-123")
    me = client.get("/api/auth/me").json
    assert me["plan"] == "pro"
    assert me["simulations_limit"] == 15
    assert me["features"]["deep_mode"] is True
    assert me["features"]["interviews"] is True
    assert me["features"]["reuse_limit"] is None

    deep = client.post(
        "/api/simulation/start",
        json={"simulation_id": "sim_missing", "max_rounds": 80},
    )
    assert deep.status_code == 404

    interview = client.post(
        "/api/simulation/interview",
        json={"simulation_id": "sim_missing", "agent_id": 0, "prompt": "hola"},
    )
    assert interview.status_code != 403

    _seed_usage("pro@example.com", "simulation", 15)
    blocked = client.post("/api/simulation/start", json={"simulation_id": "sim_missing"})
    assert blocked.status_code == 403
    assert blocked.json["code"] == "pro_quota_exceeded"


def test_admin_is_unlimited(client):
    login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    me = client.get("/api/auth/me").json
    assert me["plan"] == "admin"
    assert me["simulations_limit"] is None
    assert me["features"]["deep_mode"] is True
    assert me["features"]["interviews"] is True

    admin = auth_service.get_user_by_email(ADMIN_EMAIL)
    for i in range(20):
        auth_service.record_usage(admin["id"], f"sim_admin_{i}", "simulation")

    started = client.post(
        "/api/simulation/start",
        json={"simulation_id": "sim_missing", "max_rounds": 120},
    )
    assert started.status_code == 404

    interview = client.post(
        "/api/simulation/interview/all",
        json={"simulation_id": "sim_missing", "prompt": "hola"},
    )
    assert interview.status_code != 403
