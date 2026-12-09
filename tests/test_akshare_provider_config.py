from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import requests

from cn_stock_mcp.infra.config import Settings
from cn_stock_mcp.providers.akshare_provider import AKShareProvider


_REQUESTS_SESSION_REQUEST = requests.sessions.Session.request


def test_akshare_timeout_is_injected_when_upstream_omits_timeout(monkeypatch):
    calls = []

    def fake_request(session, method, url, *args, **kwargs):
        calls.append({"method": method, "url": url, "timeout": kwargs.get("timeout")})
        return SimpleNamespace(status_code=200)

    monkeypatch.setattr(requests.sessions.Session, "request", fake_request)
    provider = AKShareProvider(settings=Settings(akshare_timeout_seconds=7))

    response = provider._call_ak_quietly(requests.get, "https://example.test")

    assert response.status_code == 200
    assert calls == [{"method": "get", "url": "https://example.test", "timeout": 7}]


def test_akshare_timeout_does_not_override_explicit_timeout(monkeypatch):
    calls = []

    def fake_request(session, method, url, *args, **kwargs):
        calls.append(kwargs.get("timeout"))
        return SimpleNamespace(status_code=200)

    monkeypatch.setattr(requests.sessions.Session, "request", fake_request)
    provider = AKShareProvider(settings=Settings(akshare_timeout_seconds=7))

    provider._call_ak_quietly(requests.get, "https://example.test", timeout=3)

    assert calls == [3]


def test_akshare_proxy_settings_are_injected(monkeypatch):
    calls = []

    def fake_request(session, method, url, *args, **kwargs):
        calls.append(kwargs.get("proxies"))
        return SimpleNamespace(status_code=200)

    monkeypatch.setattr(requests.sessions.Session, "request", fake_request)
    provider = AKShareProvider(
        settings=Settings(
            akshare_timeout_seconds=7,
            provider_proxy_url="http://proxy.example:8080",
            provider_trust_env=False,
        )
    )

    provider._call_ak_quietly(requests.get, "https://example.test")

    assert calls == [{"http": "http://proxy.example:8080", "https": "http://proxy.example:8080"}]


def test_akshare_proxy_policy_applies_at_adapter_and_not_outside_its_thread(monkeypatch):
    from cn_stock_mcp.providers import akshare_provider

    # Earlier tests can install the wrapper over a Session.request double.
    monkeypatch.setattr(akshare_provider, "_original_session_request", _REQUESTS_SESSION_REQUEST)
    monkeypatch.setattr(requests.sessions.Session, "request", _REQUESTS_SESSION_REQUEST)
    for name in ("http_proxy", "https_proxy", "all_proxy", "no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    ambient_http = "http://ambient-http.invalid:8080"
    ambient_https = "http://ambient-https.invalid:8080"
    ambient_all = "http://ambient-all.invalid:8080"
    monkeypatch.setenv("HTTP_PROXY", ambient_http)
    monkeypatch.setenv("HTTPS_PROXY", ambient_https)
    monkeypatch.setenv("ALL_PROXY", ambient_all)
    start = "http://fixture.invalid/start"
    final = "https://fixture.invalid/final"
    outside = "https://unrelated.invalid/final"
    traces = []

    def capture(self, request, **kwargs):
        proxy = requests.utils.select_proxy(request.url, kwargs.get("proxies")) or None
        traces.append((request.url, proxy, kwargs.get("timeout")))
        response = requests.Response()
        response.url = request.url
        response.request = request
        response._content = b"synthetic"
        response._content_consumed = True
        response.status_code = 302 if request.url == start else 200
        if request.url == start:
            response.headers["Location"] = final
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", capture)
    direct = AKShareProvider(settings=Settings(
        akshare_timeout_seconds=7, provider_trust_env=False, provider_proxy_url="",
    ))
    entered, resume = Event(), Event()

    def scoped_fetch():
        entered.set()
        assert resume.wait(5)
        return requests.get(start)

    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(direct._call_ak_quietly, scoped_fetch)
        try:
            assert entered.wait(5)
            assert requests.get(outside).status_code == 200
        finally:
            resume.set()
        assert task.result(timeout=5).status_code == 200

    assert traces == [(outside, ambient_https, None), (start, None, 7), (final, None, 7)]
    assert requests.get(outside).status_code == 200
    assert traces[-1] == (outside, ambient_https, None)

    explicit_fetch = "http://per-fetch.invalid:8080"
    assert direct._call_ak_quietly(
        requests.get, start, proxies={"http": explicit_fetch, "https": explicit_fetch}, timeout=3,
    ).status_code == 200
    assert traces[-2:] == [(start, explicit_fetch, 3), (final, explicit_fetch, 3)]

    app_proxy = "http://configured.invalid:8080"
    configured = AKShareProvider(settings=Settings(
        akshare_timeout_seconds=7, provider_trust_env=False, provider_proxy_url=app_proxy,
    ))
    assert configured._call_ak_quietly(requests.get, start).status_code == 200
    assert traces[-2:] == [(start, app_proxy, 7), (final, app_proxy, 7)]

    trusted = AKShareProvider(settings=Settings(
        akshare_timeout_seconds=7, provider_trust_env=True, provider_proxy_url="",
    ))
    assert trusted._call_ak_quietly(requests.get, start).status_code == 200
    assert traces[-2:] == [(start, ambient_http, 7), (final, ambient_https, 7)]
    monkeypatch.setenv("NO_PROXY", "fixture.invalid")
    assert trusted._call_ak_quietly(requests.get, start).status_code == 200
    assert traces[-2:] == [(start, None, 7), (final, None, 7)]
