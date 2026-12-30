"""Validate that the assessment deliverables stay mutually consistent.

Run by CI ("Deliverable consistency gate") and locally before publishing.
Exits non-zero with a list of every drift found, not just the first one.
"""
from __future__ import annotations

import ast
import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
errors: list[str] = []


def check(condition: bool, message: str) -> None:
    if not condition:
        errors.append(message)


_CACHE: dict[str, str] = {}


def text(rel: str) -> str:
    """Read a tracked text file once, reporting a missing/damaged file as a
    gate failure instead of an unhandled traceback."""
    if rel in _CACHE:
        return _CACHE[rel]
    try:
        value = (ROOT / rel).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        errors.append("cannot read %s: %s" % (rel, exc))
        value = ""
    _CACHE[rel] = value
    return value


# 1. Every repository-relative link in every Markdown file must resolve.
#    Handles ../, ./, #anchors and non-docs targets (scripts, LICENSE, ...).
readme = text("README.md")
markdown_files = sorted([*ROOT.glob("*.md"), *(ROOT / "docs").glob("*.md")])
for md in markdown_files:
    body = text(str(md.relative_to(ROOT)).replace("\\", "/"))
    for target in re.findall(r"\[[^\]]*\]\(([^)]+)\)", body):
        u = target.strip()
        if u.startswith(("http://", "https://", "mailto:", "#")):
            continue
        path_part = u.split("#", 1)[0].strip()
        if not path_part:
            continue
        check((md.parent / path_part).resolve().is_file(),
              "broken link in %s -> %s" % (md.name, u))

# 2. Assessment: six dimensions, navigation alignment, no stale numbers.
a = text("docs/ASSESSMENT.md")
for heading in ("架构设计", "代码质量", "性能", "安全性", "可维护性", "可扩展性"):
    check(heading in a, "ASSESSMENT missing dimension: " + heading)
check("## 阅读导航" in a, "ASSESSMENT missing reading navigation")
if "## 阅读导航" in a:
    nav = a.split("## 阅读导航", 1)[1].split("\n---", 1)[0]
    headings = set(re.findall(r"^## (.+)$", a, re.M))
    for title in re.findall(r"\[([^\]]+)\]\(#[^)]*\)", nav):
        check(title in headings, "nav entry without heading: " + title)
for stale in ("119 个真实缺陷", "119 条新契约测试", "119 次原子修改",
              "121 条纯逻辑契约", "188 + 121 = 309"):
    check(stale not in a, "stale figure in ASSESSMENT: " + stale)

# 3. Iteration report: derive the round range from the report itself.
#    No hardcoded round count anywhere in this gate.
report = text("docs/ITERATION_REPORT_83_205.md")
round_ids = [int(n) for n in re.findall(r"^### 第 (\d+) 轮", report, re.M)]
check(bool(round_ids), "iteration report has no round headings")
FIRST_ROUND, LAST_ROUND = min(round_ids or [0]), max(round_ids or [0])
EXPECTED_ROUNDS = LAST_ROUND - FIRST_ROUND + 1
check(len(round_ids) == EXPECTED_ROUNDS,
      "iteration report round count %d != %d" % (len(round_ids), EXPECTED_ROUNDS))
check(sorted(round_ids) == list(range(FIRST_ROUND, LAST_ROUND + 1)),
      "iteration report round ids are not contiguous")
if "## 阅读导航" in report:
    nav = report.split("## 阅读导航", 1)[1].split("\n---", 1)[0]
    for rid in range(FIRST_ROUND, LAST_ROUND + 1):
        check(("第 %d 轮" % rid) in report, "round missing from report: %d" % rid)

