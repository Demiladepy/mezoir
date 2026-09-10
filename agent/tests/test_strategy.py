"""
Plan summarisation and the decision engine's option generation.

explain_plan previously read actions[0]["params"]["duration_days"] unconditionally,
which announced "lock your BTC" for a veMEZO lock and raised KeyError on any extend —
killing the SSE stream before its terminal `done` event.
"""

import pytest

from app.services.decision import _an_ordinal, _ordinal, generate_lock_options, pick_option
from app.services.intent import Intent
from app.services.strategy import explain_plan, select_actions_with_decisions

MEZO_HEAVY = Intent(raw="mezo please", profile="mezo_heavy", priority="voting_returns")

# Snapshot taken verbatim from a real run (stream_check.txt).
SNAPSHOT = {
    "block_number": 13274544,
    "block_timestamp": 1779730840,
    "operator_position_count": 7,
    "operator_total_locked_btc": 0.007,
    "operator_oldest_unlock_time": 1780531200,
    "operator_newest_unlock_time": 1781740800,
    "operator_newest_token_id": 1310,
    "mezo_position_count": 4,
    "mezo_total_locked": 0.004,
    "mezo_oldest_unlock_time": 1780531200,
    "mezo_newest_unlock_time": 1842220800,
    "mezo_newest_token_id": 798,
}


class TestExplainPlan:
    def test_mezo_lock_is_not_described_as_btc(self):
        actions = [{"type": "lock_mezo", "params": {"amount_mezo": 0.001, "duration_days": 730}}]
        text = explain_plan(actions, MEZO_HEAVY)
        assert "lock your MEZO for 730 days" in text
        assert "your BTC" not in text

    def test_btc_lock_is_described_as_btc(self):
        actions = [{"type": "lock_btc", "params": {"amount_btc": 0.001, "duration_days": 7}}]
        assert "lock your BTC for 7 days" in explain_plan(actions, MEZO_HEAVY)

    @pytest.mark.parametrize(
        "atype,expected",
        [("extend_unlock", "veBTC position #1310"), ("extend_unlock_mezo", "veMEZO position #798")],
    )
    def test_extend_actions_do_not_raise(self, atype, expected):
        """These carry no duration_days; the old code raised KeyError here."""
        token = 1310 if atype == "extend_unlock" else 798
        actions = [{"type": atype, "params": {"token_id": token, "new_unlock_time": 1}}]
        assert expected in explain_plan(actions, MEZO_HEAVY)

    def test_empty_plan_is_described_not_crashed(self):
        assert "no position change" in explain_plan([], MEZO_HEAVY)

    def test_plan_with_only_delegation_has_no_primary_action(self):
        actions = [{"type": "set_allowed_manager", "params": {"manager_address": "0x0"}}]
        assert "no position change" in explain_plan(actions, MEZO_HEAVY)

    def test_gauge_vote_is_mentioned_when_present(self):
        actions = [
            {"type": "lock_mezo", "params": {"amount_mezo": 0.001, "duration_days": 730}},
            {"type": "vote_gauge", "params": {"token_id": "__POST_LOCK_MEZO__", "weight": 1}},
        ]
        assert "gauge vote" in explain_plan(actions, MEZO_HEAVY)

    def test_no_gauge_vote_claim_when_none_planned(self):
        actions = [{"type": "lock_mezo", "params": {"amount_mezo": 0.001, "duration_days": 730}}]
        assert "gauge vote" not in explain_plan(actions, MEZO_HEAVY)


class TestOrdinals:
    @pytest.mark.parametrize(
        "n,expected",
        [(1, "1st"), (2, "2nd"), (3, "3rd"), (4, "4th"), (8, "8th"),
         (11, "11th"), (12, "12th"), (13, "13th"), (21, "21st"), (22, "22nd"),
         (101, "101st"), (111, "111th")],
    )
    def test_ordinal_suffixes(self, n, expected):
        assert _ordinal(n) == expected

    @pytest.mark.parametrize(
        "n,expected",
        [(5, "a 5th"), (8, "an 8th"), (11, "an 11th"), (18, "an 18th"), (21, "a 21st")],
    )
    def test_article_agreement(self, n, expected):
        assert _an_ordinal(n) == expected


class TestOptionGeneration:
    def _options(self, **kwargs):
        params = dict(
            intent_dict={"profile": "mezo_heavy", "priority": "voting_returns"},
            btc_amount=0.001,
            mezo_amount=0.001,
            chain_snapshot=SNAPSHOT,
            btc_days=7,
            mezo_days=730,
        )
        params.update(kwargs)
        return generate_lock_options(**params)

    def test_scores_carry_no_float_artifacts(self):
        """0.5499999999999999 was reaching the SSE payload."""
        for opt in self._options():
            assert opt["score"] == round(opt["score"], 4)

    def test_extend_options_are_offered_when_supported(self):
        ids = {o["id"] for o in self._options(can_extend_btc=True, can_extend_mezo=True)}
        assert "extend_btc_pos_1310" in ids
        assert "extend_mezo_pos_798" in ids

    def test_extend_options_suppressed_when_abi_lacks_the_function(self):
        """The agent must not announce a decision it will silently substitute."""
        ids = {o["id"] for o in self._options(can_extend_btc=False, can_extend_mezo=False)}
        assert not any(i.startswith("extend_") for i in ids)
        assert ids == {"lock_new_btc", "lock_new_mezo"}

    def test_profile_bonus_favours_the_matching_asset(self):
        opts = self._options(can_extend_btc=False, can_extend_mezo=False)
        by_id = {o["id"]: o["score"] for o in opts}
        assert by_id["lock_new_mezo"] > by_id["lock_new_btc"]

    def test_btc_heavy_profile_favours_btc(self):
        opts = self._options(
            intent_dict={"profile": "btc_heavy", "priority": "yield"},
            can_extend_btc=False,
            can_extend_mezo=False,
        )
        by_id = {o["id"]: o["score"] for o in opts}
        assert by_id["lock_new_btc"] > by_id["lock_new_mezo"]

    def test_pick_option_is_deterministic_under_ties(self):
        opts = self._options()
        assert pick_option(opts)["id"] == pick_option(list(reversed(opts)))["id"]

    def test_every_option_carries_an_executable_action(self):
        for opt in self._options():
            assert opt["action"]["type"] in {
                "lock_btc", "lock_mezo", "extend_unlock", "extend_unlock_mezo"
            }
            assert opt["action"]["params"]


class TestMezoAmount:
    def test_caller_amount_reaches_the_lock_action(self, monkeypatch):
        monkeypatch.setattr(
            "app.services.strategy.vebtc.supports_extend", lambda: False
        )
        monkeypatch.setattr(
            "app.services.strategy.vemezo.supports_extend_mezo", lambda: False
        )
        pack = select_actions_with_decisions(
            MEZO_HEAVY, 0.002, SNAPSHOT, amount_mezo=0.05
        )
        locks = [a for a in pack["actions"] if a["type"] == "lock_mezo"]
        assert locks
        assert locks[0]["params"]["amount_mezo"] == 0.05
