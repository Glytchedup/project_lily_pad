"""Ask an audio-understanding model what clips sound like. Paid, one call a clip.

    python tools/art/hear.py MODEL work/sfx/cow.mp3 work/sfx/duck.mp3

One line of JSON is printed for each clip: ``file``, then the model's answers (``raw`` if it did
not answer in JSON), or ``error``. The model is not told the file's name.
"""

import argparse
import json
from pathlib import Path

if __package__:
    from . import orc
else:
    import orc

ESTIMATE = 0.01
FORMATS = ("wav", "mp3", "ogg", "flac")
QUESTION = (
    "You are checking a sound effect for a toddler's animal toy. Listen and answer in JSON with "
    "keys: heard (10 words: what the sound actually is), animal (best guess of the animal or thing, "
    "one word), speech (true if any human speech or words), music (true if any music), scary (0-3, "
    "3 = would frighten a two-year-old), clean (true if no noise, hum, clicks or cut-off), count "
    "(how many separate calls you hear). Judge only the audio.")


def _answer(text):
    """The object in the reply, which may come fenced or with words around it."""
    start, end = text.find("{"), text.rfind("}")
    if 0 <= start < end:
        try:
            return json.loads(text[start:end + 1])
        except ValueError:
            pass
    return {"raw": text.strip()}


def hear(model, clip, estimate=ESTIMATE):
    content = [{"type": "text", "text": QUESTION},
               {"type": "input_audio", "input_audio": {"data": orc.b64file(clip),
                                                       "format": clip.suffix.lower().lstrip(".")}}]
    result = orc.chat(model, [{"role": "user", "content": content}], est=estimate, _note="hear",
                      temperature=0)
    return _answer(result["choices"][0]["message"]["content"])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("model")
    p.add_argument("clips", type=Path, nargs="+")
    p.add_argument("--est", type=float, default=ESTIMATE, help="USD reserved for each clip")
    args = p.parse_args(argv)
    # Every clip is looked at before the first one is paid for.
    for clip in args.clips:
        if not clip.is_file() or clip.suffix.lower().lstrip(".") not in FORMATS:
            p.error(f"not a {', '.join(FORMATS)} file: {clip}")
    failed = 0
    for clip in args.clips:
        try:
            row = hear(args.model, clip, args.est)
        except Exception as error:      # noqa: BLE001 — one clip's failure is not the others'
            row, failed = {"error": str(error)}, failed + 1
        print(json.dumps({**row, "file": str(clip)}), flush=True)
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
