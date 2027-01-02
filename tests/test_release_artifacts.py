import hashlib
from urllib.error import HTTPError, URLError

import pytest

from scripts.verify_release_artifacts import _read_metadata, compare_releases, local_manifest


VERSION = "0.2.3"
WHEEL = f"cn_stock_mcp-{VERSION}-py3-none-any.whl"
SDIST = f"cn_stock_mcp-{VERSION}.tar.gz"


@pytest.fixture
def release_files(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    files = {WHEEL: dist / WHEEL, SDIST: dist / SDIST}
    files.update({name: tmp_path / name for name in ("constraints-windows-py313.txt", "sbom.json")})
    for name, path in files.items():
        path.write_bytes(f"test release file: {name}".encode())
    checksums = "".join(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {name}\n" for name, path in files.items())
    (tmp_path / "sha256sums.txt").write_text(checksums, encoding="utf-8")
    return tmp_path, local_manifest(VERSION, tmp_path)


def _remote(manifest):
    pypi = {
        "info": {"version": VERSION},
        "urls": [
            {"filename": name, "digests": {"sha256": manifest[name]}, "yanked": False}
            for name in (WHEEL, SDIST)
        ],
    }
    github = {
        "tag_name": f"v{VERSION}", "draft": False,
        "assets": [{"name": name, "digest": f"sha256:{digest}"} for name, digest in manifest.items()],
    }
    return pypi, github


def test_first_release_reports_only_missing_files(release_files):
    _root, manifest = release_files
    result = compare_releases(manifest, VERSION, None, None)
    assert result["github_release_exists"] is False
    assert set(result["pypi_missing_files"]) == {WHEEL, SDIST}
    assert set(result["github_missing_files"]) == set(manifest)


def test_identical_release_can_be_rechecked_without_upload(release_files):
    _root, manifest = release_files
    result = compare_releases(manifest, VERSION, *_remote(manifest), require_complete=True)
    assert result["github_release_exists"] is True
    assert result["pypi_missing_files"] == result["github_missing_files"] == []


@pytest.mark.parametrize("source", ["PyPI", "GitHub"])
def test_rerun_rejects_same_filename_with_different_bytes(release_files, source):
    _root, manifest = release_files
    pypi, github = _remote(manifest)
    if source == "PyPI":
        pypi["urls"][0]["digests"]["sha256"] = "0" * 64
    else:
        github["assets"][0]["digest"] = "sha256:" + "0" * 64
    with pytest.raises(ValueError, match=f"{source} already contains different bytes"):
        compare_releases(manifest, VERSION, pypi, github)


def test_interrupted_upload_may_add_missing_files_but_is_not_complete(release_files):
    _root, manifest = release_files
    pypi, github = _remote(manifest)
    github["assets"] = [item for item in github["assets"] if item["name"] != "sbom.json"]
    result = compare_releases(manifest, VERSION, pypi, github)
    assert result["github_missing_files"] == ["sbom.json"]
    with pytest.raises(ValueError, match="GitHub release is incomplete"):
        compare_releases(manifest, VERSION, pypi, github, require_complete=True)


def test_absent_release_is_not_a_successful_post_publish_check(release_files):
    with pytest.raises(ValueError, match="release is incomplete"):
        compare_releases(release_files[1], VERSION, None, None, require_complete=True)


def test_missing_remote_digest_requires_verification(release_files):
    _root, manifest = release_files
    pypi, github = _remote(manifest)
    github["assets"][0]["digest"] = None
    with pytest.raises(ValueError, match="no usable SHA256"):
        compare_releases(manifest, VERSION, pypi, github)


def test_local_modified_artifact_is_rejected(release_files):
    root, _manifest = release_files
    (root / "dist" / WHEEL).write_bytes(b"changed after checksumming")
    with pytest.raises(ValueError, match="checksum manifest does not match"):
        local_manifest(VERSION, root)


def test_stale_distribution_is_rejected(release_files):
    root, _manifest = release_files
    (root / "dist" / "old-version.whl").write_bytes(b"old")
    with pytest.raises(ValueError, match="exactly the wheel and sdist"):
        local_manifest(VERSION, root)


@pytest.mark.parametrize("code", [401, 403, 429, 500])
def test_api_errors_are_not_treated_as_an_absent_release(monkeypatch, code):
    def fail(*args, **kwargs):
        raise HTTPError("https://example.test", code, "error", {}, None)
    monkeypatch.setattr("scripts.verify_release_artifacts._open_metadata", fail)
    with pytest.raises(ValueError, match=f"HTTP {code}"):
        _read_metadata("https://api.github.com/repos/example/project/releases/tags/v0.2.3", "GitHub")


def test_only_404_is_treated_as_an_absent_release(monkeypatch):
    def fail(*args, **kwargs):
        raise HTTPError("https://example.test", 404, "not found", {}, None)
    monkeypatch.setattr("scripts.verify_release_artifacts._open_metadata", fail)
    assert _read_metadata("https://api.github.com/repos/example/project/releases/tags/v0.2.3", "GitHub") is None


def test_network_failure_is_not_an_absent_release(monkeypatch):
    def fail(*args, **kwargs):
        raise URLError("offline")
    monkeypatch.setattr("scripts.verify_release_artifacts._open_metadata", fail)
    with pytest.raises(ValueError, match="could not be verified"):
        _read_metadata("https://api.github.com/repos/example/project/releases/tags/v0.2.3", "GitHub")


@pytest.fixture
def synthetic_metadata_transport(monkeypatch):
    """Exercise real urllib redirect handling while preventing any network access."""
    import io
    import json
    from email.message import Message
    import urllib.request
    from urllib.response import addinfourl
    from scripts import verify_release_artifacts as verifier

    def configure(responses):
        observations = []
        pending = list(responses)

        def handle(request):
            observations.append((request.full_url, bool(request.get_header("Authorization"))))
            assert pending, "unexpected metadata request"
            status, body = pending.pop(0)
            headers = Message()
            if status == 302:
                headers["Location"] = body
                payload = b""
            else:
                headers["Content-Type"] = "application/json"
                payload = json.dumps(body).encode("utf-8")
            response = addinfourl(io.BytesIO(payload), headers, request.full_url, status)
            response.msg = "synthetic response"
            return response

        class SyntheticHTTPS(urllib.request.HTTPSHandler):
            def https_open(self, request):
                return handle(request)

        class SyntheticHTTP(urllib.request.HTTPHandler):
            def http_open(self, request):
                return handle(request)

        def opener(*handlers):
            return urllib.request.build_opener(*handlers, SyntheticHTTPS(), SyntheticHTTP())

        monkeypatch.setattr(urllib.request, "_opener", opener())
        # The candidate uses an explicit opener; the baseline uses urlopen.
        monkeypatch.setattr(verifier, "build_opener", opener, raising=False)
        return observations

    return configure


GITHUB_METADATA = "https://api.github.com/repos/example/project/releases/tags/v0.2.3"
SYNTHETIC_HEADER = {"Authorization": "Bearer synthetic-release-fixture"}


@pytest.mark.parametrize("target", [
    "https://metadata.invalid/release",
    "http://api.github.com/repositories/123/releases/tags/v0.2.3",
    "https://api.github.com:444/repositories/123/releases/tags/v0.2.3",
    "https://api.github.com@metadata.invalid/release",
])
def test_release_metadata_refuses_redirect_outside_the_approved_https_origin(
    synthetic_metadata_transport, target,
):
    observed = synthetic_metadata_transport([(302, target), (200, {"fixture": True})])
    error = None
    try:
        _read_metadata(GITHUB_METADATA, "GitHub", SYNTHETIC_HEADER)
    except ValueError as exc:
        error = exc
    # No second request must be attempted; the opaque bearer fixture stays on
    # the agreed API origin. We record only the presence, not the header value.
    assert observed == [(GITHUB_METADATA, True)]
    assert error is not None and "approved HTTPS origin" in str(error)
    assert "synthetic-release-fixture" not in str(error)


def test_release_metadata_rejects_an_unapproved_initial_origin(synthetic_metadata_transport):
    observed = synthetic_metadata_transport([(200, {"fixture": True})])
    with pytest.raises(ValueError, match="approved HTTPS origin"):
        _read_metadata("https://metadata.invalid/release", "GitHub", SYNTHETIC_HEADER)
    assert observed == []


def test_release_metadata_never_sends_github_bearer_to_pypi(synthetic_metadata_transport):
    observed = synthetic_metadata_transport([(200, {"fixture": True})])
    with pytest.raises(ValueError, match="Authorization.*GitHub"):
        _read_metadata("https://pypi.org/pypi/cn-stock-mcp/0.2.3/json", "PyPI", SYNTHETIC_HEADER)
    assert observed == []


@pytest.mark.parametrize("location", [
    "https://api.github.com/repositories/123/releases/tags/v0.2.3",
    "/repositories/123/releases/tags/v0.2.3",
])
def test_release_metadata_allows_same_origin_redirect(synthetic_metadata_transport, location):
    target = "https://api.github.com/repositories/123/releases/tags/v0.2.3"
    observed = synthetic_metadata_transport([(302, location), (200, {"fixture": True})])
    assert _read_metadata(GITHUB_METADATA, "GitHub", SYNTHETIC_HEADER) == {"fixture": True}
    assert observed == [(GITHUB_METADATA, True), (target, True)]


def test_release_cli_blocks_cross_origin_github_redirect_without_token_or_url_disclosure(
    release_files, synthetic_metadata_transport, monkeypatch, capsys,
):
    from scripts import verify_release_artifacts as verifier

    root, manifest = release_files
    pypi, _github = _remote(manifest)
    foreign = "https://metadata.invalid/fixture"
    observed = synthetic_metadata_transport([(200, pypi), (302, foreign)])
    monkeypatch.setenv("GH_TOKEN", "synthetic-release-fixture")
    monkeypatch.setattr("sys.argv", [
        "verify_release_artifacts.py", "--version", VERSION, "--root", str(root),
        "--repository", "example/project", "--require-complete",
    ])
    assert verifier.main() == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "approved HTTPS origin" in captured.err
    assert "synthetic-release-fixture" not in captured.err and foreign not in captured.err
    assert observed == [
        (f"https://pypi.org/pypi/cn-stock-mcp/{VERSION}/json", False),
        (GITHUB_METADATA, True),
    ]


def test_public_pypi_metadata_cannot_redirect_to_a_different_origin(synthetic_metadata_transport):
    source = f"https://pypi.org/pypi/cn-stock-mcp/{VERSION}/json"
    observed = synthetic_metadata_transport([(302, "https://metadata.invalid/release")])
    with pytest.raises(ValueError, match="approved HTTPS origin"):
        _read_metadata(source, "PyPI")
    assert observed == [(source, False)]


@pytest.mark.parametrize("require_complete", [False, True])
@pytest.mark.parametrize("artifact_index", [0, 1])
def test_yanked_pypi_artifact_is_not_a_usable_release(release_files, require_complete, artifact_index):
    _root, manifest = release_files
    pypi, github = _remote(manifest)
    pypi["urls"][artifact_index]["yanked"] = True
    with pytest.raises(ValueError, match=r"PyPI contains a yanked file"):
        compare_releases(manifest, VERSION, pypi, github, require_complete=require_complete)


def test_yanked_pypi_artifact_fails_release_cli_without_a_success_manifest(release_files, monkeypatch, capsys):
    from scripts import verify_release_artifacts as verifier

    root, manifest = release_files
    pypi, github = _remote(manifest)
    pypi["urls"][0]["yanked"] = True

    def metadata(url, source, headers=None):
        return {"PyPI": pypi, "GitHub": github}[source]

    monkeypatch.setattr(verifier, "_read_metadata", metadata)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.setattr("sys.argv", [
        "verify_release_artifacts.py", "--version", VERSION, "--root", str(root),
        "--repository", "example/project", "--require-complete",
    ])
    assert verifier.main() == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "PyPI contains a yanked file" in captured.err
    assert WHEEL in captured.err
