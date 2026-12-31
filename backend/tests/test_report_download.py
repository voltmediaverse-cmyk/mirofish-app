import os

import pymupdf
import pytest

from app import create_app
from app.api.report import build_report_download_filename
from app.services.report_agent import Report, ReportManager, ReportOutline, ReportStatus

REPORT_ID = "report_download123"
MARKDOWN = """# Predicción para España

Texto con **información importante**: áéíóúñÁÉÍÓÚÑ ¿¡ «» — – …

## Hallazgos

### Detalles

- Primera reacción
- Segunda reacción
  1. Paso anidado

1. Probar un piloto
2. Medir resultados

> «El público pide más información.»
"""


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(ReportManager, "REPORTS_DIR", str(tmp_path / "reports"))
    app = create_app()
    app.config["TESTING"] = True
    ReportManager.save_report(Report(
        report_id=REPORT_ID,
        simulation_id="sim_download",
        graph_id="graph_download",
        simulation_requirement="¿Qué opinará el público?",
        status=ReportStatus.COMPLETED,
        markdown_content=MARKDOWN,
        created_at="2026-12-29T12:00:00+00:00",
        completed_at="2026-12-29T12:05:00+00:00",
    ))
    return app.test_client()


def _text(data):
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        return "\n".join(page.get_text() for page in doc)


def test_download_report_pdf_spanish(client):
    response = client.get(f"/api/report/{REPORT_ID}/download?format=pdf")
    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert response.data.startswith(b"%PDF-")
    assert response.headers["Content-Disposition"] == 'attachment; filename="ensayia-prediccion-para-espana.pdf"'
    text = _text(response.data)
    for expected in [
        "ENSAYIA · INFORME DE SIMULACIÓN",
        "29/12/2026",
        "Predicción para España",
        "áéíóúñÁÉÍÓÚÑ ¿¡ «» — – …",
        "información importante",
        "Hallazgos",
        "Detalles",
        "Primera reacción",
        "Paso anidado",
        "«El público pide más información.»",
        "ensayia.com",
        "Página 1",
    ]:
        assert expected in text
    assert "**" not in text
    assert "###" not in text
    # El ID interno no debe aparecer en el PDF (cabecera incluida).
    assert REPORT_ID not in text
    assert "report_" not in text
    with pymupdf.open(stream=response.data, filetype="pdf") as doc:
        spans = [
            span
            for block in doc[0].get_text("dict")["blocks"]
            for line in block.get("lines", [])
            for span in line["spans"]
        ]
        assert any("información importante" in s["text"] and "Bold" in s["font"] for s in spans)


@pytest.mark.parametrize("query", ["", "?format=md"])
def test_download_report_markdown(client, query):
    response = client.get(f"/api/report/{REPORT_ID}/download{query}")
    assert response.status_code == 200
    assert response.data.decode("utf-8") == MARKDOWN
    assert response.headers["Content-Disposition"].startswith("attachment;")
    assert response.headers["Content-Disposition"] == 'attachment; filename="ensayia-prediccion-para-espana.md"'


def test_download_pdf_without_markdown_file(client):
    os.remove(ReportManager._get_report_markdown_path(REPORT_ID))
    response = client.get(f"/api/report/{REPORT_ID}/download?format=pdf")
    assert response.status_code == 200
    assert "Predicción para España" in _text(response.data)


@pytest.mark.parametrize("fmt", ["md", "pdf"])
def test_download_missing_report(client, fmt):
    response = client.get(f"/api/report/report_missing/download?format={fmt}")
    assert response.status_code == 404


def test_download_multipage_and_other_languages(client):
    report = ReportManager.get_report(REPORT_ID)
    report.markdown_content = (
        MARKDOWN * 8
        + "\n\n" + "https://example.com/" + "a" * 300
        + "\n\n> 中文报告\n\n| Grupo | Resultado |\n|---|---|\n| A | Positivo |\n"
    )
    ReportManager.save_report(report)
    response = client.get(f"/api/report/{REPORT_ID}/download?format=pdf")
    assert response.status_code == 200
    with pymupdf.open(stream=response.data, filetype="pdf") as doc:
        assert len(doc) > 1
        for page in doc:
            assert "ensayia.com" in page.get_text()
            for word in page.get_text("words"):
                assert word[0] >= 0 and word[2] <= page.rect.width
                assert word[1] >= 0 and word[3] <= page.rect.height
        assert "中文报告" in "".join(page.get_text() for page in doc)


