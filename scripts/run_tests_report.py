"""Execute pytest and persist the real measured test summary to docs/test_summary.json."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    start = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-v"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    elapsed = round(time.perf_counter() - start, 3)

    combined = f"{proc.stdout}\n{proc.stderr}"
    print(combined)

    passed_match = re.search(r"(\d+)\s+passed", combined)
    failed_match = re.search(r"(\d+)\s+failed", combined)
    error_match = re.search(r"(\d+)\s+error", combined)
    skipped_match = re.search(r"(\d+)\s+skipped", combined)

    passed = int(passed_match.group(1)) if passed_match else 0
    failed = int(failed_match.group(1)) if failed_match else 0
    errors = int(error_match.group(1)) if error_match else 0
    skipped = int(skipped_match.group(1)) if skipped_match else 0
    total = passed + failed + errors + skipped

    summary = {
        "status": "passed" if proc.returncode == 0 else "failed",
        "exit_code": proc.returncode,
        "passed": passed,
        "failed": failed + errors,
        "skipped": skipped,
        "total": total,
        "duration_sec": elapsed,
        "executed_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "command": "python -m pytest -v",
    }

    docs_dir = PROJECT_ROOT / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / "test_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n",
        encoding="utf-8",
    )
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
