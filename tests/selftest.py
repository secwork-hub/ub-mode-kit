"""Self-check for bin/ub-gate.py: the verdicts, not the tools.

Recorded tool output goes in, the expected (ok, note) comes out. This pins the part
that actually breaks — the parsers and the fail-closed rule — without needing
crapper, pytest or coverage installed, so it runs on a bare interpreter:

    python tests/selftest.py

Exit 0 all cases pass, 1 at least one failed.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import pathlib
import subprocess
import sys
from unittest.mock import patch

GATE = pathlib.Path(__file__).resolve().parents[1] / "bin" / "ub-gate.py"
_spec = importlib.util.spec_from_file_location("ub_gate", GATE)
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)

# mutator prints this summary last; the second row is a per-function row that must NOT win.
MUTATOR_CLEAN = """\
Function Namespace  Killed  Survived  Uncovered  Sites   Score
--------------------------------------------------------------
add      calc            1         0          0      1 100.0%
--------------------------------------------------------------
Total                    2         0          0      2  100.0%
"""

MUTATOR_SURVIVED = """\
Total                    1         1          0      2  50.0%
"""

MUTATOR_VACUOUS = """\
Total                    0         0          3      0      -
"""

# Sites exist but tests never reach them: upstream exits 0, the gate must not call this clean.
MUTATOR_NOTHING_EXECUTED = """\
Total                    0         0          2      2      -
"""

# Partly checked: honest pass, but the note must not claim every site was killed.
MUTATOR_WITH_HOLE = """\
Total                    1         0          1      2  50.0%
"""

CASES = [
    ("crapper clean", gate.judge_crapper(0, "", 10.0), (True, "every function under the CRAP threshold")),
    ("crapper over threshold", gate.judge_crapper(2, "", 10.0), (False, "CRAP over 10.0")),
    ("crapper tool error", gate.judge_crapper(1, "", 10.0), (False, "tool error (exit 1)")),
    (
        "crapper with no coverage data names the test setup, not the code",
        gate.judge_crapper(2, "CoverageWarning: No data was collected. (no-data-collected)\n", 10.0),
        (False, "coverage was not collected (no pytest tests ran) - CRAP is not a code verdict here"),
    ),
    (
        "crapper with a failed pytest run does not blame the code",
        gate.judge_crapper(2, "Python tests exited 3 in C:\\proj. Coverage was still recorded.\n", 10.0),
        (False, "python tests did not run (pytest exited 3) - CRAP is not a code verdict here"),
    ),
    ("dryer clean", gate.judge_dryer(0, "Scan: 3 files\n", 0.82), (True, "no structural duplicates above the threshold")),
    (
        "dryer duplicate",
        gate.judge_dryer(0, "DUPLICATE score=1.00\n", 0.82),
        (False, "1 duplicate pair(s) at or above 0.82"),
    ),
    ("dryer tool error", gate.judge_dryer(1, "", 0.82), (False, "tool error (exit 1)")),
    ("mutator all killed", gate.judge_mutator(0, MUTATOR_CLEAN), (True, "all 2 site(s) killed")),
    ("mutator survivors", gate.judge_mutator(3, MUTATOR_SURVIVED), (False, "1 of 2 site(s) survived")),
    (
        "mutator vacuous run is not a pass",
        gate.judge_mutator(0, MUTATOR_VACUOUS),
        (False, "0 of 0 site(s) executed - nothing was checked, not a pass"),
    ),
    (
        "mutator unparsable summary fails closed",
        gate.judge_mutator(0, "something changed upstream\n"),
        (False, "0 of 0 site(s) executed - nothing was checked, not a pass"),
    ),
    (
        "mutator sites never executed is not a pass",
        gate.judge_mutator(0, MUTATOR_NOTHING_EXECUTED),
        (False, "0 of 2 site(s) executed - nothing was checked, not a pass"),
    ),
    (
        "mutator partly covered passes with the hole named",
        gate.judge_mutator(0, MUTATOR_WITH_HOLE),
        (True, "1 of 2 site(s) killed, 1 uncovered"),
    ),
    (
        "mutator missing Total row fails closed",
        gate.judge_mutator(0, MUTATOR_CLEAN.split("Total", 1)[0]),
        (False, "0 of 0 site(s) executed - nothing was checked, not a pass"),
    ),
    ("mutator baseline failed", gate.judge_mutator(2, MUTATOR_CLEAN), (False, "baseline tests failed")),
    ("mutator tool error overrides clean totals", gate.judge_mutator(1, MUTATOR_CLEAN), (False, "tool error (exit 1)")),
]


# Synthetic trust-boundary regressions, not recorded upstream output.
# The last standalone Total row is authoritative even when it cannot be parsed.
for label, code, text, want in [
    ("clean then malformed Total fails closed", 0, MUTATOR_CLEAN + "Total malformed\n",
     (False, "0 of 0 site(s) executed - nothing was checked, not a pass")),
    ("malformed then clean Total accepts final row", 0, "Total malformed\n" + MUTATOR_CLEAN,
     (True, "all 2 site(s) killed")),
    ("last valid Total with survivors wins", 0, MUTATOR_CLEAN + MUTATOR_SURVIVED,
     (False, "1 of 2 site(s) survived")),
    ("last valid clean Total wins", 0, MUTATOR_SURVIVED + MUTATOR_CLEAN,
     (True, "all 2 site(s) killed")),
    ("truncated final Total fails closed", 0, MUTATOR_CLEAN + "Total\n",
     (False, "0 of 0 site(s) executed - nothing was checked, not a pass")),
    ("indented malformed final Total fails closed", 0, MUTATOR_CLEAN + " \tTotal \tmalformed\n",
     (False, "0 of 0 site(s) executed - nothing was checked, not a pass")),
    ("Total prefix lookalikes are ordinary text", 0, MUTATOR_CLEAN + "Totals malformed\nTotalCount malformed\n",
     (True, "all 2 site(s) killed")),
    ("embedded Total is ordinary text", 0, MUTATOR_CLEAN + "diagnostic mentions Total malformed\n",
     (True, "all 2 site(s) killed")),
    ("tool error overrides malformed final Total", 1, MUTATOR_CLEAN + "Total malformed\n",
     (False, "tool error (exit 1)")),
]:
    CASES.append((f"mutator {label}", gate.judge_mutator(code, text), want))


def argument_result(argv: list[str]) -> tuple[int, int]:
    # No external tools: pin validation before either stage can run.
    with patch.object(gate, "threshold_stage", return_value=("stub", True, "stub", "")) as stage, \
         contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        try:
            code = gate.main(argv)
        except SystemExit as exc:
            code = exc.code
        return code, stage.call_count


for option, values in [("--crap", ["nan", "inf", "-inf", "-1"]),
                       ("--dry", ["nan", "inf", "-inf", "-0.1", "1.01"])]:
    for value in values:
        CASES.append((f"reject {option}={value} before tools", argument_result([f"{option}={value}"]), (2, 0)))
for argv in [[], ["--crap=0", "--dry=0"], ["--crap=15", "--dry=1"]]:
    CASES.append((f"valid thresholds {argv}", argument_result(argv), (0, 2)))


def stage_result(name: str, changed: bool) -> tuple:
    limit, judge = (10.0, gate.judge_crapper) if name == "crapper" else (0.82, gate.judge_dryer)
    code, stdout = (2, "CRAP report\n") if name == "crapper" else (0, "DUPLICATE score=1.00\n")
    stderr = "tool diagnostic\n"
    with patch.object(gate.subprocess, "run", return_value=subprocess.CompletedProcess([], code, stdout, stderr)) as run:
        result = gate.threshold_stage(name, ["a.py", "b.py"], limit, changed, judge)
    command = [gate.PY, "-m", name, "--threshold", str(limit), "a.py", "b.py"]
    if changed:
        command.append("--changed")
    return result, run.call_args == ((command,), {"capture_output": True, "text": True})


for name, note, stdout in [
    ("crapper", "CRAP over 10.0", "CRAP report\n"),
    ("dryer", "1 duplicate pair(s) at or above 0.82", "DUPLICATE score=1.00\n"),
]:
    for changed in (False, True):
        CASES.append((f"{name} stage changed={changed}: argv, verdict, stdout+stderr",
                      stage_result(name, changed),
                      ((name, False, note, stdout + "tool diagnostic\n"), True)))


def main_result(argv: list[str], responses: list[tuple[int, str, str]]) -> tuple:
    stdout, stderr = io.StringIO(), io.StringIO()
    with patch.object(gate.subprocess, "run", side_effect=[
        subprocess.CompletedProcess([], code, out, err) for code, out, err in responses
    ]) as run, contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = gate.main(argv)
    return code, stdout.getvalue(), stderr.getvalue(), [call.args[0] for call in run.call_args_list]


code, out, err, commands = main_result([], [(0, "hidden crapper\n", ""), (0, "hidden dryer\n", "")])
CASES.append(("default CLI: thresholds, paths, clean exit and quiet tools",
              (code, out.endswith("\nclean\n"), "hidden" not in out, err, commands),
              (0, True, True, "", [
                  [gate.PY, "-m", "crapper", "--threshold", "10.0", "."],
                  [gate.PY, "-m", "dryer", "--threshold", "0.82", "."],
              ])))
code, out, err, commands = main_result(
    ["a.py", "b.py", "--crap=15", "--dry=1", "--changed", "--mutator"],
    [(2, "crapper stdout\n", "crapper stderr\n"),
     (0, "DUPLICATE score=1.00\n", "dryer stderr\n"),
     (1, MUTATOR_CLEAN, "mutator stderr\n")],
)
CASES.append(("custom CLI: all failed stages retain raw streams and exit 2",
              (code, out.endswith("\n3 failing step(s)\n"), err, commands,
               all(text in out for text in ["crapper stdout\ncrapper stderr", "DUPLICATE score=1.00\ndryer stderr",
                                            MUTATOR_CLEAN, "mutator stderr", "tool error (exit 1)"])),
              (2, True, "", [
                  [gate.PY, "-m", "crapper", "--threshold", "15.0", "a.py", "b.py", "--changed"],
                  [gate.PY, "-m", "dryer", "--threshold", "1.0", "a.py", "b.py", "--changed"],
                  [gate.PY, "-m", "mutator", "a.py", "b.py", "--changed"],
              ], True)))


def main() -> int:
    failures = 0
    for label, got, want in CASES:
        ok = got == want
        failures += 0 if ok else 1
        detail = "" if ok else f"  got {got!r}, want {want!r}"
        print(f"{'PASS' if ok else 'FAIL'}  {label}{detail}")
    print(f"\n{len(CASES) - failures}/{len(CASES)} cases passed")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
