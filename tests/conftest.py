"""Local transport fixtures for both supported AKShare parser generations."""
from types import SimpleNamespace

import pytest


@pytest.fixture
def akshare_fixture_http(monkeypatch):
    def patch(module, **methods):
        # Recent AKShare uses its internal HTTP wrapper. The release pin still
        # uses requests. Replace only the specific SDK module's transport.
        transport = "http" if hasattr(module, "http") else "requests"
        monkeypatch.setattr(module, transport, SimpleNamespace(**methods))

    return patch


@pytest.fixture
def akshare_fixture_csv(monkeypatch, akshare_fixture_http):
    def patch(module, get_buffer):
        if hasattr(module, "http"):
            akshare_fixture_http(module, get_buffer=get_buffer)
            return

        # The legacy CSV path passes a URL directly to pandas. Keep the real
        # parser but hand it the same bytes as the modern wrapper receives.
        pandas = module.pd

        class LocalCsvReader:
            def __getattr__(self, name):
                return getattr(pandas, name)

            def read_csv(self, url, *args, **kwargs):
                return pandas.read_csv(get_buffer(url), *args, **kwargs)

        monkeypatch.setattr(module, "pd", LocalCsvReader())

    return patch
