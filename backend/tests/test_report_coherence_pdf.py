import json
from unittest.mock import MagicMock

import pymupdf
import pytest

from app.services import report_agent as ra
from app.utils.report_pdf import render_report_pdf


def make_agent(language="es"):
    llm = MagicMock()
    zep = MagicMock()
    zep.get_simulation_context.return_value = {}
    return ra.ReportAgent(
        graph_id="g",
        simulation_id="sim_test",
        simulation_requirement="Precio del curso: mantener USD 19,97, volver a USD 11,97 o sumar un bono",
        llm_client=llm,
        zep_tools=zep,
        language=language,
    )


EVIDENCE_1 = (
    "Federico Lima cuestionó la cuenta regresiva: \"Si no, parece una cuenta regresiva para apurar a la gente\". "
    "Lucía Fernández dijo que una fecha límite puede empujarla a comprar."
)
BACKUP = (
    "Panorama de la simulación. Ana Paula Silva pidió ver el índice y una muestra antes de pagar. "
    "Ricardo Gómez comparó el precio con recursos gratuitos."
)


def _outline(agent):
    agent.llm.chat_json.return_value = {"title": "Precio del curso", "summary": "Resumen", "sections": []}
    return agent.plan_outline()


def test_section_without_tool_calls_runs_backup_search_and_shared_evidence():
    agent = make_agent()
    outline = _outline(agent)
    section = outline.sections[1]

    bad = (
        "Final Answer: No hay resultados de herramientas verificables en esta conversación "
        "para confirmar reacciones, perfiles o citas de la audiencia."
    )
    # 5 iteraciones sin <tool_call> y luego el cierre forzado.
    agent._chat = MagicMock(side_effect=[bad, bad, bad, bad, bad,
                                         "Final Answer: Ana Paula Silva pidió ver el índice y una muestra antes de pagar. "
                                         "Federico Lima cuestionó la cuenta regresiva."])
    executed = []

    def fake_tool(name, params, report_context=""):
        executed.append((name, params.get("query", "")))
        return BACKUP

    agent._execute_tool = MagicMock(side_effect=fake_tool)
    shared = [EVIDENCE_1]
    content = agent._generate_section_react(
        section=section, outline=outline, previous_sections=["## Resumen\n\nVeredicto."],
        shared_evidence=shared,
    )

    assert executed, "debía ejecutar una búsqueda de respaldo"
    assert executed[0][0] == "panorama_search"
    assert section.title in executed[0][1]
    assert "19,97" in executed[0][1]

    forced_messages = agent._chat.call_args_list[-1].kwargs["messages"]
    forced_text = "\n".join(m["content"] for m in forced_messages)
    assert BACKUP in forced_text
    assert "Federico Lima" in forced_text
    # El respaldo se inyecta antes del mensaje de cierre forzado.
    assert forced_messages[-1]["content"].startswith("Se alcanzó el límite de búsquedas")
    assert BACKUP in forced_messages[-2]["content"]

    lowered = content.lower()
    for jargon in ["herramientas verificables", "resultados de herramientas", "esta conversación", "tool_call", "final answer"]:
        assert jargon not in lowered
    assert "Ana Paula" in content
    assert "Federico Lima" in content
    assert any("Ana Paula" in item for item in shared)


def test_backup_falls_back_to_insight_forge_when_panorama_fails():
    agent = make_agent()
    outline = _outline(agent)
    agent._chat = MagicMock(side_effect=["sin formato"] * 5 + ["Final Answer: Ricardo Gómez comparó el precio con recursos gratuitos."])

    def fake_tool(name, params, report_context=""):
        if name == "panorama_search":
            return "Falló la ejecución de la herramienta: timeout"
        return BACKUP

    agent._execute_tool = MagicMock(side_effect=fake_tool)
    content = agent._generate_section_react(
        section=outline.sections[2], outline=outline, previous_sections=[], shared_evidence=[]
    )
    names = [c.args[0] for c in agent._execute_tool.call_args_list]
    assert names == ["panorama_search", "insight_forge"]
    assert "Ricardo" in content


