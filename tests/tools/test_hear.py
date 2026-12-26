"""What the listening tool sends and prints, with the model faked."""

import base64
import json

import pytest

from tools.art import hear, orc


@pytest.fixture
def model(monkeypatch):
    """``orc.chat`` answering from ``replies`` in turn; nothing may reach the network."""
    monkeypatch.setattr(orc.urllib.request, "urlopen",
                        lambda *a, **k: pytest.fail("Unexpected network access"))
    replies, asked = [], []

    def chat(name, messages, **kwargs):
        asked.append((name, messages[0]["content"], kwargs))
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return {"choices": [{"message": {"content": reply}}]}

    monkeypatch.setattr(orc, "chat", chat)
    return replies, asked


def clips(tmp_path, *names):
    for name in names:
        (tmp_path / name).write_bytes(name.encode())
    return [str(tmp_path / name) for name in names]


def lines(capsys):
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


def test_each_clip_is_sent_and_answered_in_one_line(tmp_path, model, capsys):
    replies, asked = model
    replies += ['```json\n{"animal": "cow",\n "scary": 0}\n```', "it is a duck"]
    moo, quack = clips(tmp_path, "cow.mp3", "duck.ogg")
    hear.main(["test/ear", moo, quack])
    assert lines(capsys) == [{"animal": "cow", "scary": 0, "file": moo},
                             {"raw": "it is a duck", "file": quack}]
    (name, content, options), second = asked
    assert name == "test/ear" and options["est"] == 0.01 and options["temperature"] == 0
    assert content[1]["input_audio"] == {"data": base64.b64encode(b"cow.mp3").decode(),
                                         "format": "mp3"}
    assert "cow" not in content[0]["text"] and second[1][1]["input_audio"]["format"] == "ogg"


def test_one_failure_is_told_and_the_rest_are_still_heard(tmp_path, model, capsys):
    replies, _ = model
    replies += [RuntimeError("OpenRouter returned HTTP 429"), "{}"]
    one, two = clips(tmp_path, "a.wav", "b.wav")
    with pytest.raises(SystemExit) as stop:
        hear.main(["m", one, two])
    assert stop.value.code == 1
    assert lines(capsys) == [{"error": "OpenRouter returned HTTP 429", "file": one}, {"file": two}]


def test_a_wrong_path_is_found_before_anything_is_paid_for(tmp_path, model):
    _, asked = model
    one, = clips(tmp_path, "a.wav")
    for wrong in (str(tmp_path / "nothing.wav"), clips(tmp_path, "notes.txt")[0]):
        with pytest.raises(SystemExit):
            hear.main(["m", one, wrong])
    assert asked == []
