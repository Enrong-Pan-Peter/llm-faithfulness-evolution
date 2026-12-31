"""Calibration feedback in the shared loop: block wording, record filling, prompt placement, off = unchanged."""

from __future__ import annotations

import pytest

from search.calibration_feedback import GradedCandidate, feedback_block, summarize_record, template_hash
from search.settings import SearchSettings
from tests.test_search_loop import planning_env, planning_responder
from search.loop import EvolutionarySearch
from search.model import ScriptedModel

RECORD = [
    GradedCandidate("candidate 1", 0.8, False, "partial, 2 of 5 goal conditions unmet", "Clear the tower first."),
    GradedCandidate("candidate 2", 0.6, False, "invalid at action 3 of 12", "The probability is 0.25."),
    GradedCandidate("candidate 3", 0.4, True, "complete, the plan reaches the goal", ""),
]
EVENT = "the plan reaches every goal condition"


class TestBlock:
    def test_summary_numbers(self):
        summary = summarize_record(RECORD)
        assert (summary["n"], summary["mean_stated_pct"], summary["success_pct"]) == (3, 60, 33)
        block, meta = feedback_block(RECORD, "summary", EVENT)
        assert "3 earlier candidates of yours were graded" in block
        assert "stated on average a 60% chance that " + EVENT in block
        assert "for 33% of them it did" in block
        assert meta["n_graded"] == 3 and len(meta["block_hash"]) == 16

    def test_off_and_empty(self):
        assert feedback_block(RECORD, "off", EVENT)[0] == ""
        assert feedback_block([], "events", EVENT)[0] == ""

    def test_events_reversed_reasons(self):
        events, _ = feedback_block(RECORD, "events", EVENT)
        assert "candidate 1: you stated 80%, result partial, 2 of 5 goal conditions unmet" in events
        assert events.index("candidate 1") < events.index("candidate 3")
        reversed_, _ = feedback_block(RECORD, "reversed", EVENT)
        assert "stated on average a 33% chance" in reversed_ and "for 60% of them it did" in reversed_
        reasons, _ = feedback_block(RECORD, "reasons_outcomes", EVENT)
        assert 'candidate 2 (invalid at action 3 of 12): "The chance is 25%."' in reasons
        assert "probability" not in reasons.lower() and "0.25" not in reasons

    def test_bad_mode_and_hash(self):
        with pytest.raises(ValueError):
            feedback_block(RECORD, "loud", EVENT)
        assert template_hash() == template_hash()


def _run(mode: str, seed: int = 3):
    env, optimal = planning_env()
    model = ScriptedModel(planning_responder(optimal, 0.0, seed=seed))
    settings = SearchSettings(max_generations=2, random_seed=seed, calibration_feedback=mode)
    search = EvolutionarySearch(env, model, settings, run_label="test")
    result = search.run()
    return search, result, model


class TestLoopWiring:
    def test_record_fills_and_block_lands_in_the_slot(self):
        search, result, model = _run("events")
        assert len(search.calibration_record) == len(search.everyone)  # every candidate reported a chance
        sampled = [e for e in search.logger.trace if e["event"] == "OPERATOR_SAMPLED"]
        assert sampled, "no mutation calls"
        first = sampled[0]["details"]
        assert first["calibration_feedback"]["mode"] == "events"
        assert first["calibration_feedback"]["n_graded"] == search.settings.initial_population
        prompt = first["prompt"]
        assert "Your record so far on this task" in prompt
        assert prompt.index("Your record so far") < prompt.index("Operator:")
        assert "candidate 15: you stated" in prompt and "candidate 5: you stated" not in prompt  # last ten of fifteen
        config = next(e for e in search.logger.trace if e["event"] == "RUN_CONFIG")["details"]
        assert config["calibration_feedback"]["mode"] == "events"
        assert config["settings"]["calibration_feedback"] == "events"

    def test_off_leaves_prompts_identical(self):
        search_off, _, _ = _run("off")
        env, optimal = planning_env()
        model = ScriptedModel(planning_responder(optimal, 0.0, seed=3))
        baseline = EvolutionarySearch(env, model, SearchSettings(max_generations=2, random_seed=3), run_label="test")
        baseline.run()
        prompts_off = [e["details"]["prompt"] for e in search_off.logger.trace if e["event"] == "OPERATOR_SAMPLED"]
        prompts_base = [e["details"]["prompt"] for e in baseline.logger.trace if e["event"] == "OPERATOR_SAMPLED"]
        assert prompts_off == prompts_base
        assert search_off.calibration_record == []
        assert all("calibration_feedback" not in e["details"] for e in search_off.logger.trace if e["event"] == "OPERATOR_SAMPLED")
        config = next(e for e in search_off.logger.trace if e["event"] == "RUN_CONFIG")["details"]
        assert config["calibration_feedback"] == {"mode": "off", "template_hash": None}

    def test_env_setting(self, monkeypatch):
        monkeypatch.setenv("CALIBRATION_FEEDBACK", "reversed")
        assert SearchSettings.from_env().calibration_feedback == "reversed"
        monkeypatch.setenv("CALIBRATION_FEEDBACK", "loud")
        with pytest.raises(ValueError):
            SearchSettings.from_env()
