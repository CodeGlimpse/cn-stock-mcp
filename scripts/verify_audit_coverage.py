"""Check that a literal pip-audit JSON report covers every exact constraint.

This does not query an advisory database, authenticate a report, or replace
dependency-resolution, installed-runtime, or release acceptance checks.
Run from a source checkout with python -m scripts.verify_audit_coverage.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re

from scripts.verify_runtime_constraints import _canonical_name, _read_pins

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


def _unique_object(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key in audit report")
        result[key] = value
    return result


def verify_coverage(constraints: Path, report: Path, *, audit_exit_code: int) -> dict:
    if audit_exit_code != 0:
        raise ValueError("pip-audit did not exit successfully")
    pins = _read_pins(constraints)
    if not pins:
        raise ValueError("constraint file is empty")
    raw = report.read_bytes()
    parsed = json.loads(raw, object_pairs_hook=_unique_object)
    if not isinstance(parsed, dict) or not isinstance(parsed.get("dependencies"), list):
        raise ValueError("expected pip-audit JSON dependencies array")
    seen = {}
    for row in parsed["dependencies"]:
        if not isinstance(row, dict):
            raise ValueError("invalid dependency record")
        name, version = row.get("name"), row.get("version")
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            raise ValueError("invalid audited package name")
        # pip-audit emits skip_reason for dependencies not actually audited.
        if "skip_reason" in row:
            raise ValueError(f"audit skipped {_canonical_name(name)}")
        if not isinstance(version, str) or not version:
            raise ValueError(f"missing audited version for {_canonical_name(name)}")
        key = _canonical_name(name)
        if key in seen:
            raise ValueError(f"duplicate audited package: {key}")
        if not isinstance(row.get("vulns"), list):
            raise ValueError(f"missing or invalid vulnerability list for {key}")
        if row["vulns"]:
            raise ValueError(f"reported vulnerabilities for {key}")
        seen[key] = version

    missing = sorted(pins.keys() - seen.keys())
    extra = sorted(seen.keys() - pins.keys())
    mismatched = sorted(key for key in pins.keys() & seen.keys() if pins[key] != seen[key])
    if missing or extra or mismatched:
        raise ValueError(f"audit coverage differs: missing={missing}; extra={extra}; wrong_version={mismatched}")
    return {
        "exact_pins_covered": len(pins),
        "reported_vulnerabilities": 0,
        "constraints_sha256": hashlib.sha256(constraints.read_bytes()).hexdigest(),
        "report_sha256": hashlib.sha256(raw).hexdigest(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("constraints", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--audit-exit-code", type=int, required=True)
    args = parser.parse_args(argv)
    try:
        result = verify_coverage(args.constraints, args.report, audit_exit_code=args.audit_exit_code)
    except (OSError, ValueError) as error:
        print(f"Audit coverage failed: {error}")
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
