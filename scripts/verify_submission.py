"""Automated repository readiness and submission verification script.

Note: Passing this script verifies local structural completeness, pinned dependencies,
and test execution; it does NOT guarantee acceptance by external evaluators.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

REQUIRED_FILES = [
    "README.md",
    "SUBMISSION.md",
    "Dockerfile",
    "docker-compose.yml",
    "Makefile",
    "requirements.txt",
    "requirements-dev.txt",
    "pyproject.toml",
    ".env.example",
    ".gitignore",
    "src/__init__.py",
    "src/app.py",
    "backend/app/main.py",
    "backend/app/engine/pricing.py",
    "backend/app/engine/cashflow.py",
    "backend/app/engine/day_count.py",
    "backend/app/engine/accrued_interest.py",
    "backend/app/engine/yield_solver.py",
    "backend/app/engine/duration.py",
    "backend/app/engine/convexity.py",
    "backend/app/engine/sensitivity.py",
    "backend/app/demand/elasticity.py",
    "backend/app/market/csv_import.py",
    "frontend/package.json",
    "frontend/package-lock.json",
    "data/sample_bonds.csv",
    "data/sample_market_yields.csv",
    "docs/architecture.md",
    "docs/financial_conventions.md",
    "docs/api.md",
    "docs/benchmark_methodology.md",
    "benchmarks/latest.json",
]


def check_pinned_python_requirements() -> list[str]:
    issues: list[str] = []
    for req_name in ("requirements.txt", "requirements-dev.txt"):
        req_path = PROJECT_ROOT / req_name
        if not req_path.exists():
            issues.append(f"{req_name} is missing")
            continue
        for idx, line in enumerate(req_path.read_text(encoding="utf-8").splitlines(), start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("-r "):
                continue
            if "==" not in stripped or any(op in stripped for op in (">=", "<=", "~=", "!=", ">", "<", "*")):
                issues.append(f"{req_name} line {idx} is not strictly pinned with ==: '{stripped}'")
    return issues


def check_pinned_frontend_dependencies() -> list[str]:
    issues: list[str] = []
    pkg_path = PROJECT_ROOT / "frontend" / "package.json"
    if not pkg_path.exists():
        return ["frontend/package.json is missing"]
    pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
    for section in ("dependencies", "devDependencies"):
        for name, ver in pkg.get(section, {}).items():
            if any(ch in ver for ch in ("^", "~", "*", ">", "<", "x", "latest")):
                issues.append(f"frontend/package.json {section}.{name} uses non-pinned range '{ver}'")
    return issues


def check_submission_word_count() -> list[str]:
    sub_path = PROJECT_ROOT / "SUBMISSION.md"
    if not sub_path.exists():
        return ["SUBMISSION.md is missing"]
    text = sub_path.read_text(encoding="utf-8")
    words = re.findall(r"\S+", text)
    count = len(words)
    if count >= 800:
        return [f"SUBMISSION.md must be strictly under 800 words (got {count} words)"]
    issues: list[str] = []
    for heading in (
        "## 1.",
        "## 2.",
        "## 3.",
        "## 4.",
        "## 5.",
        "## 6.",
        "## 7.",
        "## 8.",
    ):
        if heading not in text:
            issues.append(f"SUBMISSION.md missing required section '{heading}'")
    print(f"[OK] SUBMISSION.md word count: {count} / <800")
    return issues


def check_readme_commands() -> list[str]:
    readme = PROJECT_ROOT / "README.md"
    if not readme.exists():
        return ["README.md is missing"]
    content = readme.read_text(encoding="utf-8")
    for expected in ("make install", "make run", "make test", "docker compose"):
        if expected not in content:
            return [f"README.md is missing documented command '{expected}'"]
    return []


def check_no_core_todo_placeholders() -> list[str]:
    issues: list[str] = []
    scan_dirs = [PROJECT_ROOT / "backend" / "app", PROJECT_ROOT / "frontend" / "src"]
    for root_dir in scan_dirs:
        if not root_dir.exists():
            continue
        for file_path in root_dir.rglob("*"):
            if file_path.suffix not in {".py", ".ts", ".tsx"}:
                continue
            text = file_path.read_text(encoding="utf-8")
            if re.search(r"\b(TODO|FIXME|NotImplementedError)\b", text):
                issues.append(f"Placeholder marker found in {file_path.relative_to(PROJECT_ROOT)}")
    return issues


def main() -> int:
    failures: list[str] = []

    for rel in REQUIRED_FILES:
        if not (PROJECT_ROOT / rel).exists():
            failures.append(f"Missing required file: {rel}")

    failures.extend(check_pinned_python_requirements())
    failures.extend(check_pinned_frontend_dependencies())
    failures.extend(check_submission_word_count())
    failures.extend(check_readme_commands())
    failures.extend(check_no_core_todo_placeholders())

    print("Running pytest test suite...")
    test_proc = subprocess.run(
        [sys.executable, "-m", "pytest"],
        cwd=str(PROJECT_ROOT),
        check=False,
    )
    if test_proc.returncode != 0:
        failures.append(f"pytest failed with exit code {test_proc.returncode}")

    if failures:
        print("\nVerification FAILED:")
        for item in failures:
            print(f"  - {item}")
        return 1

    print(
        "\nVerification PASSED: all required files, pinned dependencies, word count limits, "
        "placeholder checks, and pytest checks succeeded. (Note: this script checks local readiness "
        "and does not guarantee automated evaluator acceptance.)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
