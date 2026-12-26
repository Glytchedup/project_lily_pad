"""One paid sound-effect take through the spend ledger.

    python tools/art/sfx.py work/sfx/cow.mp3 MODEL "one gentle moo"

The receipt is written beside the take (``cow.mp3.json``). A take is never written over one that
is there: choose a new name. A refused request costs nothing; with no answer, or one that is not
an HTTP refusal, the reservation stays in the ledger's ``pending`` until it is reconciled
against the provider's billing.
"""

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from tempfile import gettempdir

if __package__:
    from . import orc
else:
    import orc

ESTIMATE = 0.05


def _refused(error):
    """Did the provider turn the request down? A timeout (408) and a server error did not say."""
    status = re.search(r"HTTP (\d{3})", str(error))
    return bool(status) and status[1].startswith("4") and status[1] != "408"


def _is_audio(data, fmt):
    if fmt == "wav":
        return data.startswith(b"RIFF") and data[8:12] == b"WAVE"
    return data.startswith(b"ID3") or (len(data) > 2 and data[0] == 255 and data[1] & 224 == 224)


def _take(out, receipt, model, prompt, estimate):
    fmt = out.suffix.lower().lstrip(".")
    path, token, key = orc._reserve("sfx", model, out.name, estimate)
    try:
        before = orc._money(orc._key_data(key)["usage"])
    except BaseException:
        orc._settle(path, token, 0)                 # nothing was asked for
        raise
    try:
        body = {"model": model, "input": prompt, "response_format": fmt}
        with orc._request("/audio/speech", body, key=key) as response:
            data = response.read()
    except RuntimeError as error:
        if _refused(error):
            orc._settle(path, token, 0)
        raise
    try:
        seen = max(0, orc._money(orc._key_data(key)["usage"]) - before)
    except Exception:                               # noqa: BLE001 — the take is paid for: keep it
        seen = 0
    # The key's total can be late: unmoved, it says nothing, and the estimate stands.
    orc._settle(path, token, seen or None)
    if not _is_audio(data, fmt):
        raise ValueError(f"The answer is not {fmt} audio; nothing written to {out}")
    orc.atomic_write(out, data)
    meta = {"model": model, "prompt": prompt, "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(), "estimate": estimate, "cost_seen": float(seen)}
    orc.atomic_write(receipt, (json.dumps(meta, indent=2) + "\n").encode("utf-8"))


def render(out, model, prompt, estimate=ESTIMATE):
    out = Path(out).resolve()
    receipt = Path(str(out) + ".json")
    if out.suffix.lower() not in (".mp3", ".wav"):
        raise ValueError(f"Expected a .wav or .mp3 output: {out}")
    if not prompt.strip():
        raise ValueError("A prompt is required")
    out.parent.mkdir(parents=True, exist_ok=True)
    lock_id = hashlib.sha256(os.fsencode(os.path.normcase(str(out)))).hexdigest()
    with orc._lock(Path(gettempdir()) / ("lilypad-sfx-" + lock_id)):
        if out.exists() or receipt.exists():
            raise ValueError(f"Already there: {out}. Choose a new output for a new take.")
        _take(out, receipt, model, prompt, estimate)
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("out", type=Path)
    p.add_argument("model")
    p.add_argument("prompt")
    p.add_argument("--est", type=float, default=ESTIMATE, help="USD reserved for the take")
    args = p.parse_args(argv)
    print(render(args.out, args.model, args.prompt, args.est))


if __name__ == "__main__":
    main()