@pytest.mark.parametrize("query,ext", [("?format=pdf", "pdf"), ("?format=md", "md"), ("", "md")])
@pytest.mark.parametrize("source", ["outline", "heading"])
def test_download_filename_uses_spanish_title(client, tmp_path, query, ext, source):
    report = ReportManager.get_report(REPORT_ID)
    title = "Predicción de futuro: ¿conviene lanzar el curso? Ñandú"
    if source == "outline":
        report.outline = ReportOutline(title=title, summary="", sections=[])
    else:
        report.outline = None
        report.markdown_content = f"Introducción\n\n## Sección\n\n# {title}\n\nContenido del informe.\n"
    ReportManager.save_report(report)

    response = client.get(f"/api/report/{REPORT_ID}/download{query}")
    assert response.status_code == 200
    expected = f"ensayia-prediccion-de-futuro-conviene-lanzar-el-curso-nandu.{ext}"
    assert response.headers["Content-Disposition"] == f'attachment; filename="{expected}"'
    assert REPORT_ID not in response.headers["Content-Disposition"]
    if ext == "pdf":
        assert response.data.startswith(b"%PDF-")


@pytest.mark.parametrize("query,ext,has_file", [
    ("?format=pdf", "pdf", True),
    ("?format=md", "md", True),
    ("", "md", True),
    ("?format=pdf", "pdf", False),
    ("?format=md", "md", False),
])
@pytest.mark.parametrize("title", [None, "", "   ", "¿? !!! 你好"])
def test_download_filename_falls_back_to_report_id(client, query, ext, has_file, title):
    report = ReportManager.get_report(REPORT_ID)
    report.outline = None if title is None else ReportOutline(title=title, summary="", sections=[])
    report.markdown_content = "Contenido sin título.\n\n## Sección secundaria\n"
    ReportManager.save_report(report)
    if not has_file:
        os.remove(ReportManager._get_report_markdown_path(REPORT_ID))

    response = client.get(f"/api/report/{REPORT_ID}/download{query}")
    assert response.status_code == 200
    assert response.headers["Content-Disposition"] == f'attachment; filename="ensayia-{REPORT_ID}.{ext}"'


@pytest.mark.parametrize("query,ext", [("?format=pdf", "pdf"), ("?format=md", "md")])
def test_download_empty_outline_uses_markdown_heading(client, query, ext):
    report = ReportManager.get_report(REPORT_ID)
    report.outline = ReportOutline(title="  ", summary="", sections=[])
    ReportManager.save_report(report)
    response = client.get(f"/api/report/{REPORT_ID}/download{query}")
    assert response.status_code == 200
    assert response.headers["Content-Disposition"] == f'attachment; filename="ensayia-prediccion-para-espana.{ext}"'


@pytest.mark.parametrize("ext", ["pdf", "md"])
def test_download_filename_truncates_at_word_boundary(ext):
    title = "Canal propio de desarrollo personal para adultos hispanohablantes que buscan mejorar sus hábitos"
    filename = build_report_download_filename(title, REPORT_ID, ext)
    slug = filename[len("ensayia-"):-len(f".{ext}")]
    assert filename == f"ensayia-{slug}.{ext}"
    assert 0 < len(slug) <= 60
    assert not slug.endswith("-")
    assert slug == "canal-propio-de-desarrollo-personal-para-adultos"
    assert build_report_download_filename("a" * 100, REPORT_ID, ext) == f"ensayia-{'a' * 60}.{ext}"
    assert build_report_download_filename('Prueba"\r\n../../archivo\\', REPORT_ID, ext) == f"ensayia-prueba-archivo.{ext}"
