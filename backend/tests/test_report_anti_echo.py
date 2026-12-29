from app.services import report_agent as ra


def test_anti_echo_and_clear_winner_rules_in_report_prompts():
    for prompt in (ra.PLAN_SYSTEM_PROMPT, ra.PLAN_USER_PROMPT_TEMPLATE, ra.SECTION_SYSTEM_PROMPT_TEMPLATE):
        assert "Regla anti-eco" in prompt
        assert "parafrasear extensamente el documento base" in prompt
        assert "objeciones literales y concretas" in prompt
        assert "Regla de ganador claro en comparaciones A vs. B" in prompt
        assert "qué opción ganó" in prompt
        assert "empate técnico" in prompt
        assert "por qué perdió la otra" in prompt
        assert "qué ajuste concreto haría aún más fuerte a la ganadora" in prompt


def test_report_keeps_four_decision_sections():
    assert len(ra.DECISION_REPORT_SECTIONS) == 4
    assert ra.DECISION_REPORT_SECTIONS[0][0] == "Resumen ejecutivo y veredicto"
