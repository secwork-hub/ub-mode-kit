"""ub-gate — one exit code over Uncle Bob's crapper / dryer / mutator.

Upstream ships three separate CLIs with three different exit conventions and no
combined gate, so this wrapper is the part that makes the promise "0 clean, 2
red" true. Tool output is echoed only when a step fails: a green run is three
lines, and reading a giant report to learn "nothing is wrong" is what makes
agents stop running the gate.

    python ub-gate.py <path ...> [--changed] [--mutator] [--crap 10] [--dry 0.82]

Exit: 0 every step passed; 2 a step failed (including tool errors) or invalid arguments.
Unhandled runtime errors may terminate with 1; there is no separate environment-error contract.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import math
import re
import subprocess
import sys

PY = sys.executable
# mutator's totals row (last one printed): killed, survived, uncovered, sites, score
TOTALS = re.compile(r"^\s*Total\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+([\d.]+%|-)\s*$")
# coverage.py's own warning when pytest collected no tests: every function would read 0%.
CRAP_NO_COVERAGE = "No data was collected"
# crapper keeps a usably-shaped report when pytest itself could not run (2 interrupted,
# 3 internal error / no tests collected, 4 usage error, 5 nothing collected): every
# function then reads 0% and CRAP explodes, but the number is about the test run.
PYTEST_DID_NOT_RUN = re.compile(r"Python tests exited ([2-5]) in ")


def run(cmd: list[str]) -> tuple[int, str]:
    out = subprocess.run(cmd, capture_output=True, text=True)
    return out.returncode, out.stdout + out.stderr


def judge_crapper(code: int, text: str, threshold: float) -> tuple[bool, str]:
    if code == 2 and CRAP_NO_COVERAGE in text:
        # pytest collected nothing, so every function scored 0% and CRAP exploded:
        # the verdict is about the test setup, not about the code.
        return False, "coverage was not collected (no pytest tests ran) - CRAP is not a code verdict here"
    did_not_run = PYTEST_DID_NOT_RUN.search(text)
    if code == 2 and did_not_run:
        return False, (
            f"python tests did not run (pytest exited {did_not_run.group(1)})"
            " - CRAP is not a code verdict here"
        )
    if code == 2:
        return False, f"CRAP over {threshold}"
    if code != 0:
        return False, f"tool error (exit {code})"
    return True, "every function under the CRAP threshold"


def judge_dryer(code: int, text: str, threshold: float) -> tuple[bool, str]:
    if code != 0:
        return False, f"tool error (exit {code})"
    hits = [line for line in text.splitlines() if line.startswith("DUPLICATE")]
    if hits:
        return False, f"{len(hits)} duplicate pair(s) at or above {threshold}"
    return True, "no structural duplicates above the threshold"


def judge_mutator(code: int, text: str) -> tuple[bool, str]:
    # Select before parsing: a malformed final Total must not expose an older clean row.
    summary = next((line for line in reversed(text.splitlines())
                    if re.match(r"^\s*Total(?:\s|$)", line)), "")
    found = TOTALS.search(summary)
    killed, survived, uncovered, sites = (
        tuple(int(part) for part in found.groups()[:4]) if found else (0, 0, 0, 0)
    )
    if code == 2:
        return False, "baseline tests failed"
    if code not in (0, 3):
        return False, f"tool error (exit {code})"
    if killed + survived == 0:
        # Exit 0 with nothing executed means no coverage reached the mutants: nothing was checked.
        return False, f"0 of {sites} site(s) executed - nothing was checked, not a pass"
    if code == 3 or survived:
        return False, f"{survived} of {sites} site(s) survived"
    if uncovered:
        # The hole is real, but it is a coverage hole: crapper has already scored it. Say so.
        return True, f"{killed} of {sites} site(s) killed, {uncovered} uncovered"
    return True, f"all {sites} site(s) killed"


def threshold_stage(
    name: str, paths: list[str], threshold: float, changed: bool,
    judge: Callable[[int, str, float], tuple[bool, str]],
) -> tuple[str, bool, str, str]:
    cmd = [PY, "-m", name, "--threshold", str(threshold), *paths]
    if changed:
        cmd.append("--changed")
    code, text = run(cmd)
    ok, note = judge(code, text, threshold)
    return name, ok, note, text


def mutator(paths: list[str], changed: bool) -> tuple[str, bool, str, str]:
    cmd = [PY, "-m", "mutator", *paths]
    if changed:
        cmd.append("--changed")
    code, text = run(cmd)
    ok, note = judge_mutator(code, text)
    return "mutator", ok, note, text


def threshold(value: str) -> float:
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise argparse.ArgumentTypeError("must be finite and >= 0")
    return number


def similarity(value: str) -> float:
    number = threshold(value)
    if number > 1:
        raise argparse.ArgumentTypeError("must be between 0 and 1")
    return number


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", default=["."])
    parser.add_argument("--crap", type=threshold, default=10.0)
    parser.add_argument("--dry", type=similarity, default=0.82)
    parser.add_argument("--changed", action="store_true", help="only git additions and edits")
    parser.add_argument("--mutator", action="store_true", help="also run mutation testing (slow)")
    args = parser.parse_args(argv)

    paths = args.paths or ["."]
    steps = [
        threshold_stage("crapper", paths, args.crap, args.changed, judge_crapper),
        threshold_stage("dryer", paths, args.dry, args.changed, judge_dryer),
    ]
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