# 4. Generated contracts must cover exactly the same round range.
contracts = None
try:
    tree = ast.parse(text("tests/test_quality_rounds.py"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                getattr(t, "id", None) == "CHECKS" for t in node.targets):
            contracts = ast.literal_eval(node.value)
except (SyntaxError, ValueError, TypeError) as exc:
    errors.append("cannot parse tests/test_quality_rounds.py: %s" % exc)
check(contracts is not None and len(contracts) == EXPECTED_ROUNDS,
      "contract count %d != %d" % (len(contracts or {}), EXPECTED_ROUNDS))
check(contracts is not None
      and sorted(contracts) == list(range(FIRST_ROUND, LAST_ROUND + 1)),
      "contract ids do not match the report round range")

# 5. pyproject [project.optional-dependencies].dev is the single source of
#    truth for requirements-dev.txt (comments and -r lines excluded).
try:
    meta = tomllib.loads(text("pyproject.toml"))
except tomllib.TOMLDecodeError as exc:
    errors.append("cannot parse pyproject.toml: %s" % exc)
    meta = {}
project_meta = meta.get("project") or {}
build_meta = meta.get("build-system") or {}
dev = set((project_meta.get("optional-dependencies") or {}).get("dev") or [])
req = {line.strip() for line in text("requirements-dev.txt").splitlines()
       if line.strip() and not line.strip().startswith(("#", "-r"))}
check(dev == req, "dev extra drift: only-in-pyproject=%s only-in-req=%s"
      % (sorted(dev - req), sorted(req - dev)))
# Version is owned by the package, not by a literal in this gate.
pkg_version = re.search(r'^__version__\s*=\s*"([^"]+)"',
                        text("src/voxscribe/__init__.py"), re.M)
check(pkg_version is not None, "src/voxscribe/__init__.py has no __version__")
VERSION = pkg_version.group(1) if pkg_version else None
check(project_meta.get("version") == VERSION,
      "pyproject version %s != package __version__ %s"
      % (project_meta.get("version"), VERSION))
check(build_meta.get("requires") == ["setuptools>=77"],
      "build-system does not require PEP 639 capable setuptools")

# 6. CI: real fatal-rule gate, no --exit-zero, workflow parses as YAML.
ci = text(".github/workflows/ci.yml")
check("test_quality_rounds.py" in ci, "CI lost the contract tests")
check("--exit-zero" not in ci, "CI ruff gate is a no-op (--exit-zero)")
check("--select E9,F63,F7,F82" in ci, "CI missing fatal ruff rules")
# Once the gate step is wired in, make sure it actually invokes this script.
if "Deliverable consistency gate" in ci:
    check("check_project_meta.py" in ci, "CI gate does not run this script")
# PyYAML is a declared dev dependency.  A silent fallback would turn this
# gate into a string search and hide real workflow breakage.
try:
    import yaml
except ImportError as exc:                 # pragma: no cover - env-dependent
    errors.append("PyYAML is required by this gate "
                  "(install -r requirements-dev.txt): %s" % exc)
    yaml = None
data = None
if yaml is not None:
    try:
        data = yaml.safe_load(ci)
    except yaml.YAMLError as exc:
        errors.append("cannot parse .github/workflows/ci.yml: %s" % exc)
if not isinstance(data, dict):
    data = {}
# YAML 1.1 parses the bare key `on:` as boolean True; accept both forms.
triggers = data.get("on", data.get(True))
check(triggers is not None, "CI has no `on` trigger")
check(data.get("env", {}).get("QT_QPA_PLATFORM") == "offscreen",
      "CI missing offscreen Qt platform")
jobs = data.get("jobs") or {}
check(bool(jobs), "CI defines no jobs")
for job_name, job in jobs.items():
    check(isinstance(job, dict) and bool(job.get("steps")),
          "CI job %s has no steps" % job_name)
    needs = job.get("needs") if isinstance(job, dict) else None
    if needs:
        for dep in ([needs] if isinstance(needs, str) else needs):
            check(dep in jobs, "CI job %s needs unknown job %s" % (job_name, dep))
    for step in (job.get("steps", []) if isinstance(job, dict) else []):
        if isinstance(step, dict) and "uses" not in step:
            check(bool(step.get("name")) and bool(step.get("run")),
                  "CI job %s has a step without name/run" % job_name)

# 7. The refinement record is a deliverable too: complete, linked, clean.
record = text("docs/DELIVERABLE_REFINEMENT.md")
record_rounds = re.findall(r"^### D(\d+) —", record, re.M)
check(bool(record_rounds), "refinement record has no round headings")
check(sorted(int(x) for x in record_rounds)
      == list(range(1, len(record_rounds) + 1)),
      "refinement record round ids are not contiguous")
check("回滚 0 轮" in record, "refinement record still reports rollbacks")
check("docs/DELIVERABLE_REFINEMENT.md" in readme,
      "README does not link the refinement record")

# 8. Windows batch comments: `::` is a comment only at line start.
for md in markdown_files:
    body = text(str(md.relative_to(ROOT)).replace("\\", "/"))
    for block in re.findall(r"```(?:bat|cmd)\n(.*?)```", body, re.S):
        for line in block.splitlines():
            check(" :: " not in line,
                  "inline :: comment in %s batch block: %s"
                  % (md.name, line.strip()))

# 9. A generated record must not carry hand-appended duplicate sections.
titles = re.findall(r"^#{2,3} (.+)$", record, re.M)
check(len(titles) == len(set(titles)),
      "refinement record has duplicate section titles: %s"
      % sorted({t for t in titles if titles.count(t) > 1}))

# 10. The qualitative improvement summary must be generator-owned too.
check("### 整体提升要点" in record,
      "refinement record lost its qualitative improvement summary")
if "### 整体提升要点" in record:
    summary = record.split("### 整体提升要点", 1)[1].split("\n## ", 1)[0]
    for dim in ("正确性", "完整性", "可读性", "性能", "边界情况", "一致性"):
        check(dim in summary, "improvement summary missing dimension: " + dim)

# 11. Every refinement round must carry all four required fields.
for rid in record_rounds:
    block = record.split("### D%s —" % rid, 1)[1].split("\n### D", 1)[0]
    for field in ("本轮优化目标", "具体改动内容", "改进理由", "改动后自检"):
        check(("**%s**" % field) in block,
              "refinement round D%s missing field: %s" % (rid, field))

# 12. Derived facts must not be frozen as literal numbers in the docs.
#     A wave that changes round counts must edit the prose OR remove the
#     number, never silently leave a stale figure behind.
FROZEN = re.compile(
    r"轮次标题数\s*=\s*\d+|\d+\s*个 Python 版本|"
    r"全部\s*\d+\s*份交付物|\d+\s*项终审回归")
for _rel, _body in (("docs/ASSESSMENT.md", a),
                    ("docs/ITERATION_REPORT_83_205.md", report)):
    for _m in FROZEN.finditer(_body):
        check(False, "frozen derived claim in %s: %s (use --summary)"
              % (_rel, _m.group(0)))
deliverable_rows = [
    ln for ln in a.split("## 交付物清单与验证状态", 1)[1]
    .split("\n---", 1)[0].splitlines() if ln.startswith("| `")]
check(len(deliverable_rows) >= 8, "deliverable inventory is incomplete")

# 12a. The fail-fast job must not pull the whole ASR runtime stack.
gate_reqs = {ln.strip() for ln in text("requirements-gate.txt").splitlines()
             if ln.strip() and not ln.strip().startswith("#")}
check(bool(gate_reqs), "requirements-gate.txt is empty")
check(gate_reqs <= dev, "gate deps not declared in dev extra: %s"
      % sorted(gate_reqs - dev))
check(len(gate_reqs) < len(dev),
      "gate deps are not a strict subset of dev extra")
check("-r requirements-gate.txt" in ci,
      "CI gate job does not use the minimal gate deps")

# 12b. The fast contract shutter must not be executed twice per leg.
check(ci.count("pytest tests/test_quality_rounds.py") == 1,
      "CI executes contract tests more than once")
check("--ignore=tests/test_quality_rounds.py" in ci,
      "CI full regression does not skip the already-run contract module")

# 12c. CI must print derived facts, not just a bare OK.
check("--summary" in ci, "CI gate does not print derived facts")
ci_matrix = []
for _job in jobs.values():
    if isinstance(_job, dict):
        _m = ((_job.get("strategy") or {}).get("matrix") or {}).get(
            "python-version")
        if _m:
            ci_matrix = _m
check(bool(ci_matrix), "CI matrix has no python-version")

# 12d. A failing matrix leg must not hide its siblings' evidence.
check(((jobs.get("unit-tests") or {}).get("strategy") or {}).get(
    "fail-fast") is False,
      "CI matrix must not cancel sibling legs on the first failure")

# 12e. CI must execute every command in the canonical verifier.
_vcmds: list[str] = []
try:
    _vtree = ast.parse(text("scripts/verify_deliverables.py"))
    for _n in _vtree.body:
        if isinstance(_n, ast.Assign) and any(
                getattr(t, "id", None) == "COMMANDS" for t in _n.targets):
            _vcmds = ast.literal_eval(_n.value)
except (SyntaxError, ValueError, TypeError) as exc:
    errors.append("cannot parse scripts/verify_deliverables.py: %s" % exc)
check(len(_vcmds) >= 5, "verify_deliverables.py has no canonical command list")
for _c in _vcmds:
    check(_c in ci, "CI is missing canonical verification command: %s" % _c)
try:
    _vtree2 = ast.parse(text("scripts/verify_deliverables.py"))
    _argv_len = None
    for _n in _vtree2.body:
        if isinstance(_n, ast.Assign) and any(
                getattr(_t, "id", None) == "ARGV" for _t in _n.targets):
            # Count list elements structurally: entries contain sys.executable
            # (an Attribute node), so literal_eval cannot evaluate the list.
            if isinstance(_n.value, (ast.List, ast.Tuple)):
                _argv_len = len(_n.value.elts)
except SyntaxError as exc:
    errors.append("cannot parse ARGV in verify_deliverables.py: %s" % exc)
check(_argv_len == len(_vcmds),
      "verify ARGV/COMMANDS length mismatch: %s vs %s" % (_argv_len, len(_vcmds)))

# 14. Generated terminal results must not freeze a passing test count.
_terminal = record.split("## 终审结果", 1)[1].split("\n## ", 1)[0]
for _m in re.finditer(r"\b\d+ passed\b|\b\d+ OK / \d+ failed\b", _terminal):
    check(False, "frozen test result in terminal table: %s" % _m.group(0))
check("退出码 0" in _terminal, "terminal table lost its exit-code criterion")

# 15. README must index every shipped script and requirements file.
for _f in sorted((ROOT / "scripts").glob("*.py")):
    check(_f.name in readme, "README omits scripts/%s" % _f.name)
for _f in sorted(ROOT.glob("requirements*.txt")):
    check(_f.name in readme, "README omits %s" % _f.name)

# 16. Every path in the generated improvement table must exist.
_tbl = record.split("## 最终版本相对初始版本的整体提升", 1)[1].split(
    "\n### ", 1)[0]
for _rel in re.findall(r"^\| `([^`]+)` \|", _tbl, re.M):
    if _rel == "iteration_runner.py":
        continue  # external generator, intentionally outside this repository
    check((ROOT / _rel).is_file(),
          "improvement table lists missing file: " + _rel)

# 16. Self-check lines must be evidence-backed, never bare assertions.
_self_lines = [ln for ln in record.splitlines() if "**改动后自检**" in ln]
check(bool(_self_lines), "refinement record has no self-check lines")
check(not any("（目标达成）" in ln for ln in _self_lines),
      "refinement record still uses bare 'target reached' self-checks")
for _ln in _self_lines:
    if "sha256=" in _ln:
        check(bool(re.search(r"sha256=[0-9a-f]{12}\b", _ln)),
              "malformed sha256 evidence in self-check: %s" % _ln[:80])

# 17. Audit note must list exactly the rounds lacking evidence.
if "## 审计说明" in record:
    _audit = record.split("## 审计说明", 1)[1].split("\n## ", 1)[0]
    _listed = {int(n) for n in re.findall(r"D(\d+)", _audit)}
    _record_rounds = {int(n) for n in record_rounds}
    _ev_rounds = set()
    _record_body = record.split("## 逐轮记录", 1)[1].split("## 按维度索引", 1)[0]
    for _rid in _record_rounds:
        _blk = _record_body.split("### D%02d " % _rid, 1)
        if len(_blk) > 1:
            _self = [ln for ln in _blk[1].split("### D", 1)[0].splitlines()
                     if "**改动后自检**" in ln]
            if any("sha256=" in ln for ln in _self):
                _ev_rounds.add(_rid)
    check(_listed == (_record_rounds - _ev_rounds),
          "audit note round set drift: listed=%s no-evidence=%s"
          % (sorted(_listed), sorted(_record_rounds - _ev_rounds)))

# 18. The verifier must expose a machine-readable JSON interface.
_vsrc = text("scripts/verify_deliverables.py")
check('"--json"' in _vsrc, "verifier lost its --json flag")
check("all_ok" in _vsrc, "verifier JSON lost the all_ok field")

# 19. Evidence coverage is a first-class derived fact.
_evidence_rounds = sum(1 for ln in _self_lines if "sha256=" in ln)
_unverified_rounds = len(_self_lines) - _evidence_rounds

# 20. Evidence coverage must reconcile with the round count.
check(_evidence_rounds + _unverified_rounds == len(record_rounds),
      "evidence coverage does not reconcile with refinement rounds")
check(_evidence_rounds >= 1,
      "no round carries execution evidence")


# 21. The verifier must expose a dependency doctor and stamp each result with
#     the interpreter that produced it -- otherwise "FAIL" may mean "wrong
#     python", which is not a deliverable defect.
check("--doctor" in _vsrc, "verifier lost --doctor dependency preflight")
check("def doctor(" in _vsrc, "verifier lost doctor() implementation")
check('"interpreter"' in _vsrc, "verifier result lost interpreter stamp")


# 22. README section titles must be unique -- a duplicated "##" heading
#     splits one topic across two places and defeats navigation.
_rd_titles = [ln for ln in readme.splitlines() if ln.startswith("## ")]
check(len(_rd_titles) == len(set(_rd_titles)),
      "README has duplicate section titles: %s"
      % sorted({t for t in _rd_titles if _rd_titles.count(t) > 1}))


# 23. CI must run the interpreter preflight before the gates, so a missing
#     dependency is diagnosed as an environment issue, not a red build.
check("--doctor" in ci, "CI does not run the verifier dependency preflight")


# 24. The terminal table must prove the verifier's environment preflight is
#     part of the shipped contract, not a passing note.
check("验证器环境自诊断" in record,
      "terminal table lost the verifier self-diagnosis row")


# 25. doctor must truly import each module: find_spec alone is fooled by a
#     corrupt install that can be located but not imported.
check("_probe" in _vsrc, "doctor lost its real-import probe")
check("importlib.import_module" in _vsrc, "doctor probe is not a real import")
check('"broken"' in _vsrc, "doctor lost broken-install classification")


# 26. The gate job installs only ruff + PyYAML (no pytest); its doctor must
#     use the fast scope or CI goes red for an environment reason.
check("--doctor --scope fast" in ci,
      "CI doctor scope mismatches gate deps")
check("DOCTOR_SCOPE" in _vsrc, "doctor lost its scope mapping")


# 27. The verifier must publish an environment snapshot scoped to the
#     commands it ran, or all_ok loses its context.
check('"doctor": doctor(' in _vsrc,
      "verifier JSON lost environment snapshot")


# 28. The terminal table must prove the probe-depth/scope work shipped.
check("探测纵深与范围语义" in record,
      "terminal table lost the probe-depth row")

# ---- extension point ----
FACTS = {
    "package_version": VERSION,
    "report_rounds": EXPECTED_ROUNDS,
    "round_range": f"{FIRST_ROUND}-{LAST_ROUND}",
    "contract_count": len(contracts or {}),
    "refinement_rounds": len(record_rounds),
    "markdown_files_checked": len(markdown_files),
    "ci_jobs": len(jobs),
    "ci_matrix": len(ci_matrix),
    "deliverable_rows": len(deliverable_rows),
    "gate_dependencies": len(gate_reqs),
    "gate_selftests": len(re.findall(
        r"^def test_", text("tests/test_meta_gate.py"), re.M)),
    "evidence_rounds": _evidence_rounds,
    "unverified_rounds": _unverified_rounds,
    "verifier_commands": len(_vcmds),
    "verifier_has_doctor": "--doctor" in _vsrc,
}
check(FACTS["report_rounds"] == FACTS["contract_count"],
      "derived facts disagree: report rounds vs contracts")
check(FACTS["gate_selftests"] >= 8, "gate self-tests are missing or too few")
check(FACTS["gate_dependencies"] < len(dev),
      "gate dependencies are not a strict subset of the dev extra")
check(FACTS["ci_matrix"] >= 2, "CI matrix is missing")
if "--json" in sys.argv:
    print(json.dumps(FACTS, ensure_ascii=False, sort_keys=True))
elif "--summary" in sys.argv:
    for key, value in FACTS.items():
        print(f"{key}={value}")
if errors:
    print("META FAILED (%d)" % len(errors))
    for e in errors:
        print(" -", e)
    sys.exit(1)
print("META OK")
