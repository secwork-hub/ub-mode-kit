"""ub-gate — one exit code over Uncle Bob's crapper / dryer / mutator.

Upstream ships three separate CLIs with three different exit conventions and
no combined gate, so this wrapper is the part that makes the promise "0 clean,
2 red" true. It runs the tools from the venv they are installed in and judges
only their output.

    python D:\\Tools\\ub-mode\\ub-gate.py <path ...> [--changed] [--mutator]
                                       [--crap 10] [--dry 0.82]

Exit: 0 every step passed, 2 at least one step failed, 1 usage/environment.
"""

from __future__ import annotations

import argparse
import subprocess
import sys

PY = sys.executable


def shell(cmd: list[str]) -> int:
    print("+ " + " ".join(cmd), flush=True)
    return subprocess.call(cmd)


def crapper(paths: list[str], threshold: float, changed: bool) -> tuple[str, bool, str]:
    cmd = [PY, "-m", "crapper", "--threshold", str(threshold), *paths]
    if changed:
        cmd.append("--changed")
    code = shell(cmd)
    # 2 means "threshold exceeded"; anything else non-zero is an environment error.
    if code == 2:
        return "crapper", False, f"CRAP over {threshold}"
    if code != 0:
        return "crapper", False, f"tool error (exit {code})"
    return "crapper", True, "every function under the CRAP threshold"


def dryer(paths: list[str], threshold: float, changed: bool) -> tuple[str, bool, str]:
    cmd = [PY, "-m", "dryer", "--threshold", str(threshold), *paths]
    if changed:
        cmd.append("--changed")
    print("+ " + " ".join(cmd), flush=True)
    out = subprocess.run(cmd, capture_output=True, text=True)
    sys.stdout.write(out.stdout)
    sys.stderr.write(out.stderr)
    if out.returncode != 0:
        return "dryer", False, f"tool error (exit {out.returncode})"
    hits = [line for line in out.stdout.splitlines() if line.startswith("DUPLICATE")]
    if hits:
        return "dryer", False, f"{len(hits)} duplicate pair(s) at or above {threshold}"
    return "dryer", True, "no structural duplicates above the threshold"


def mutator(paths: list[str], changed: bool) -> tuple[str, bool, str]:
    cmd = [PY, "-m", "mutator", *paths]
    if changed:
        cmd.append("--changed")
    code = shell(cmd)
    if code == 0:
        return "mutator", True, "every executed mutant was killed"
    if code == 3:
        return "mutator", False, "mutants survived"
    if code == 2:
        return "mutator", False, "baseline tests failed"
    return "mutator", False, f"tool error (exit {code})"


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

    print("\nub-gate")
    print("=" * 7)
    failed = 0
    for name, ok, note in steps:
        failed += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'}  {name:<8} {note}")
    print(f"\n{'clean' if not failed else f'{failed} failing step(s)'}")
    return 0 if not failed else 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
