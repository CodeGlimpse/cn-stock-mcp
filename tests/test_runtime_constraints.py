from pathlib import Path
from importlib import metadata
from types import SimpleNamespace

import pytest

from scripts.verify_runtime_constraints import validate, verify_installed_runtime


def test_windows_runtime_constraints_cover_direct_dependencies():
    names = validate(Path(__file__).parents[1] / "constraints-windows-py313.txt")

    assert {"akshare", "cachetools", "mcp", "pydantic-settings"}.issubset(names)


def test_runtime_constraints_reject_unpinned_or_duplicate_entries(tmp_path: Path):
    path = tmp_path / "constraints.txt"
    path.write_text(
        "\n".join(
            [
                "akshare==1.0",
                "akshare==1.1",
                "cachetools>=5",
            ]
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="duplicate constraint|expected an unconditional exact"):
        validate(path)


def _runtime_fixture(tmp_path, pins, packages, requirements='"root[cli]>=1"', installed_project=("1", ())):
    project = tmp_path / "pyproject.toml"
    project.write_text(f'[project]\nname = "fixture-project"\nversion = "1"\ndependencies = [{requirements}]\n', encoding="utf-8")
    constraints = tmp_path / "constraints.txt"
    constraints.write_text("\n".join(pins), encoding="utf-8")

    def lookup(name):
        if name == "fixture-project" and installed_project is not None:
            version, requires = installed_project
            return SimpleNamespace(version=version, requires=requires)
        if name not in packages:
            raise metadata.PackageNotFoundError(name)
        version, requires = packages[name]
        return SimpleNamespace(version=version, requires=requires)

    return constraints, project, lookup


def test_runtime_check_finds_unpinned_transitive_dependency(tmp_path):
    constraints, project, lookup = _runtime_fixture(
        tmp_path,
        ["root==1", "curl-cffi==1"],
        {"root": ("1", ["curl_cffi>=1"]), "curl-cffi": ("1", ["cffi>=2"]), "cffi": ("2.1.1", [])},
    )
    with pytest.raises(ValueError, match="unconstrained runtime dependency: cffi"):
        verify_installed_runtime(constraints, project, distribution=lookup)


def test_runtime_check_traverses_extras_markers_and_cycles(tmp_path):
    constraints, project, lookup = _runtime_fixture(
        tmp_path,
        ["root==1", "cli-addon==2", "windows-addon==3"],
        {
            "root": ("1", ['cli-addon>=2; extra == "cli"', 'unix-addon; sys_platform == "linux"']),
            "cli-addon": ("2", ['windows-addon; sys_platform == "win32"', "root[cli]>=1"]),
            "windows-addon": ("3", []),
        },
    )
    assert verify_installed_runtime(
        constraints, project, distribution=lookup, environment={"sys_platform": "win32"}
    ) == ["cli-addon", "root", "windows-addon"]


def test_runtime_check_revisits_dependency_when_new_extra_is_requested(tmp_path):
    constraints, project, lookup = _runtime_fixture(
        tmp_path,
        ["root==1", "feature==1", "addon==1"],
        {
            "root": ("1", ["feature", "feature[optional]"]),
            "feature": ("1", ['addon; extra == "optional"']),
            "addon": ("1", []),
        },
    )
    assert verify_installed_runtime(constraints, project, distribution=lookup) == ["addon", "feature", "root"]


@pytest.mark.parametrize(
    ("pins", "packages", "error"),
    [
        (["root==1", "addon==2"], {"root": ("1", ["addon>=1"]), "addon": ("1", [])}, "differs from pinned"),
        (["root==1", "addon==1"], {"root": ("1", ["addon>=2"]), "addon": ("1", [])}, "does not satisfy"),
        (["root==1", "addon==1"], {"root": ("1", ["addon>=1"])}, "not installed: addon"),
    ],
)
def test_runtime_check_rejects_inconsistent_installed_environment(tmp_path, pins, packages, error):
    constraints, project, lookup = _runtime_fixture(tmp_path, pins, packages)
    with pytest.raises(ValueError, match=error):
        verify_installed_runtime(constraints, project, distribution=lookup)


def test_direct_dependency_check_reads_project_declarations(tmp_path):
    constraints, project, _lookup = _runtime_fixture(tmp_path, ["old==1"], {}, requirements='"new-package>=1"')
    with pytest.raises(ValueError, match="missing direct runtime dependency: new-package"):
        validate(constraints, project)

@pytest.mark.parametrize("version", [
    "1.0;sys_platform=='linux'",
    "1.0,!=1.1",
    "1.0.*",
    "=1.0",
    "1.0garbage",
    "1.0+",
])
def test_preinstall_rejects_versions_that_are_not_unconditional_exact_pins(tmp_path, version):
    constraints, project, _ = _runtime_fixture(tmp_path, ["root==" + version], {}, requirements='"root>=1"')
    with pytest.raises(ValueError, match="expected an unconditional exact name==version pin"):
        validate(constraints, project)


@pytest.mark.parametrize("version", [
    "1", "2.9.0.post0", "3.0rc2", "1!2.3.4a2.post3.dev4+build.5",
])
def test_preinstall_accepts_standard_version_segments(tmp_path, version):
    constraints, project, _ = _runtime_fixture(tmp_path, ["root==" + version], {}, requirements='"root>=1"')
    assert validate(constraints, project) == ["root"]


def test_preinstall_cli_rejects_conditional_pin_without_site_packages(tmp_path):
    import subprocess
    import sys

    constraints, project, _ = _runtime_fixture(
        tmp_path, ["root==1.0;sys_platform=='linux'"], {}, requirements='"root>=1"'
    )
    script = Path(__file__).parents[1] / "scripts" / "verify_runtime_constraints.py"
    result = subprocess.run(
        [sys.executable, "-I", "-S", str(script), str(constraints), "--project", str(project)],
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 1
    assert not result.stdout
    assert "expected an unconditional exact name==version pin" in result.stderr
    assert "Traceback" not in result.stderr

@pytest.mark.parametrize(("pin", "installed", "passes"), [
    ("1.0", "1.0+vendor.1", False),
    ("1.0+vendor.1", "1.0", False),
    ("1.0+vendor.1", "1.0+vendor.2", False),
    ("1.0+vendor.1", "1.0+Vendor-01", True),
    ("1.0", "1.0.0", True),
])
def test_runtime_lock_compares_full_normalized_version_identity(tmp_path, pin, installed, passes):
    constraints, project, lookup = _runtime_fixture(
        tmp_path, ["root==" + pin], {"root": (installed, [])}, requirements='"root>=1"'
    )
    if passes:
        assert verify_installed_runtime(constraints, project, distribution=lookup) == ["root"]
    else:
        with pytest.raises(ValueError, match="differs from pinned"):
            verify_installed_runtime(constraints, project, distribution=lookup)


def test_installed_verifier_cli_rejects_local_rebuild_for_public_pin(tmp_path):
    import os
    import subprocess
    import sys

    constraints, project, _ = _runtime_fixture(
        tmp_path, ["root==1.0"], {}, requirements='"root>=1"'
    )
    project_info = tmp_path / "fixture_project-1.dist-info"
    project_info.mkdir()
    (project_info / "METADATA").write_text(
        "Metadata-Version: 2.4\nName: fixture-project\nVersion: 1\n", encoding="utf-8"
    )
    installed = tmp_path / "root-1.0+vendor.1.dist-info"
    installed.mkdir()
    (installed / "METADATA").write_text(
        "Metadata-Version: 2.4\nName: root\nVersion: 1.0+vendor.1\n", encoding="utf-8"
    )
    script = Path(__file__).parents[1] / "scripts" / "verify_runtime_constraints.py"
    result = subprocess.run(
        [sys.executable, str(script), str(constraints), "--project", str(project), "--installed"],
        env={**os.environ, "PYTHONPATH": str(tmp_path)}, capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 1
    assert not result.stdout
    assert "installed root==1.0+vendor.1 differs from pinned 1.0" in result.stderr


@pytest.mark.parametrize(
    ("installed_project", "error"),
    [
        (None, "runtime project is not installed: fixture-project"),
        (("2", ()), "installed runtime project fixture-project==2 does not match expected 1"),
        (("1+vendor.1", ()), r"fixture-project==1\+vendor\.1 does not match expected 1"),
        (("1.0", ("unexpected-extra",)), "runtime dependency is not installed: unexpected-extra"),
    ],
)
def test_runtime_check_verifies_project_itself_and_its_metadata(tmp_path, installed_project, error):
    constraints, project, lookup = _runtime_fixture(
        tmp_path, ["root==1"], {"root": ("1", [])}, installed_project=installed_project,
    )
    with pytest.raises(ValueError, match=error):
        verify_installed_runtime(constraints, project, distribution=lookup)
