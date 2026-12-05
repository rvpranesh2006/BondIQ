"""Automated checks enforcing Task 7 submission compliance rules."""

from __future__ import annotations

import json
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_required_repository_layout_exists() -> None:
    """Required top-level directories and files must be present."""
    required = [
        "README.md",
        "SUBMISSION.md",
        "Dockerfile",
        "docker-compose.yml",
        "requirements.txt",
        "requirements-dev.txt",
        "frontend/package.json",
        "frontend/package-lock.json",
        "src/__init__.py",
        "src/app.py",
        ".github/workflows/ci.yml",
        "tests/invariants/test_financial_invariants.py",
        "tests/unit/test_quantlib_crosscheck.py",
        "benchmarks/latest.json",
    ]
    missing = [rel for rel in required if not (PROJECT_ROOT / rel).exists()]
    assert not missing, f"Missing required submission artifacts: {missing}"


def test_dependencies_are_strictly_exact_pinned() -> None:
    """Every Python and frontend dependency must be exact-pinned without floating ranges."""
    for req_name in ("requirements.txt", "requirements-dev.txt"):
        lines = (PROJECT_ROOT / req_name).read_text(encoding="utf-8").splitlines()
        for raw in lines:
            line = raw.strip()
            if not line or line.startswith("#") or line.startswith("-r "):
                continue
            assert "==" in line, f"{req_name} dependency is not == pinned: {line}"
            assert not any(op in line for op in (">=", "<=", "~=", "!=", "*", "<", ">")), (
                f"{req_name} dependency uses forbidden version range: {line}"
            )

    pkg = json.loads((PROJECT_ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    for section in ("dependencies", "devDependencies"):
        for pkg_name, ver in pkg.get(section, {}).items():
            assert not any(ch in ver for ch in ("^", "~", "*", ">", "<", "x", "latest")), (
                f"frontend/package.json {section}.{pkg_name} must be exact-pinned, got '{ver}'"
            )


def test_submission_md_under_800_words_and_has_8_sections() -> None:
    """SUBMISSION.md must remain strictly under 800 words and include all 8 sections."""
    content = (PROJECT_ROOT / "SUBMISSION.md").read_text(encoding="utf-8")
    words = re.findall(r"\S+", content)
    assert len(words) < 800, f"SUBMISSION.md must be strictly under 800 words, found {len(words)}"

    required_sections = [
        "## 1. Problem Definition",
        "## 2. Solution Approach with Use Case",
        "## 3. User Interface Design",
        "## 4. System Architecture & Technical Approach",
        "## 5. Invariants, Concurrency & Edge Conditions",
        "## 6. Empirical Benchmarks & Performance Metrics",
        "## 7. Trade-Off Analysis & Scalability Limits",
        "## 8. AI Assistance Audit Log",
    ]
    for heading in required_sections:
        assert heading in content, f"Missing section heading in SUBMISSION.md: {heading}"
    sec8_tail = content.split("## 8. AI Assistance Audit Log", 1)[1].strip()
    assert "**TODO:**" not in sec8_tail and len(sec8_tail) >= 80, (
        "Section 8 AI Assistance Audit Log must document real AI tools and observed bug/fix details"
    )
