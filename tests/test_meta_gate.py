"""Self-tests for scripts/check_project_meta.py (the deliverable gate).

The gate is itself a deliverable: if it silently stops rejecting drift, every
other invariant becomes decorative.  Each case builds a small ISOLATED copy of
the repository's text tree, mutates exactly one fact, and asserts the gate
exits non-zero with a diagnosable message -- no traceback, no side effects on
the real tree.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

NEEDED = [
    "scripts/check_project_meta.py",
    "scripts/verify_deliverables.py",
    "pyproject.toml",
    "requirements.txt",
    "requirements-dev.txt",
    "requirements-gate.txt",
    ".github/workflows/ci.yml",
    "tests/test_quality_rounds.py",
    "tests/test_meta_gate.py",
    "src/voxscribe/__init__.py",
]


def make_tree(dest, mutate=None):
    dest = Path(dest)
    for md in sorted([*ROOT.glob("*.md"), *(ROOT / "docs").glob("*.md")]):
        rel = md.relative_to(ROOT)
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(md, dest / rel)
    for rel in NEEDED:
        src = ROOT / rel
        if src.is_file():
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest / rel)
    if mutate is not None:
        mutate(dest)
    return dest


def run_gate(tree, *args, extra_env=None):
    e = dict(os.environ)
    if extra_env:
        e.update(extra_env)
    return subprocess.run(
        [sys.executable, str(Path(tree) / "scripts" / "check_project_meta.py"), *args],
        cwd=str(tree), env=e, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=120)


def fails(tree, needle, *args, extra_env=None):
    p = run_gate(tree, *args, extra_env=extra_env)
    out = p.stdout + p.stderr
    assert p.returncode != 0, "gate accepted a tampered tree: " + out[-500:]
    assert needle.lower() in out.lower(), "no diagnosable message: " + out[-500:]
    assert "Traceback" not in out, "gate crashed instead of reporting: " + out[-500:]
    return out


def test_gate_passes_on_clean_tree():
    with tempfile.TemporaryDirectory() as d:
        p = run_gate(make_tree(d))
        assert p.returncode == 0, (p.stdout + p.stderr)[-800:]
        assert "META OK" in p.stdout


def test_broken_link_is_detected():
    def mutate(t):
        p = t / "README.md"
        p.write_text(p.read_text(encoding="utf-8").replace(
            "](docs/ASSESSMENT.md)", "](docs/NO_SUCH_ASSESSMENT.md)", 1),
            encoding="utf-8")

    with tempfile.TemporaryDirectory() as d:
        fails(make_tree(d, mutate), "broken link")


def test_missing_pyyaml_is_reported():
    def mutate(t):
        (t / "yaml.py").write_text(
            "raise ImportError('simulated missing PyYAML')\n", encoding="utf-8")

    with tempfile.TemporaryDirectory() as d:
        fails(make_tree(d, mutate), "PyYAML", extra_env={"PYTHONPATH": d})


def test_malformed_contract_is_reported():
    def mutate(t):
        (t / "tests" / "test_quality_rounds.py").write_text(
            "CHECKS = {\n", encoding="utf-8")

    with tempfile.TemporaryDirectory() as d:
        fails(make_tree(d, mutate), "cannot parse tests/test_quality_rounds.py")


def test_malformed_toml_is_reported():
    def mutate(t):
        (t / "pyproject.toml").write_text("[project\n", encoding="utf-8")

    with tempfile.TemporaryDirectory() as d:
        fails(make_tree(d, mutate), "cannot parse pyproject.toml")


def test_malformed_yaml_is_reported():
    def mutate(t):
        (t / ".github" / "workflows" / "ci.yml").write_text(
            "jobs: [\n", encoding="utf-8")

    with tempfile.TemporaryDirectory() as d:
        fails(make_tree(d, mutate), "cannot parse .github/workflows/ci.yml")


def test_missing_round_field_is_detected():
    def mutate(t):
        p = t / "docs" / "DELIVERABLE_REFINEMENT.md"
        s = p.read_text(encoding="utf-8")
        assert "- **改进理由**：" in s
        p.write_text(s.replace("- **改进理由**：", "- **理由**：", 1),
                     encoding="utf-8")

    with tempfile.TemporaryDirectory() as d:
        fails(make_tree(d, mutate), "missing field")


def test_frozen_derived_claim_is_detected():
    def mutate(t):
        p = t / "docs" / "ASSESSMENT.md"
        s = p.read_text(encoding="utf-8")
        assert "上表所列交付物" in s
        p.write_text(s.replace("上表所列交付物", "全部 8 份交付物", 1),
                     encoding="utf-8")

    with tempfile.TemporaryDirectory() as d:
        fails(make_tree(d, mutate), "frozen derived claim")


def test_ci_drift_is_detected():
    def mutate(t):
        p = t / ".github" / "workflows" / "ci.yml"
        p.write_text(p.read_text(encoding="utf-8").replace(
            "--select E9,F63,F7,F82", "--select E9", 1), encoding="utf-8")

    with tempfile.TemporaryDirectory() as d:
        fails(make_tree(d, mutate), "CI missing fatal ruff rules")


def test_json_summary_is_parseable():
    with tempfile.TemporaryDirectory() as d:
        p = run_gate(make_tree(d), "--json")
        assert p.returncode == 0, (p.stdout + p.stderr)[-600:]
        line = next(ln for ln in p.stdout.splitlines() if ln.startswith("{"))
        facts = json.loads(line)
        for key in ("report_rounds", "contract_count"):
            assert key in facts, key
        assert facts["report_rounds"] == facts["contract_count"]


def test_forged_evidence_is_detected():
    import re
    def mutate(t):
        p = t / "docs" / "DELIVERABLE_REFINEMENT.md"
        body = p.read_text(encoding="utf-8")
        m = re.search(r"sha256=[0-9a-f]{12}", body)
        assert m, "no evidence fingerprint to mutate"
        body = body.replace(m.group(0), "sha256=ZZZZZZZZZZZZ", 1)
        p.write_text(body, encoding="utf-8")

    with tempfile.TemporaryDirectory() as d:
        fails(make_tree(d, mutate), "malformed sha256 evidence")


def test_audit_note_drift_is_detected():
    import re
    def mutate(t):
        p = t / "docs" / "DELIVERABLE_REFINEMENT.md"
        body = p.read_text(encoding="utf-8")
        sec, rest = body.split("## 审计说明", 1)
        head, tail = rest.split("## 终审结果", 1)
        ids = re.findall(r"D\d+、", head)
        assert ids, "no audit ids to mutate"
        head = head.replace(ids[0], "", 1)
        p.write_text(sec + "## 审计说明" + head + "## 终审结果" + tail,
                     encoding="utf-8")

    with tempfile.TemporaryDirectory() as d:
        fails(make_tree(d, mutate), "audit note round set drift")


def test_evidence_removal_is_detected():
    import re
    def mutate(t):
        p = t / "docs" / "DELIVERABLE_REFINEMENT.md"
        body = p.read_text(encoding="utf-8")
        # Strip a fingerprint from an actual self-check line (not a prose
        # mention of "sha256=" in a changes/reason field).
        m = re.search(r"(\*\*改动后自检\*\*：OK · )sha256=[0-9a-f]{12}", body)
        assert m, "no self-check fingerprint to strip"
        body = body.replace(m.group(0), m.group(1) + "NO_EVIDENCE", 1)
        p.write_text(body, encoding="utf-8")

    with tempfile.TemporaryDirectory() as d:
        fails(make_tree(d, mutate), "audit note round set drift")



def test_verifier_doctor_contract_is_enforced():
    def mutate(t):
        p = t / "scripts" / "verify_deliverables.py"
        s = p.read_text(encoding="utf-8")
        assert '"--doctor"' in s
        p.write_text(s.replace('"--doctor"', '"--doctxr"', 1),
                     encoding="utf-8")

    with tempfile.TemporaryDirectory() as d:
        fails(make_tree(d, mutate), "--doctor dependency preflight")



def test_duplicate_readme_heading_is_detected():
    def mutate(t):
        p = t / "README.md"
        s = p.read_text(encoding="utf-8")
        h = "## 独立验证交付物"
        assert h in s
        p.write_text(s.replace(h, h + "\n\n" + h, 1), encoding="utf-8")

    with tempfile.TemporaryDirectory() as d:
        fails(make_tree(d, mutate), "duplicate section titles")



def test_verifier_json_is_parseable():
    with tempfile.TemporaryDirectory() as d:
        p = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "verify_deliverables.py"),
             "--fast", "--json"], cwd=str(ROOT),
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=180)
        assert p.returncode == 0, (p.stdout + p.stderr)[-500:]
        line = next(ln for ln in p.stdout.splitlines() if ln.startswith("{"))
        facts = json.loads(line)
        for key in ("all_ok", "results", "workspace"):
            assert key in facts, facts



def test_doctor_deep_probe_is_enforced():
    def mutate(t):
        p = t / "scripts" / "verify_deliverables.py"
        s = p.read_text(encoding="utf-8")
        assert "importlib.import_module" in s
        p.write_text(s.replace("importlib.import_module",
                               "importlib.util.find_spec", 1),
                     encoding="utf-8")

    with tempfile.TemporaryDirectory() as d:
        fails(make_tree(d, mutate), "doctor probe is not a real import")



def test_ci_doctor_scope_is_enforced():
    def mutate(t):
        p = t / ".github" / "workflows" / "ci.yml"
        s = p.read_text(encoding="utf-8")
        assert "--doctor --scope fast" in s
        p.write_text(s.replace("--doctor --scope fast", "--doctor", 1),
                     encoding="utf-8")

    with tempfile.TemporaryDirectory() as d:
        fails(make_tree(d, mutate), "CI doctor scope mismatches gate deps")



def test_verifier_env_snapshot_is_enforced():
    def mutate(t):
        p = t / "scripts" / "verify_deliverables.py"
        s = p.read_text(encoding="utf-8")
        assert '"doctor": doctor(' in s
        p.write_text(s.replace('"doctor": doctor(', '"env": doctor(', 1),
                     encoding="utf-8")

    with tempfile.TemporaryDirectory() as d:
        fails(make_tree(d, mutate), "verifier JSON lost environment snapshot")


# --- CASES ---
