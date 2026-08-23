"""
Keyword intent parsing — the deterministic fallback used whenever ANTHROPIC_API_KEY is
unset or the LLM call fails. Every preset in the UI must land on its intended profile
without an API key, or the demo degrades silently.
"""

import pytest

from app.services.intent import _VALID_PRIORITIES, _VALID_PROFILES, parse_intent

# The exact strings web/src/components/intent-picker.tsx sends.
PRESETS = [
    ("Maximize my BTC yield", "btc_heavy"),
    ("I'm MEZO-heavy, optimize voting returns", "mezo_heavy"),
    ("Balanced: optimize across both", "balanced"),
    ("Park me defensively", "defensive"),
    ("defensive lock, minimize risk, keep flexibility", "defensive_lock"),
    ("yield farmer, max lock, maximum boost", "yield_farmer"),
    ("just diversify, spread evenly, moderate exposure", "just_diversify"),
]


@pytest.mark.parametrize("raw,expected", PRESETS)
def test_every_ui_preset_maps_to_its_profile(raw, expected):
    assert parse_intent(raw).profile == expected


@pytest.mark.parametrize("raw,_expected", PRESETS)
def test_output_is_always_within_the_valid_vocabulary(raw, _expected):
    intent = parse_intent(raw)
    assert intent.profile in _VALID_PROFILES
    assert intent.priority in _VALID_PRIORITIES


def test_raw_text_is_preserved_for_the_audit_trail():
    raw = "I'm MEZO-heavy, optimize voting returns"
    assert parse_intent(raw).raw == raw


def test_unrecognised_text_falls_back_to_balanced():
    intent = parse_intent("something entirely unrelated")
    assert intent.profile == "balanced"
    assert intent.priority == "yield"


def test_parsing_is_case_insensitive():
    assert parse_intent("MAXIMIZE MY BTC YIELD").profile == "btc_heavy"


def test_defensive_lock_wins_over_bare_defensive():
    """Order matters in the keyword ladder — the more specific profile must win."""
    assert parse_intent("conservative defensive lock").profile == "defensive_lock"


def test_empty_string_still_returns_a_valid_intent():
    intent = parse_intent("")
    assert intent.profile in _VALID_PROFILES
