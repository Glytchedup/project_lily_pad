"""One paid sound-effect take through the ledgered route. usage: sfx.py OUT.mp3 MODEL "prompt" [est]"""
import json, sys
from pathlib import Path
sys.path.insert(0, "tools/art")
import orc

out, model, prompt = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
est = float(sys.argv[4]) if len(sys.argv) > 4 else 0.05
if out.exists():
    raise SystemExit(f"exists: {out}")
before = orc.usage()
body = {"model": model, "input": prompt, "response_format": "mp3"}
path, token, key = orc._reserve("sfx", model, out.name, est)
try:
    with orc._request("/audio/speech", body, key=key) as resp:
        data, headers = resp.read(), dict(resp.headers)
except BaseException as exc:
    orc._settle(path, token, 0.0 if isinstance(exc, SystemExit) else None)
    raise
after = orc.usage()
cost = max(0.0, after - before)
orc._settle(path, token, cost if cost > 0 else None)
out.parent.mkdir(parents=True, exist_ok=True)
out.write_bytes(data)
Path(str(out) + ".json").write_text(json.dumps({"model": model, "prompt": prompt, "bytes": len(data),
                                                "cost_seen": cost}, indent=2) + "\n", encoding="utf-8")
print(out.name, len(data), "bytes", "cost_seen", round(cost, 5), headers.get("Content-Type"))
