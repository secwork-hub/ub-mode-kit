"""End-to-end check: run bin/ub-gate.py over the bundled fixtures and assert the exit codes.

selftest.py pins the verdicts; this pins the whole thing — real crapper, real coverage, real
exit code. It needs the interpreter that has crapper/dryer/mutator installed (the kit venv)
and it creates a project venv with pytest+coverage inside the green fixture, so the first run
takes about a minute.

    <venv>/Scripts/python.exe tests/e2e.py

Exit 0 every expectation met, 1 otherwise.
"""

from __future__ import annotations

import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
GATE = HERE.parent / "bin" / "ub-gate.py"
FIXTURES = HERE.parent / "fixtures"


def fixture_venv(fixture: pathlib.Path) -> pathlib.Path:
    venv = fixture / ".venv"
    py = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not py.exists():
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
        subprocess.run([str(py), "-m", "pip", "install", "--quiet", "pytest", "coverage"], check=True)
    return py


def gate(fixture: pathlib.Path, *extra: str) -> tuple[int, str]:
    out = subprocess.run([sys.executable, str(GATE), ".", *extra], cwd=fixture, capture_output=True, text=True)
    return out.returncode, out.stdout + out.stderr


def main() -> int:
    fixture_venv(FIXTURES / "green")

    cases = [
        ("red fixture is rejected", (FIXTURES / "red",), 2, ["CRAP over 10.0", "duplicate pair(s) at or above 0.82"]),
        ("green fixture is clean", (FIXTURES / "green", "--mutator"), 0, ["clean", "site(s) killed"]),
    ]

    failures = 0
    for label, args, want_code, want_text in cases:
        code, text = gate(*args)
        problems = []
        if code != want_code:
            problems.append(f"exit {code}, want {want_code}")
        for needle in want_text:
            if needle not in text:
                problems.append(f"output missing {needle!r}")
        failures += 0 if not problems else 1
        print(f"{'PASS' if not problems else 'FAIL'}  {label}" + (f"  ({'; '.join(problems)})" if problems else ""))
        if problems:
            print(text.rstrip())

    print(f"\n{len(cases) - failures}/{len(cases)} end-to-end cases passed")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
