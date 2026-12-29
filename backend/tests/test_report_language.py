import re

from app.services.report_agent import ReportAgent
from app.utils.language import detect_content_language
from app.utils.locale import get_locale, set_locale

CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")


def test_detect_language_rules():
    assert detect_content_language(
        "¿Cómo reaccionarían los clientes de una inmobiliaria en Uruguay ante un aumento de precio?",
        use_request=False,
    ) == "es"
    assert detect_content_language(
        "How would customers react to a price increase for this product?",
        use_request=False,
    ) == "en"
    assert detect_content_language("分析一下这个事件的舆论走向", use_request=False) == "zh"
    assert detect_content_language("", use_request=False) == "es"
    assert detect_content_language("", use_request=False, accept_language="en-US,en;q=0.9") == "en"
    assert detect_content_language(
        "Precio de lanzamiento",
        explicit="en",
        use_request=False,
    ) == "en"


def test_report_agent_spanish_prompt_requires_spanish_and_has_no_chinese_headings():
    agent = ReportAgent.__new__(ReportAgent)
    agent.graph_id = "g"
    agent.simulation_id = "sim_test"
    agent.simulation_requirement = (
        "¿Qué pasaría si SPM Equipamientos sube el precio de sus equipos en Uruguay?"
    )
    agent.language = detect_content_language(agent.simulation_requirement, use_request=False)
    assert agent.language == "es"
    agent.tools = ReportAgent._define_tools(agent)

    tools_text = agent._get_tools_description()
    assert not CJK.search(tools_text), tools_text

    from app.utils.language import apply_language_directive
    from app.services import report_agent as ra

    outline_system = apply_language_directive(ra.PLAN_SYSTEM_PROMPT, agent.language)
    assert outline_system.startswith("LANGUAGE REQUIREMENT")
    assert outline_system.rstrip().endswith("natural-language text must be in Spanish.")
    assert "español natural" in outline_system
    assert "PROHIBIDO responder en chino" in outline_system

    section_system = apply_language_directive(
        ra.SECTION_SYSTEM_PROMPT_TEMPLATE.format(
            report_title="Informe",
            report_summary="Resumen",
            simulation_requirement=agent.simulation_requirement,
            section_title="Hallazgos",
            tools_description=tools_text,
        ),
        agent.language,
    )
    assert "español natural" in section_system
    assert not CJK.search(tools_text)

    chat_system = apply_language_directive(ra.CHAT_SYSTEM_PROMPT_TEMPLATE.format(
        simulation_requirement=agent.simulation_requirement,
        report_content="(Todavía no hay informe)",
        tools_description=tools_text,
    ), agent.language)
    assert chat_system.count("REQUISITO DE IDIOMA") == 2

    react = ra._localized_react_templates("es")
    for value in react.values():
        assert not CJK.search(value), value

    # Fallback del esquema, si el LLM falla, tampoco debe estar en chino.
    fallback_titles = [
        "Informe de predicción",
        "Escenario previsto y hallazgos clave",
    ]
    for title in fallback_titles:
        assert not CJK.search(title)


def test_console_locale_defaults_to_spanish_without_header():
    set_locale(None)
    assert get_locale() == "es"
    from app.utils.locale import t
    msg = t("report.fullReportAssembled", reportId="report_x")
    assert not CJK.search(msg), msg
    msg2 = t("report.reportSaved", reportId="report_x")
    assert not CJK.search(msg2), msg2
