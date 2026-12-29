import json
import re
from unittest.mock import MagicMock

import pytest

from app.services import report_agent as ra
from app.utils.language import language_directive

CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")

TITLES = {
    "es": [
        "Resumen ejecutivo y veredicto",
        "Reacción de la audiencia: qué funcionó y qué frenó",
        "Riesgos, puntos ciegos e indicaciones de mejora",
        "Alternativas y próximo paso sugerido",
    ],
    "en": [
        "Executive summary and verdict",
        "Audience reaction: what worked and what held it back",
        "Risks, blind spots, and recommended improvements",
        "Alternatives and suggested next step",
    ],
}


def make_agent(language=None):
    llm = MagicMock()
    zep = MagicMock()
    zep.get_simulation_context.return_value = {}
    agent = ra.ReportAgent(
        graph_id="g",
        simulation_id="sim_test",
        simulation_requirement="¿Cómo recibiría la audiencia este nuevo servicio?",
        llm_client=llm,
        zep_tools=zep,
        language=language,
    )
    return agent


def tool(name):
    return "<tool_call>" + json.dumps({"name": name, "parameters": {"query": "audiencia"}}) + "</tool_call>"


def run_generation(agent):
    llm = agent.llm
    llm.chat_json.return_value = {
        "title": "Informe de prueba",
        "summary": "Conclusión de prueba",
        "sections": [{"title": "Descripción del escenario", "description": "Relato"}],
    }
    outline = agent.plan_outline()

    calls = {"n": 0}

    def reply(messages, **kwargs):
        calls["n"] += 1
        if calls["n"] <= 3:
            return tool("quick_search")
        return "Final Answer: **Veredicto:** conviene ajustar antes de lanzar."

    agent._chat = MagicMock(side_effect=reply)
    agent._execute_tool = MagicMock(return_value="Sin interacciones registradas.")
    content = agent._generate_section_react(
        section=outline.sections[0], outline=outline, previous_sections=[]
    )
    return outline, content


def test_report_prompts_require_actionable_decision_report():
    for prompt in (ra.PLAN_SYSTEM_PROMPT, ra.SECTION_SYSTEM_PROMPT_TEMPLATE):
        for text in TITLES["es"]:
            assert text in prompt
        positions = [prompt.index(text) for text in TITLES["es"]]
        assert positions == sorted(positions)
        assert "conclusión directa" in prompt
        assert "nivel de señal" in prompt
        assert "documento base" in prompt
        assert "2 o 3 caminos alternativos" in prompt
        assert "próximo paso sugerido" in prompt.lower()
        assert "Está prohibido inventar datos, usuarios, citas" in prompt
        assert "criterio práctico" in prompt
        assert "pocas interacciones o no hubo entrevistas" in prompt

    assert "exactamente las 4 secciones" in ra.PLAN_USER_PROMPT_TEMPLATE
    for text in TITLES["es"]:
        assert text.lower() in ra.PLAN_USER_PROMPT_TEMPLATE.lower()
    assert "recomendaciones accionables" in ra.SECTION_USER_PROMPT_TEMPLATE

    all_prompts = "\n".join([
        ra.PLAN_SYSTEM_PROMPT,
        ra.PLAN_USER_PROMPT_TEMPLATE,
        ra.SECTION_SYSTEM_PROMPT_TEMPLATE,
        ra.SECTION_USER_PROMPT_TEMPLATE,
    ])
    assert "禁止使用你自己的知识" not in all_prompts
    assert "不要使用自己的知识" not in all_prompts
    assert not CJK.search(all_prompts)

    for key in ('"title"', '"summary"', '"sections"', '"description"'):
        assert key in ra.PLAN_SYSTEM_PROMPT
    formatted = ra.SECTION_SYSTEM_PROMPT_TEMPLATE.format(
        report_title="Informe",
        report_summary="Resumen",
        simulation_requirement="Escenario",
        section_title=TITLES["es"][0],
        tools_description="herramientas",
    )
    assert '<tool_call>\n{"name": "nombre_de_la_herramienta"' in formatted
    assert "Final Answer:" in formatted


@pytest.mark.parametrize("requested,expected", [(None, "es"), ("es", "es"), ("en", "en"), ("zh", "zh")])
def test_generation_keeps_language_directive_and_four_sections(requested, expected):
    agent = make_agent(requested)
    outline, content = run_generation(agent)

    assert agent.language == expected
    assert outline.title == "Informe de prueba"
    assert outline.summary == "Conclusión de prueba"
    assert 2 <= len(outline.sections) <= 5
    assert [s.title for s in outline.sections] == [
        titles[{"es": 0, "en": 1, "zh": 2}[expected]] for titles in ra.DECISION_REPORT_SECTIONS
    ]
    if expected in TITLES:
        assert [s.title for s in outline.sections] == TITLES[expected]
        assert not any(CJK.search(s.title) for s in outline.sections)

    directive = language_directive(expected)
    plan_messages = agent.llm.chat_json.call_args.kwargs["messages"]
    section_messages = agent._chat.call_args_list[0].kwargs["messages"]
    for message in [*plan_messages, *section_messages[:2]]:
        assert message["content"].startswith(directive)
        assert message["content"].endswith(directive)
    assert content.startswith("**Veredicto:**")


def test_fallback_outline_is_also_actionable():
    agent = make_agent()
    agent.llm.chat_json.side_effect = RuntimeError("fallo simulado")
    outline = agent.plan_outline()
    assert [s.title for s in outline.sections] == TITLES["es"]
    assert not CJK.search(outline.title + outline.summary)


@pytest.mark.parametrize("index", range(4))
def test_each_section_prompt_is_limited_to_its_own_content(index):
    agent = make_agent("es")
    agent.llm.chat_json.return_value = {"title": "Informe", "summary": "Resumen", "sections": []}
    outline = agent.plan_outline()
    agent._chat = MagicMock(side_effect=[
        tool("quick_search"), tool("quick_search"), tool("quick_search"),
        "Final Answer: Contenido de prueba.",
    ])
    agent._execute_tool = MagicMock(return_value="Sin interacciones registradas.")
    agent._generate_section_react(section=outline.sections[index], outline=outline, previous_sections=[])
    system, user = agent._chat.call_args_list[0].kwargs["messages"][:2]
    lines = ra.REPORT_STRUCTURE_INSTRUCTIONS.splitlines()
    for other, line in enumerate(lines):
        instruction = line.split(":** ", 1)[1]
        assert (instruction in system["content"]) == (other == index)
    assert f"escribí solamente la sección «{TITLES['es'][index]}»" in user["content"]
    assert user["content"].endswith(language_directive("es"))
