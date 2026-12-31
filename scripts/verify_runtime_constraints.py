"""Validate the versioned Windows runtime constraints file.

The default check uses only the standard library and can run before install.
Use --installed inside the customer runtime to check the complete dependency
graph, including extras, platform markers, missing pins and installed versions.
"""

from __future__ import annotations

import argparse
from collections import deque
from importlib import metadata
import re
import sys
import tomllib
from pathlib import Path
from typing import Callable


# The lock file uses a single normalized PEP 440 version per line, not
# a PEP 508 requirement (which can contain multiple specifiers or markers).
_VERSION = r"(?:[0-9]+!)?[0-9]+(?:\.[0-9]+)*(?:(?:a|b|rc)[0-9]+)?(?:\.post[0-9]+)?(?:\.dev[0-9]+)?(?:\+[a-z0-9]+(?:\.[a-z0-9]+)*)?"
_PINNED = re.compile(rf"([A-Za-z0-9](?:[A-Za-z0-9_.-]*[A-Za-z0-9])?)==({_VERSION})")
_PROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def _canonical_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _project_table(project_path: Path) -> dict:
    manifest = tomllib.loads(project_path.read_text(encoding="utf-8"))
    project = manifest.get("project")
    if not isinstance(project, dict):
        raise ValueError("missing project manifest table")
    return project


def _read_pins(path: Path) -> dict[str, str]:
    if not path.is_file():
        raise ValueError(f"constraints file not found: {path}")

    versions: dict[str, str] = {}
    errors: list[str] = []
    for number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = _PINNED.fullmatch(line)
        if not match:
            errors.append(f"line {number}: expected an unconditional exact name==version pin")
            continue
        name, version = match.groups()
        key = _canonical_name(name)
        if key in versions:
            errors.append(f"line {number}: duplicate constraint for {name}")
        versions[key] = version

    if errors:
        raise ValueError("; ".join(errors))
    return versions


def validate(path: Path, project_path: Path = _PROJECT) -> list[str]:
    versions = _read_pins(path)
    required = set()
    for requirement in _project_table(project_path).get("dependencies", []):
        match = re.match(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)", requirement.strip())
        if not match:
            raise ValueError("invalid project dependency declaration")
        required.add(_canonical_name(match.group(1)))
    missing = sorted(required - versions.keys())
    if missing:
        raise ValueError("; ".join(f"missing direct runtime dependency: {name}" for name in missing))
    return sorted(versions)


def verify_installed_runtime(
    path: Path,
    project_path: Path = _PROJECT,
    *,
    distribution: Callable = metadata.distribution,
    environment: dict[str, str] | None = None,
) -> list[str]:
    # packaging is a declared runtime dependency. Import it here so the
    # pre-install syntax check still requires only the standard library.
    from packaging.markers import default_environment
    from packaging.requirements import Requirement
    from packaging.version import Version

    validate(path, project_path)
    pins = _read_pins(path)
    project = _project_table(project_path)
    declared_name, declared_version = project.get("name"), project.get("version")
    if not isinstance(declared_name, str) or not declared_name or not isinstance(declared_version, str):
        raise ValueError("installed verification requires a project name and version in the manifest")
    project_name = _canonical_name(declared_name)
    expected_version = Version(declared_version)
    try:
        installed_project = distribution(project_name)
    except metadata.PackageNotFoundError:
        raise ValueError(f"runtime project is not installed: {project_name}") from None
    installed_version = Version(installed_project.version)
    if installed_version != expected_version:
        raise ValueError(
            f"installed runtime project {project_name}=={installed_version} does not match expected {expected_version}"
        )

    marker_environment = default_environment()
    marker_environment.update(environment or {})
    queue = deque()
    sources = (
        ("project manifest", project.get("dependencies", [])),
        (f"installed {project_name}", installed_project.requires or []),
    )
    for source, rules in sources:
        for raw in rules:
            requirement = Requirement(raw)
            if not requirement.marker or requirement.marker.evaluate(dict(marker_environment, extra="")):
                queue.append((requirement, source))

    installed = {}
    expanded_extras: dict[str, set[str]] = {}
    errors: set[str] = set()
    while queue:
        requirement, parent = queue.popleft()
        name = _canonical_name(requirement.name)
        if name not in installed:
            try:
                installed[name] = distribution(name)
            except metadata.PackageNotFoundError:
                errors.add(f"runtime dependency is not installed: {name} (required by {parent})")
                continue
        current = installed[name]
        if name not in pins:
            errors.add(f"unconstrained runtime dependency: {name} (required by {parent})")
        # Requirement matching ignores a candidate's local build label for a public pin.
        # Installed evidence instead compares normalized version identities.
        elif Version(current.version) != Version(pins[name]):
            errors.add(f"installed {name}=={current.version} differs from pinned {pins[name]}")
        if requirement.url or not requirement.specifier.contains(current.version, prereleases=True):
            errors.add(f"installed {name}=={current.version} does not satisfy dependency from {parent}")

        extras = expanded_extras.get(name)
        requested_extras = set(requirement.extras)
        if extras is not None and requested_extras <= extras:
            continue
        extras = (extras or set()) | requested_extras
        expanded_extras[name] = extras
        for raw in current.requires or []:
            child = Requirement(raw)
            if child.marker and not any(
                child.marker.evaluate(dict(marker_environment, extra=extra))
                for extra in extras | {""}
            ):
                continue
            queue.append((child, name))

    if errors:
        raise ValueError("; ".join(sorted(errors)))
    return sorted(installed)


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Windows runtime constraints")
    parser.add_argument("path", nargs="?", default="constraints-windows-py313.txt")
    parser.add_argument("--project", type=Path, default=_PROJECT)
    parser.add_argument("--installed", action="store_true", help="Inspect this interpreter's runtime dependency graph")
    args = parser.parse_args()
    try:
        names = validate(Path(args.path), args.project)
        installed = verify_installed_runtime(Path(args.path), args.project) if args.installed else None
    except (OSError, ValueError) as error:
        print(f"runtime constraints check failed: {error}", file=sys.stderr)
        return 1
    print(f"valid runtime constraints: {len(names)} pinned packages")
    if installed is not None:
        print(f"verified installed runtime: {len(installed)} dependencies, no missing pins or version conflicts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