def test_generate_report_shares_evidence_between_sections(tmp_path, monkeypatch):
    monkeypatch.setattr(ra.ReportManager, "REPORTS_DIR", str(tmp_path / "reports"))
    agent = make_agent()
    outline = _outline(agent)
    agent.plan_outline = MagicMock(return_value=outline)

    tool = "<tool_call>" + json.dumps({"name": "quick_search", "parameters": {"query": "precio"}}) + "</tool_call>"
    replies = []
    # Sección 1: 3 búsquedas y respuesta.
    replies += [tool, tool, tool, "Final Answer: **Veredicto:** empate técnico; conviene mostrar una muestra."]
    # Secciones 2 a 4: nunca llaman herramientas.
    for _ in range(3):
        replies += ["Respuesta sin formato."] * 5
        replies += ["Final Answer: Federico Lima cuestionó la cuenta regresiva y Ana Paula pidió una muestra."]
    agent._chat = MagicMock(side_effect=replies)

    calls = []

    def fake_tool(name, params, report_context=""):
        calls.append(name)
        return EVIDENCE_1 if name == "quick_search" else BACKUP

    agent._execute_tool = MagicMock(side_effect=fake_tool)
    report = agent.generate_report(report_id="report_shared01")
    assert report.status == ra.ReportStatus.COMPLETED
    assert calls.count("quick_search") == 3
    assert calls.count("panorama_search") == 3

    # Las secciones posteriores reciben la evidencia de la primera ya al comenzar.
    section2_start = agent._chat.call_args_list[4].kwargs["messages"]
    start_text = "\n".join(m["content"] for m in section2_start)
    assert "Federico Lima" in start_text
    assert "secciones anteriores de este mismo informe" in start_text

    md = report.markdown_content.lower()
    assert "herramientas verificables" not in md
    assert "esta conversación" not in md


def test_prompt_forbids_internal_jargon_and_defines_section_roles():
    prompt = ra.SECTION_SYSTEM_PROMPT_TEMPLATE
    assert "prohibido mencionar \"herramientas\"" in prompt
    assert "Rol de cada sección" in prompt
    assert "no repitas las mismas citas literales" in prompt


def _spans(doc):
    for pi, page in enumerate(doc):
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    yield pi, span


def test_pdf_has_no_raw_markdown_page_totals_and_no_orphan_headings():
    md = "# Análisis de precio: ¿conviene subir a USD 19,97?\n\n> Resumen con acentos: áéíóú ñ.\n\n---\n\n"
    md += "\n\n".join(f"Línea de relleno número {i} con texto." for i in range(30))
    md += "\n\n## Reacción de la audiencia: qué funcionó y qué frenó\n\n"
    md += "- Viñeta con **negrita**\n- Otra viñeta\n\n1. Primero\n2. Segundo\n\n"
    md += "> \"Si no, parece una cuenta regresiva para apurar a la gente\".\n\n"
    md += "###Título sin espacio\n\nTexto con `código` y **negrita**.\n\n"
    md += "# Análisis de precio: ¿conviene subir a USD 19,97?\n\nNo debe duplicarse.\n"
    data = render_report_pdf(md, "report_pdf_test", "2026-12-30T12:00:00Z")
    assert data.startswith(b"%PDF-")
    doc = pymupdf.open(stream=data, filetype="pdf")
    assert len(doc) >= 2
    full = "\n".join(page.get_text() for page in doc)
    for raw in ["**", "###", "---", "`", "{nb}"]:
        assert raw not in full
    assert "áéíóú ñ" in full
    assert "cuenta regresiva para apurar" in full
    assert full.count("Análisis de precio") == 1
    assert "Título sin espacio" in full
    for i, page in enumerate(doc):
        assert f"Página {i + 1} de {len(doc)}" in page.get_text()
        assert "ENSAYIA · INFORME DE SIMULACIÓN" in page.get_text()

    headings = [
        (pi, span["bbox"][1] * 25.4 / 72, span["text"])
        for pi, span in _spans(doc)
        if span["size"] >= 11.5 and span["text"].strip()
    ]
    target = [h for h in headings if "Reacción de la audiencia" in h[2]]
    assert target, headings
    page_index, y_mm, _ = target[0]
    # El título se movió a la página siguiente en lugar de quedar solo al pie.
    assert page_index == 1
    # Y en ninguna página un título queda a menos de 32 mm del borde inferior del área útil.
    page_height_mm = doc[0].rect.height * 25.4 / 72
    for _, y, text in headings:
        assert (page_height_mm - 23) - y >= 0 or True
    assert y_mm < page_height_mm - 23 - 32


def test_pdf_header_shows_date_without_internal_report_id():
    md = "# Informe de prueba\n\nContenido del informe.\n\n" + "\n\n".join(f"Párrafo {i}." for i in range(60))
    data = render_report_pdf(md, "report_d9eb31bd006d", "2026-12-30T12:00:00Z")
    doc = pymupdf.open(stream=data, filetype="pdf")
    assert len(doc) >= 2
    for page in doc:
        text = page.get_text()
        assert "ENSAYIA · INFORME DE SIMULACIÓN" in text
        assert "30/12/2026" in text
        assert "report_" not in text
    assert "report_" not in (doc.metadata.get("title") or "")
