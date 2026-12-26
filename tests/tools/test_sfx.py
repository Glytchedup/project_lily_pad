"""The sound-effect taker against the real spend ledger, with the network faked."""

import json
import urllib.error
from io import BytesIO

import pytest

from tools.art import orc, sfx

TAKE = b"ID3 a moo"


class Provider:
    """``urlopen`` for the key's usage and the speech endpoint."""

    def __init__(self):
        self.usage, self.cost, self.data, self.error, self.asked = 1.0, 0.02, TAKE, None, []

    def __call__(self, request, timeout=None):
        if request.full_url.endswith("/key"):
            return BytesIO(json.dumps({"data": {"usage": self.usage, "limit": None}}).encode())
        assert request.full_url.endswith("/audio/speech")
        self.asked.append(json.loads(request.data))
        if isinstance(self.error, int):
            raise urllib.error.HTTPError(request.full_url, self.error, "no", {}, BytesIO(b""))
        if self.error:
            raise self.error
        self.usage += self.cost
        return BytesIO(self.data)


@pytest.fixture
def provider(tmp_path, monkeypatch):
    own = Provider()
    monkeypatch.setattr(orc.urllib.request, "urlopen", own)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("COLLAGE_SPEND_CAP", "1")
    monkeypatch.setenv("LILYPAD_ART_SPEND", str(tmp_path / "spend.json"))
    return own


def ledger(tmp_path):
    return json.loads((tmp_path / "spend.json").read_text(encoding="utf-8"))


def test_a_take_is_saved_with_its_receipt_and_settled_at_the_cost_seen(tmp_path, provider):
    out = tmp_path / "takes" / "cow.mp3"
    sfx.main([str(out), "test/model", "one moo"])
    assert out.read_bytes() == TAKE
    assert provider.asked == [{"model": "test/model", "input": "one moo", "response_format": "mp3"}]
    receipt = json.loads((out.parent / "cow.mp3.json").read_text(encoding="utf-8"))
    assert receipt["prompt"] == "one moo" and receipt["cost_seen"] == pytest.approx(0.02)
    state = ledger(tmp_path)
    assert state["pending"] == {}
    (row,) = state["log"]
    assert (row["kind"], row["est"]) == ("sfx", 0.05) and row["cost"] == pytest.approx(0.02)


def test_a_total_that_has_not_moved_leaves_the_estimate_counted(tmp_path, provider):
    provider.cost = 0.0
    sfx.main([str(tmp_path / "cow.mp3"), "m", "moo", "--est", "0.07"])
    (row,) = ledger(tmp_path)["log"]
    assert "cost" not in row and row["est"] == 0.07


@pytest.mark.parametrize("there", ["cow.mp3", "cow.mp3.json"])
def test_nothing_is_written_over_or_paid_for(tmp_path, provider, there):
    (tmp_path / there).write_bytes(b"kept")
    with pytest.raises(ValueError, match="Already there"):
        sfx.main([str(tmp_path / "cow.mp3"), "m", "moo"])
    assert provider.asked == [] and not (tmp_path / "spend.json").exists()
    assert (tmp_path / there).read_bytes() == b"kept"


def test_a_refused_request_costs_nothing(tmp_path, provider):
    provider.error = 400
    with pytest.raises(RuntimeError, match="HTTP 400"):
        sfx.main([str(tmp_path / "cow.mp3"), "m", "moo"])
    state = ledger(tmp_path)
    assert state["pending"] == {} and [row["cost"] for row in state["log"]] == [0.0]
    assert not (tmp_path / "cow.mp3").exists()


@pytest.mark.parametrize("error", [500, 408, TimeoutError("lost")])
def test_an_unknown_outcome_stays_reserved(tmp_path, provider, error):
    provider.error = error
    with pytest.raises((RuntimeError, TimeoutError)):
        sfx.main([str(tmp_path / "cow.mp3"), "m", "moo"])
    state = ledger(tmp_path)
    assert [row["est"] for row in state["pending"].values()] == [0.05] and state["log"] == []
    assert len(provider.asked) == 1 and not (tmp_path / "cow.mp3").exists()


def test_an_answer_that_is_not_audio_is_settled_and_not_saved(tmp_path, provider):
    provider.data = b'{"error": "no such voice"}'
    with pytest.raises(ValueError, match="not mp3 audio"):
        sfx.main([str(tmp_path / "cow.mp3"), "m", "moo"])
    assert ledger(tmp_path)["pending"] == {} and not (tmp_path / "cow.mp3").exists()


def test_the_cap_is_asked_before_the_provider(tmp_path, provider):
    with pytest.raises(SystemExit, match="SPEND CAP"):
        sfx.main([str(tmp_path / "cow.mp3"), "m", "moo", "--est", "2"])
    assert provider.asked == []
