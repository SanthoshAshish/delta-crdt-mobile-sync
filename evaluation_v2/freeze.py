"""Record or verify SHA-256 fingerprints of the protocol and the model code.

python freeze.py record   write freeze_manifest.json
python freeze.py          verify nothing has changed since
"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(HERE, "freeze_manifest.json")


def current():
    paths = ["PROTOCOL.md"] + sorted(
        "src/" + n for n in os.listdir(os.path.join(HERE, "src")) if n.endswith(".py"))
    out = {}
    for p in paths:
        with open(os.path.join(HERE, p), "rb") as f:
            out[p] = hashlib.sha256(f.read()).hexdigest()
    return out


if __name__ == "__main__":
    now = current()
    if sys.argv[1:] == ["record"]:
        with open(MANIFEST, "w") as f:
            json.dump(now, f, indent=1)
        print(f"recorded {len(now)} files")
    else:
        with open(MANIFEST) as f:
            then = json.load(f)
        changed = sorted(k for k in set(then) | set(now) if then.get(k) != now.get(k))
        print("unchanged" if not changed else f"CHANGED: {changed}")
        sys.exit(1 if changed else 0)
