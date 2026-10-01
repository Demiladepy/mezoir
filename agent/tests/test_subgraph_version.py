"""
A subgraph that answers happily but indexes no votes.

0.0.2 carries the voteCasts entity, fed by the retired MockGauge, and no Voter data
source. Queries succeed and return nothing, which reads exactly like "nobody has
voted" -- which is what it looked like for a month while votes were on-chain.
"""

import pytest

from app.services import goldsky


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://api.goldsky.com/api/public/project_x/subgraphs/mezoir/0.0.2/gn", "0.0.2"),
        ("https://api.goldsky.com/api/public/project_x/subgraphs/mezoir/0.0.3/gn", "0.0.3"),
        ("https://api.goldsky.com/api/public/project_x/subgraphs/mezoir/1.2.10/gn", "1.2.10"),
    ],
)
def test_version_is_read_from_the_endpoint(monkeypatch, url, expected):
    monkeypatch.setattr(goldsky, "SUBGRAPH_URL", url)
    assert goldsky.configured_subgraph_version() == expected


def test_an_older_deployment_is_flagged(monkeypatch):
    monkeypatch.setattr(
        goldsky, "SUBGRAPH_URL", "https://x/subgraphs/mezoir/0.0.2/gn"
    )
    issue = goldsky.subgraph_version_issue()
    assert issue is not None
    assert "no Voter data source" in issue
    assert "0.0.3" in issue


def test_the_expected_version_is_not_flagged(monkeypatch):
    monkeypatch.setattr(
        goldsky, "SUBGRAPH_URL", "https://x/subgraphs/mezoir/0.0.3/gn"
    )
    assert goldsky.subgraph_version_issue() is None


def test_a_newer_version_is_not_flagged(monkeypatch):
    monkeypatch.setattr(
        goldsky, "SUBGRAPH_URL", "https://x/subgraphs/mezoir/0.1.0/gn"
    )
    assert goldsky.subgraph_version_issue() is None


def test_an_unparseable_url_does_not_raise_or_flag(monkeypatch):
    """Never block readiness on a URL shape we simply do not recognise."""
    monkeypatch.setattr(goldsky, "SUBGRAPH_URL", "https://example.test/graphql")
    assert goldsky.configured_subgraph_version() is None
    assert goldsky.subgraph_version_issue() is None


def test_unset_url_is_not_a_version_issue(monkeypatch):
    monkeypatch.setattr(goldsky, "SUBGRAPH_URL", "")
    assert goldsky.subgraph_version_issue() is None
