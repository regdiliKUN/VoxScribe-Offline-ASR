"""Independent one-command verification of the assessment deliverables.

COMMANDS is the canonical list.  scripts/check_project_meta.py parses it and
asserts each command appears in .github/workflows/ci.yml, so a third party can
reproduce every gate without access to the assessment workspace.
"""
from __future__ import annotations

import argparse
import importlib
import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

COMMANDS = [
    "python scripts/check_project_meta.py --summary",
    "python -m compileall -q src scripts tests",
    "python -m ruff check src scripts --select E9,F63,F7,F82",
    "python -m pytest tests/test_quality_rounds.py -q",
    "python -m pytest tests -q --ignore=tests/test_quality_rounds.py",
]
FAST_COUNT = 3

ARGV = [
    [sys.executable, "scripts/check_project_meta.py", "--summary"],
    [sys.executable, "-m", "compileall", "-q", "src", "scripts", "tests"],
    [sys.executable, "-m", "ruff", "check", "src", "scripts",
     "--select", "E9,F63,F7,F82"],
    [sys.executable, "-m", "pytest", "tests/test_quality_rounds.py", "-q"],
    [sys.executable, "-m", "pytest", "tests", "-q",
     "--ignore=tests/test_quality_rounds.py"],
]


DOCTOR_MODULES = ("pytest", "ruff", "yaml")

DOCTOR_SCOPE = {"fast": ("ruff", "yaml"), "full": DOCTOR_MODULES}

DOCTOR_PACKAGES = {"pytest": "pytest", "ruff": "ruff", "yaml": "PyYAML"}


def _version(mod: str):
    from importlib.metadata import PackageNotFoundError, version
    try:
        return version(DOCTOR_PACKAGES.get(mod, mod))
    except PackageNotFoundError:
        return None


def _probe(mod: str) -> str:
    """Actually import ``mod``: locating a file is not proof it works."""
    import contextlib
    import io
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            importlib.import_module(mod)
    except ModuleNotFoundError:
        return "missing"
    except Exception:                       # corrupt install, bad __init__, ...
        return "broken"
    return "ok"


def doctor(scope: str = "full") -> dict:
    """Report whether THIS interpreter can run every canonical gate."""
    if scope not in DOCTOR_SCOPE:
        raise ValueError("unknown doctor scope: %r" % scope)
    states = {m: _probe(m) for m in DOCTOR_SCOPE[scope]}
    missing = [m for m, s in states.items() if s == "missing"]
    broken = [m for m, s in states.items() if s == "broken"]
    return {"ok": not (missing or broken), "missing": missing,
            "broken": broken, "states": states,
            "versions": {m: _version(m) for m in DOCTOR_MODULES},
            "checked": list(DOCTOR_SCOPE[scope]),
            "python": sys.version.split()[0], "interpreter": sys.executable,
            "probe": "import", "scope": scope}


def _argv_for(display: str) -> list[str]:
    """Return the executable argv for a display command, from ARGV by index."""
    import shlex
    try:
        return list(ARGV[COMMANDS.index(display)])
    except ValueError:
        # Replace the leading interpreter word, do not merely drop it: a
        # display command may name a different launcher ("py -3.13 ...").
        parts = shlex.split(display)
        return [sys.executable, *parts[1:]] if parts else [sys.executable]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fast", action="store_true",
                    help="run only the three pre-test gates")
    ap.add_argument("--list", action="store_true",
                    help="print the canonical commands without running them")
    ap.add_argument("--json", action="store_true",
                    help="emit one JSON line of per-command results")
    ap.add_argument("--doctor", action="store_true",
                    help="diagnose interpreter dependencies only")
    ap.add_argument("--scope", choices=("fast", "full"), default="full",
                    help="doctor scope: fast=gate deps, full=all gates")
    args = ap.parse_args(argv)
    if args.doctor:
        report = doctor(scope=args.scope)
        if args.json:
            import json as _json
            print(_json.dumps({"all_ok": report["ok"], "doctor": report},
                              ensure_ascii=False, sort_keys=True))
        else:
            print("[DOCTOR] python=%s" % report["python"])
            print("[DOCTOR] interpreter=%s" % report["interpreter"])
            print("[DOCTOR] missing=%s" % (report["missing"] or "none"))
            print("[DOCTOR] broken=%s" % (report["broken"] or "none"))
            print("DOCTOR %s" % ("OK" if report["ok"] else
                                 "MISSING OR BROKEN DEPS"))
        return 0 if report["ok"] else 2
    if len(ARGV) != len(COMMANDS):
        print("[FATAL] ARGV/COMMANDS drift: %d vs %d -- fix "
              "scripts/verify_deliverables.py" % (len(ARGV), len(COMMANDS)))
        return 2
    commands = COMMANDS[:FAST_COUNT] if args.fast else COMMANDS
    if args.list:
        for cmd in commands:
            print(cmd)
        return 0
    results = []
    records = []
    for cmd in commands:
        try:
            timeout = int(os.environ.get("VOX_VERIFY_TIMEOUT", "600"))
            if timeout <= 0:
                raise ValueError("must be positive")
        except (TypeError, ValueError):
            timeout = 600
            if not args.json:
                print("[WARN] invalid VOX_VERIFY_TIMEOUT, using 600")
        t0 = time.monotonic()
        try:
            proc = subprocess.run(_argv_for(cmd), cwd=str(ROOT),
                                  capture_output=True, text=True,
                                  encoding="utf-8", errors="replace",
                                  timeout=timeout)
            ok = proc.returncode == 0
            detail = (proc.stdout + proc.stderr)[-800:]
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            ok, rc = False, "TIMEOUT"
            detail = "exceeded %ds" % timeout
        secs = time.monotonic() - t0
        records.append({"command": cmd, "ok": ok, "rc": rc,
                        "seconds": round(secs, 3),
                        "interpreter": sys.executable,
                        "python": sys.version.split()[0]})
        if not args.json:
            print("[%s] %s (rc=%s, %.1fs)" % ("OK" if ok else "FAIL", cmd, rc, secs))
            if not ok:
                print(detail)
        results.append(ok)
    if args.json:
        import json as _json
        print(_json.dumps({"all_ok": all(results), "results": records,
                           "workspace": str(ROOT),
                           "doctor": doctor(scope="fast" if args.fast else "full")},
                          ensure_ascii=False, sort_keys=True))
    else:
        print("VERIFY %s (%d/%d)" % ("OK" if all(results) else "FAILED",
                                     sum(results), len(results)))
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
