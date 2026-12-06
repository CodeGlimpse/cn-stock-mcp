"""Run the Python verifier embedded in the shipped Windows handoff."""
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest


GUIDE = Path(__file__).parents[1] / "docs" / "AI_DEPLOY_WINDOWS.md"
DIGEST = "a" * 64


@pytest.mark.parametrize(
    "phase,record,expected,code",
    [
        ("before", None, DIGEST, 0),  # fresh venv without the project
        ("after", None, DIGEST, 1),
        ("before", '{}', DIGEST, 1),  # registry or missing-origin installation
        ("before", '{"archive_info":{"hashes":{"sha256":"other"}}}', DIGEST, 1),
        ("before", "not JSON", DIGEST, 1),
        ("before", '{"archive_info":{"hashes":{"sha256":"' + DIGEST + '"}}}', DIGEST, 0),
        ("after", '{"archive_info":{"hashes":{"sha256":"' + DIGEST + '"}}}', DIGEST, 0),
        ("before", None, "not-a-digest", 1),
    ],
)
def test_windows_wheel_origin_guard(monkeypatch, capsys, phase, record, expected, code):
    from importlib import metadata

    def distribution(name):
        assert name == "cn-stock-mcp"
        if record is None:
            raise metadata.PackageNotFoundError(name)
        return SimpleNamespace(read_text=lambda filename: record if filename == "direct_url.json" else "")

    guide = GUIDE.read_text(encoding="utf-8")
    code_text = guide.split("$checkWheelOrigin = @'\n", 1)[1].split("\n'@", 1)[0]
    monkeypatch.setattr(metadata, "distribution", distribution)
    monkeypatch.setattr(sys, "argv", ["-c", expected, phase])
    with pytest.raises(SystemExit) as exc:
        exec(compile(code_text, str(GUIDE), "exec"), {})
    assert exc.value.code == code
    assert capsys.readouterr() == ("", "")


def test_windows_handoff_checks_sha_and_origin_before_installation():
    guide = GUIDE.read_text(encoding="utf-8")
    assert (
        guide.index('throw "cn-stock-mcp wheel SHA256 mismatch"')
        < guide.index('throw "runtime dependency constraints SHA256 mismatch"')
        < guide.index("$checkWheelOrigin | & $python -I - $expected before")
        < guide.index("-m pip install -c $constraints $wheel.FullName")
        < guide.index("$checkWheelOrigin | & $python -I - $expected after")
        < guide.index("-m pip check")
    )


def test_windows_handoff_passes_ascii_guard_using_stdin():
    guide = GUIDE.read_text(encoding="utf-8")
    code_text = guide.split("$checkWheelOrigin = @'\n", 1)[1].split("\n'@", 1)[0]
    result = subprocess.run(
        [sys.executable, "-I", "-", "invalid-digest", "before"],
        input=code_text.encode("ascii"),
        capture_output=True,
        timeout=5,
    )
    assert (result.returncode, result.stdout, result.stderr) == (1, b"", b"")


def test_windows_handoff_reuses_the_chosen_launcher_in_all_steps():
    guide = GUIDE.read_text(encoding="utf-8")
    assert '$mcpExe = Join-Path $venv "Scripts\\cn-stock-mcp.exe"' in guide
    powershell = "\n".join(guide.split("```powershell")[i].split("```", 1)[0] for i in range(1, guide.count("```powershell") + 1))
    assert powershell.count("runtime\\venv") == 1
    for flag in ("--docs-path", "--init-config", "--version", "--doctor --json", "--list-tools --json"):
        assert f"& $mcpExe {flag}" in guide
    assert "& $python $verify --command $mcpExe" in guide
