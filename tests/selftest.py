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
]


def argument_result(argv: list[str]) -> tuple[int, int]:
    # No external tools: pin validation before either stage can run.
    with patch.object(gate, "crapper", return_value=("crapper", True, "stub", "")) as crap, \
         patch.object(gate, "dryer", return_value=("dryer", True, "stub", "")) as dry, \
         contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        try:
            code = gate.main(argv)
        except SystemExit as exc:
            code = exc.code
        return code, crap.call_count + dry.call_count


for option, values in [("--crap", ["nan", "inf", "-inf", "-1"]),
                       ("--dry", ["nan", "inf", "-inf", "-0.1", "1.01"])]:
    for value in values:
        CASES.append((f"reject {option}={value} before tools", argument_result([f"{option}={value}"]), (2, 0)))
for argv in [[], ["--crap=0", "--dry=0"], ["--crap=15", "--dry=1"]]:
    CASES.append((f"valid thresholds {argv}", argument_result(argv), (0, 2)))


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
