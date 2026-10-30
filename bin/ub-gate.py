"""ub-gate — one exit code over Uncle Bob's crapper / dryer / mutator.

Upstream ships three separate CLIs with three different exit conventions and no
combined gate, so this wrapper is the part that makes the promise "0 clean, 2
red" true. Tool output is echoed only when a step fails: a green run is three
lines, and reading a giant report to learn "nothing is wrong" is what makes
agents stop running the gate.

    python ub-gate.py <path ...> [--changed] [--mutator] [--crap 10] [--dry 0.82]

Exit: 0 every step passed, 2 at least one step failed, 1 usage/environment.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys

PY = sys.executable
# mutator's totals row (last one printed): killed, survived, uncovered, sites, score
TOTALS = re.compile(r"(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+([\d.]+%|-)")


def run(cmd: list[str]) -> tuple[int, str]:
    out = subprocess.run(cmd, capture_output=True, text=True)
    return out.returncode, out.stdout + out.stderr


def crapper(paths: list[str], threshold: float, changed: bool) -> tuple[str, bool, str, str]:
    cmd = [PY, "-m", "crapper", "--threshold", str(threshold), *paths]
    if changed:
        cmd.append("--changed")
    code, text = run(cmd)
    if code == 2:
        return "crapper", False, f"CRAP over {threshold}", text
    if code != 0:
        return "crapper", False, f"tool error (exit {code})", text
    return "crapper", True, "every function under the CRAP threshold", ""


def dryer(paths: list[str], threshold: float, changed: bool) -> tuple[str, bool, str, str]:
    cmd = [PY, "-m", "dryer", "--threshold", str(threshold), *paths]
    if changed:
        cmd.append("--changed")
    code, text = run(cmd)
    if code != 0:
        return "dryer", False, f"tool error (exit {code})", text
    hits = [line for line in text.splitlines() if line.startswith("DUPLICATE")]
    if hits:
        return "dryer", False, f"{len(hits)} duplicate pair(s) at or above {threshold}", "\n".join(hits)
    return "dryer", True, "no structural duplicates above the threshold", ""


def mutator(paths: list[str], changed: bool) -> tuple[str, bool, str, str]:
    cmd = [PY, "-m", "mutator", *paths]
    if changed:
        cmd.append("--changed")
    code, text = run(cmd)
    totals = None
    for line in reversed(text.splitlines()):
        found = TOTALS.search(line)
        if found:
            totals = tuple(int(part) for part in found.groups()[:4])
            break
    killed, survived, _uncovered, sites = totals or (0, 0, 0, 0)
    if code == 2:
        return "mutator", False, "baseline tests failed", text
    if code not in (0, 3):
        return "mutator", False, f"tool error (exit {code})", text
    if sites == 0:
        # Exit 0 with no sites means no coverage reached the mutants: nothing was checked.
        return "mutator", False, "0 mutation sites - nothing was checked, not a pass", text
    if code == 3 or survived:
        return "mutator", False, f"{survived} of {sites} site(s) survived", text
    return "mutator", True, f"all {sites} site(s) killed", ""


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", default=["."])
    parser.add_argument("--crap", type=float, default=10.0)
    parser.add_argument("--dry", type=float, default=0.82)
    parser.add_argument("--changed", action="store_true", help="only git additions and edits")
    parser.add_argument("--mutator", action="store_true", help="also run mutation testing (slow)")
    args = parser.parse_args(argv)

    paths = args.paths or ["."]
    steps = [crapper(paths, args.crap, args.changed), dryer(paths, args.dry, args.changed)]
    if args.mutator:
        steps.append(mutator(paths, args.changed))

    failed = [step for step in steps if not step[1]]
    print("\nub-gate")
    print("=" * 7)
    for name, ok, note, _ in steps:
        print(f"{'PASS' if ok else 'FAIL'}  {name:<8} {note}")
    for name, _ok, note, text in failed:
        print(f"\n{name}: {note}\n{text.rstrip()}")
    print(f"\n{'clean' if not failed else f'{len(failed)} failing step(s)'}")
    return 0 if not failed else 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
