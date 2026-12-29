"""Tests de las mejoras de carga y reutilización de audiencias (ING-39)."""

import io
import json
import zipfile

import pytest

from app import create_app
from app.api import graph as graph_api
from app.models.project import ProjectManager, ProjectStatus
from app.services.simulation_manager import SimulationManager
from app.utils import fast_mode
from app.utils.file_parser import FileParser


# ---------------------------------------------------------------- helpers

def _make_docx(path, paragraphs):
    body = "".join(
        f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>" for text in paragraphs
    )
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/></Relationships>'
    )
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", document)


def _make_xlsx(path):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Precios"
    ws.append(["Producto", "Precio USD"])
    ws.append(["Silla ergonomica SPM", 249])
    ws.append(["Escritorio regulable", 399])
    wb.save(path)


# ---------------------------------------------------------------- FileParser

def test_file_parser_reads_docx_as_markdown(tmp_path):
    path = tmp_path / "propuesta.docx"
    _make_docx(path, ["Propuesta SPM Equipamientos", "Sillas ergonomicas para oficinas en Montevideo"])

    assert FileParser.is_supported(str(path))
    text = FileParser.extract_text(str(path))
    assert "Propuesta SPM Equipamientos" in text
    assert "Montevideo" in text


def test_file_parser_reads_xlsx_as_markdown_table(tmp_path):
    path = tmp_path / "precios.xlsx"
    _make_xlsx(path)

    assert FileParser.is_supported(str(path))
    text = FileParser.extract_text(str(path))
    assert "Silla ergonomica SPM" in text
    assert "249" in text
    assert "|" in text  # tabla Markdown


def test_allowed_extensions_include_office():
    from app.config import Config

    for ext in ("pdf", "md", "txt", "docx", "xlsx", "pptx"):
        assert ext in Config.ALLOWED_EXTENSIONS
        assert graph_api.allowed_file(f"archivo.{ext}")


# ---------------------------------------------------------------- fast mode

class _CapturingGenerator:
    calls = []

    def generate(self, **kwargs):
        _CapturingGenerator.calls.append(kwargs)
        return {"entity_types": [], "edge_types": [], "analysis_summary": "ok"}


class _FakeLLM:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = 0

    def chat(self, messages, **kwargs):
        self.calls += 1
        if self.error:
            raise self.error
        return self.result


def _post_long_doc(client, fast, content):
    data = {
        "simulation_requirement": "Como reaccionan los clientes?",
        "files": (io.BytesIO(content.encode("utf-8")), "catalogo.md"),
    }
    if fast is not None:
        data["fast_mode"] = fast
    return client.post("/api/graph/ontology/generate", data=data, content_type="multipart/form-data")


@pytest.fixture
def isolated_projects(tmp_path, monkeypatch):
    monkeypatch.setattr(ProjectManager, "PROJECTS_DIR", str(tmp_path / "projects"))
    monkeypatch.setattr(graph_api, "OntologyGenerator", _CapturingGenerator)
    _CapturingGenerator.calls = []
    return tmp_path


def test_fast_mode_condenses_long_documents(isolated_projects, monkeypatch):
    summary = "# Resumen\n\n" + "- Entidad SPM, precio 249 USD, Montevideo.\n" * 20
    fake = _FakeLLM(result=summary)
    monkeypatch.setattr(fast_mode, "LLMClient", fake, raising=False)
    import app.utils.llm_client as llm_module
    monkeypatch.setattr(llm_module, "LLMClient", lambda *a, **k: fake)

    long_text = "SPM Equipamientos vende sillas ergonomicas. " * 300
    assert len(long_text) > fast_mode.FAST_MODE_THRESHOLD

    app = create_app()
    app.config.update(TESTING=True)
    response = _post_long_doc(app.test_client(), "true", long_text)

    assert response.status_code == 200, response.get_data(as_text=True)
    body = response.json["data"]
    assert body["fast_mode"] is True
    assert body["fast_mode_applied"] is True
    assert fake.calls == 1
    assert _CapturingGenerator.calls[0]["document_texts"] == [summary.strip()]
    saved = ProjectManager.get_extracted_text(body["project_id"])
    assert saved == summary.strip()


