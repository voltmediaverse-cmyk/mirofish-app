import csv
import json

from app.services.oasis_profile_generator import (
    AUDIENCE_ARCHETYPE_TYPE,
    OasisAgentProfile,
    OasisProfileGenerator,
    inject_audience_archetypes,
)
from app.services.simulation_config_generator import (
    AgentActivityConfig,
    SimulationConfigGenerator,
    SimulationParameters,
    TimeSimulationConfig,
)


def _profile(idx, name, persona="Una persona que participa."):
    return OasisAgentProfile(
        user_id=idx,
        user_name=f"user_{idx}",
        name=name,
        bio=f"Bio de {name}",
        persona=persona,
        source_entity_uuid=f"uuid-{idx}",
        source_entity_type="Person",
    )


def test_injects_four_audience_archetypes_in_spanish_by_default():
    base = [_profile(0, "Marcelo"), _profile(1, "Pilar"), None]
    result = inject_audience_archetypes(base)

    assert len(result) == 6
    assert [p.user_id for p in result] == list(range(6))
    assert [p.name for p in result[:2]] == ["Marcelo", "Pilar"]
    archetypes = [p for p in result if p.source_entity_type == AUDIENCE_ARCHETYPE_TYPE]
    assert [p.name for p in archetypes] == [
        "Cliente escéptico",
        "Comprador sensible al precio",
        "Usuario apurado en redes",
        "Comprador interesado pero exigente",
    ]
    assert len({p.user_name for p in result}) == len(result)
    for p in result:
        assert "[estilo-audiencia-real]" in p.persona
        assert "primera persona" in p.persona
    assert "no pagaría esto sin ver" in result[0].persona


def test_does_not_duplicate_existing_equivalent_archetypes():
    base = [
        _profile(0, "María", "Soy una clienta escéptica, siempre leo la letra chica."),
        _profile(1, "Jorge"),
    ]
    once = inject_audience_archetypes(base, "es")
    twice = inject_audience_archetypes(once, "es")

    names = [p.name for p in once]
    assert names.count("Cliente escéptico") == 0
    assert len(once) == 5
    assert [p.name for p in twice] == names
    assert [p.user_id for p in twice] == list(range(len(twice)))
    assert all(p.persona.count("[estilo-audiencia-real]") == 1 for p in twice)


def test_archetypes_follow_requested_language():
    en = inject_audience_archetypes([_profile(0, "Alex")], "en")
    assert "Skeptical customer" in [p.name for p in en]
    assert "first person" in en[0].persona
    zh = inject_audience_archetypes([_profile(0, "李雷")], "zh")
    assert "怀疑型客户" in [p.name for p in zh]


def test_saved_profile_files_keep_valid_ids(tmp_path):
    profiles = inject_audience_archetypes([_profile(0, "Marcelo"), _profile(1, "Pilar")], "es")
    gen = OasisProfileGenerator.__new__(OasisProfileGenerator)

    reddit_path = tmp_path / "reddit_profiles.json"
    gen.save_profiles(profiles, str(reddit_path), "reddit")
    reddit = json.loads(reddit_path.read_text(encoding="utf-8"))
    assert [p["user_id"] for p in reddit] == list(range(6))
    assert all(p["persona"] and p["username"] for p in reddit)

    twitter_path = tmp_path / "twitter_profiles.csv"
    gen.save_profiles(profiles, str(twitter_path), "twitter")
    with twitter_path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert [int(r["user_id"]) for r in rows] == list(range(6))
    assert "primera persona" in rows[-1]["user_char"]


def _params(n):
    return SimulationParameters(
        simulation_id="sim_x",
        project_id="p",
        graph_id="g",
        simulation_requirement="Compará A vs B",
        time_config=TimeSimulationConfig(agents_per_hour_min=1, agents_per_hour_max=2),
        agent_configs=[
            AgentActivityConfig(agent_id=i, entity_uuid=f"u{i}", entity_name=f"E{i}", entity_type="Person")
            for i in range(n)
        ],
    )


def test_config_aligns_agent_configs_with_injected_profiles(tmp_path, monkeypatch):
    from app.config import Config

    sim_dir = tmp_path / "sim_x"
    sim_dir.mkdir()
    profiles = inject_audience_archetypes([_profile(0, "Marcelo"), _profile(1, "Pilar")], "es")
    gen_profiles = OasisProfileGenerator.__new__(OasisProfileGenerator)
    gen_profiles.save_profiles(profiles, str(sim_dir / "reddit_profiles.json"), "reddit")
    monkeypatch.setattr(Config, "OASIS_SIMULATION_DATA_DIR", str(tmp_path))

    cfg = SimulationConfigGenerator.__new__(SimulationConfigGenerator)
    params = cfg.align_agent_configs_with_profiles(_params(2), "sim_x")

    assert [c.agent_id for c in params.agent_configs] == list(range(6))
    extras = params.agent_configs[2:]
    assert all(c.entity_type == AUDIENCE_ARCHETYPE_TYPE for c in extras)
    assert [c.entity_name for c in extras] == [p.name for p in profiles[2:]]
    assert extras[0].stance == "opposing"
    assert extras[3].stance == "supportive"
    assert params.agent_configs[0].entity_name == "E0"
    assert params.time_config.agents_per_hour_max <= len(params.agent_configs)
    assert params.time_config.agents_per_hour_min <= params.time_config.agents_per_hour_max
    assert params.time_config.agents_per_hour_max >= 4


def test_config_alignment_is_noop_without_saved_profiles(tmp_path, monkeypatch):
    from app.config import Config

    monkeypatch.setattr(Config, "OASIS_SIMULATION_DATA_DIR", str(tmp_path))
    cfg = SimulationConfigGenerator.__new__(SimulationConfigGenerator)
    params = cfg.align_agent_configs_with_profiles(_params(3), "missing")
    assert [c.agent_id for c in params.agent_configs] == [0, 1, 2]
