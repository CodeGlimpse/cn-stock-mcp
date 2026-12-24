import json

import pytest

from scripts.verify_audit_coverage import main, verify_coverage


def row(name, version):
    return {"name": name, "version": version, "vulns": []}


def fixture(tmp_path, pins="Example_Pkg==1.2\nsetuptools==84.1.0\n", rows=None):
    constraints = tmp_path / "constraints.txt"
    constraints.write_text(pins, encoding="utf-8")
    report = tmp_path / "report.json"
    if rows is None:
        rows = [row("example-pkg", "1.2"), row("Setuptools", "84.1.0")]
    report.write_text(json.dumps({"dependencies": rows, "fixes": []}), encoding="utf-8")
    return constraints, report


def test_exact_coverage_accepts_normalized_names(tmp_path):
    constraints, report = fixture(tmp_path)
    result = verify_coverage(constraints, report, audit_exit_code=0)
    assert result["exact_pins_covered"] == 2
    assert result["reported_vulnerabilities"] == 0
    assert len(result["constraints_sha256"]) == len(result["report_sha256"]) == 64


@pytest.mark.parametrize(
    ("rows", "error"),
    [
        ([row("example-pkg", "1.2")], "missing=.*setuptools"),
        ([row("example-pkg", "1.2"), row("setuptools", "84.0.0")], "wrong_version=.*setuptools"),
        ([row("example-pkg", "1.2"), row("setuptools", "84.1.0"), row("wheel", "1")], "extra=.*wheel"),
        ([row("example-pkg", "1.2"), row("Example_Pkg", "1.2"), row("setuptools", "84.1.0")], "duplicate audited"),
        ([row("example-pkg", "1.2"), {"name": "setuptools", "skip_reason": "not found"}], "audit skipped"),
        ([row("example-pkg", "1.2"), {"name": "setuptools", "version": "84.1.0"}], "vulnerability list"),
        ([row("example-pkg", "1.2"), {"name": "setuptools", "version": "84.1.0", "vulns": [{"id": "GHSA-test"}]}], "reported vulnerabilities"),
        ([row("example-pkg", "1.2"), {"name": "setuptools", "version": "84.1.0", "vulns": None}], "vulnerability list"),
        ([row("example-pkg", "1.2"), {"name": "setuptools", "version": None, "vulns": []}], "missing audited version"),
        ([row("example-pkg", "1.2"), {"name": "setuptools ", "version": "84.1.0", "vulns": []}], "package name"),
        ([], "missing="),
        ([None], "invalid dependency record"),
    ],
)
def test_rejects_incomplete_or_nonpassing_reports(tmp_path, rows, error):
    constraints, report = fixture(tmp_path, rows=rows)
    with pytest.raises(ValueError, match=error):
        verify_coverage(constraints, report, audit_exit_code=0)


@pytest.mark.parametrize("pins", ["", "example-pkg>=1\n", "example_pkg==1\nexample-pkg==1\n", "example-pkg==1.*\n"])
def test_rejects_invalid_constraints(tmp_path, pins):
    constraints, report = fixture(tmp_path, pins=pins)
    with pytest.raises(ValueError):
        verify_coverage(constraints, report, audit_exit_code=0)


@pytest.mark.parametrize("raw", ["not JSON", "[]", "{}", '{"dependencies": {}}', '{"dependencies":[],"dependencies":[]}'])
def test_rejects_invalid_report_json(tmp_path, raw):
    constraints, report = fixture(tmp_path)
    report.write_text(raw, encoding="utf-8")
    with pytest.raises(ValueError):
        verify_coverage(constraints, report, audit_exit_code=0)


def test_nonzero_audit_exit_prevents_pass_even_with_valid_report(tmp_path):
    constraints, report = fixture(tmp_path)
    assert main([str(constraints), str(report), "--audit-exit-code", "1"]) == 1
    assert main([str(constraints), str(report), "--audit-exit-code", "0"]) == 0