def test_fast_mode_falls_back_to_original_when_llm_fails(isolated_projects, monkeypatch):
    fake = _FakeLLM(error=RuntimeError("provider down"))
    import app.utils.llm_client as llm_module
    monkeypatch.setattr(llm_module, "LLMClient", lambda *a, **k: fake)

    long_text = "Documento largo sobre oficinas. " * 300
    app = create_app()
    app.config.update(TESTING=True)
    response = _post_long_doc(app.test_client(), "true", long_text)

    assert response.status_code == 200
    body = response.json["data"]
    assert body["fast_mode_applied"] is False
    assert fake.calls == 1
    assert long_text.strip() in ProjectManager.get_extracted_text(body["project_id"])


def test_without_fast_mode_long_document_is_not_summarized(isolated_projects, monkeypatch):
    fake = _FakeLLM(result="x" * 1000)
    import app.utils.llm_client as llm_module
    monkeypatch.setattr(llm_module, "LLMClient", lambda *a, **k: fake)

    long_text = "Documento largo sin modo rapido. " * 300
    app = create_app()
    app.config.update(TESTING=True)
    response = _post_long_doc(app.test_client(), None, long_text)

    assert response.status_code == 200
    assert response.json["data"]["fast_mode_applied"] is False
    assert fake.calls == 0


def test_fast_mode_skips_short_documents(isolated_projects, monkeypatch):
    fake = _FakeLLM(result="x" * 1000)
    import app.utils.llm_client as llm_module
    monkeypatch.setattr(llm_module, "LLMClient", lambda *a, **k: fake)

    app = create_app()
    app.config.update(TESTING=True)
    response = _post_long_doc(app.test_client(), "true", "Texto corto.")

    assert response.status_code == 200
    assert response.json["data"]["fast_mode_applied"] is False
    assert fake.calls == 0


# ---------------------------------------------------------------- reuse audience

@pytest.fixture
def graph_project(tmp_path, monkeypatch):
    monkeypatch.setattr(ProjectManager, "PROJECTS_DIR", str(tmp_path / "projects"))
    monkeypatch.setattr(SimulationManager, "SIMULATION_DATA_DIR", str(tmp_path / "simulations"))
    project = ProjectManager.create_project(name="SPM")
    project.simulation_requirement = "Pregunta original"
    project.graph_id = "mirofish_graph_test"
    project.status = ProjectStatus.GRAPH_COMPLETED
    ProjectManager.save_project(project)
    return project


def test_create_simulation_reuses_graph_with_new_requirement(graph_project):
    app = create_app()
    app.config.update(TESTING=True)
    client = app.test_client()

    first = client.post("/api/simulation/create", json={
        "project_id": graph_project.project_id,
        "graph_id": graph_project.graph_id,
    })
    assert first.status_code == 200
    first_id = first.json["data"]["simulation_id"]

    second = client.post("/api/simulation/create", json={
        "project_id": graph_project.project_id,
        "graph_id": graph_project.graph_id,
        "simulation_requirement": "  Que pasa si SPM ofrece financiacion en 12 cuotas?  ",
    })
    assert second.status_code == 200, second.get_data(as_text=True)
    second_id = second.json["data"]["simulation_id"]
    assert second_id != first_id
    assert second.json["data"]["graph_id"] == graph_project.graph_id

    manager = SimulationManager()
    first_state = manager.get_simulation(first_id)
    second_state = manager.get_simulation(second_id)
    assert first_state is not None and second_state is not None
    assert first_state.simulation_requirement is None
    assert second_state.simulation_requirement == "Que pasa si SPM ofrece financiacion en 12 cuotas?"
    assert second_state.project_id == graph_project.project_id

    # El proyecto y su pregunta original no se pisan
    reloaded = ProjectManager.get_project(graph_project.project_id)
    assert reloaded.simulation_requirement == "Pregunta original"
    assert reloaded.graph_id == graph_project.graph_id

    history = client.get("/api/simulation/history")
    assert history.status_code == 200
    by_id = {item["simulation_id"]: item for item in history.json["data"]}
    assert by_id[second_id]["simulation_requirement"] == "Que pasa si SPM ofrece financiacion en 12 cuotas?"
    assert by_id[first_id]["simulation_requirement"] == "Pregunta original"
    assert by_id[second_id]["graph_ready"] is True


def test_create_simulation_rejects_graph_from_other_project(graph_project):
    app = create_app()
    app.config.update(TESTING=True)
    response = app.test_client().post("/api/simulation/create", json={
        "project_id": graph_project.project_id,
        "graph_id": "mirofish_otro_grafo",
        "simulation_requirement": "Nueva pregunta",
    })
    assert response.status_code == 400
