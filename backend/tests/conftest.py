import pytest

from app.services import auth_service


@pytest.fixture(autouse=True)
def _isolated_auth(tmp_path_factory, monkeypatch):
    """
    Aísla la base de auth en un directorio temporal (nunca backend/uploads/auth.db) y,
    para los tests históricos de la API de negocio, desactiva la auth. Los tests de
    auth (test_auth_and_billing.py) vuelven a activarla en su propio fixture.
    """
    db_dir = tmp_path_factory.mktemp("authdb")
    monkeypatch.setenv("AUTH_DB_PATH", str(db_dir / "auth.db"))
    monkeypatch.setenv("AUTH_DISABLED", "true")
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    auth_service.reset_schema_cache()
    yield
    auth_service.reset_schema_cache()
