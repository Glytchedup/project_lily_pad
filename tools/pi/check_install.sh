# Read every installed file back from the Pi's card and compare it with what was installed.
#
#     pwsh tools/pi/pi_run.ps1 -Script tools/pi/check_install.sh
#
# Run it after any install, before locking the card, and again after the restart. A card that damages
# what is written to it goes unnoticed until then: the files are read from memory, where they are
# still good. Changes nothing (it empties the kernel's file cache, so the toy may stutter once).
# Exit code 0 when every file is good.
sync
echo 3 | sudo tee /proc/sys/vm/drop_caches >/dev/null
python3 - <<'PY'
import base64, csv, glob, hashlib, importlib.util, marshal, os, sys, warnings

site = glob.glob("/opt/lilypad/venv/lib/python3*/site-packages")[0]
checked = bad = 0
for record in glob.glob(site + "/*.dist-info/RECORD"):
    try:
        with open(record, newline="", encoding="utf-8") as f:
            rows = list(csv.reader(f))
    except (OSError, UnicodeError, csv.Error) as exc:
        print("BAD ", record, exc)
        bad += 1
        continue
    for row in rows:
        if len(row) < 2 or not row[1].startswith("sha256="):
            continue
        checked += 1
        try:
            with open(os.path.join(site, row[0]), "rb") as f:
                digest = hashlib.sha256(f.read()).digest()
        except OSError as exc:
            print("BAD ", row[0], exc)
            bad += 1
            continue
        if base64.urlsafe_b64encode(digest).rstrip(b"=").decode() != row[1][7:]:
            print("BAD ", row[0])
            bad += 1
warnings.simplefilter("ignore")
compiled = glob.glob(site + f"/**/*.cpython-{sys.version_info[0]}{sys.version_info[1]}.pyc", recursive=True)
for path in compiled:
    try:
        with open(path, "rb") as f:
            cached = marshal.loads(f.read()[16:])
        # Python runs this copy, not the source, so it must equal the source compiled afresh.
        with open(importlib.util.source_from_cache(path), "rb") as f:
            fresh = compile(f.read(), path, "exec", dont_inherit=True, optimize=0)
        if cached != fresh:
            raise ValueError("differs from its source")
    except Exception as exc:
        print("BAD ", path, exc)
        bad += 1
print(f"{checked} installed files and {len(compiled)} compiled ones read from the card: {bad} damaged")
sys.exit(1 if bad else 0)
PY
