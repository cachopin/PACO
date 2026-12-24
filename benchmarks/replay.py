"""One-command offline reproduction. No registry, downloads or private inputs."""

import json
import subprocess
import sys
from pathlib import Path

from paco.compute_example import run_compute_example


def main():
    if not __debug__:
        raise SystemExit("Run without -O to retain validation assertions.")
    base = Path(__file__).resolve().parent
    root = base.parent
    trial = base / "feasibility"
    original = json.loads((trial / "captures/-1.json").read_text())
    atoms = original["extraction"]["atoms"]
    assert len(atoms) == 2 and all(a["amount"] == 0 and a["object"] is None for a in atoms)
    print("Original compiler capture:", [(x["subject"], x["predicate"]) for x in atoms], flush=True)
    subprocess.run([sys.executable, str(trial / "compare.py")], cwd=root, check=True)
    result = json.loads((root / "work/feasibility/results.json").read_text())
    expected = json.loads((trial / "results.json").read_text())
    for mode in ("oracle", "actual"):
        rows = result[mode]["rows"]
        assert rows == expected[mode]["rows"]
        print(mode, sum(r["exact"] for r in rows), "/", len(rows), "prefixes exact")
    assert result["formal_groups"] == expected["formal_groups"]
    demo = run_compute_example()
    for name in ("baseline", "optional_opportunity", "contradictory_alternatives"):
        print(name, demo[name]["total"])
    print("Five-hop historical replay and retry checks passed.")
    print("Historical aggregates only:", (base / "historical.json").read_text())


if __name__ == "__main__":
    main()
