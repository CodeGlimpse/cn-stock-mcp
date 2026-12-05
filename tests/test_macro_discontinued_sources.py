from types import SimpleNamespace

import pandas as pd
import pytest

from cn_stock_mcp.app.usecases.macro_indicator import MacroIndicatorUseCase
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.server.schemas import MacroIndicatorRequest


@pytest.fixture
def usecase():
    uc = MacroIndicatorUseCase()
    calls = []

    def get_raw(func):
        calls.append(func)
        if func == "macro_usa_cpi_yoy":
            return pd.DataFrame([{"发布日期": "2026-11-12", "现值": 0.0}])
        return pd.DataFrame([{"日期": "2025-09-09", "今值": 2.0}])

    uc.router = SimpleNamespace(get_provider=lambda name: SimpleNamespace(get_macro_raw=get_raw))
    return uc, calls


def test_retired_single_does_not_fetch_stale_history(usecase):
    uc, calls = usecase
    with pytest.raises(ProviderError) as exc:
        uc.execute(MacroIndicatorRequest(indicator="cpi", region="cn", provider="akshare", include=["history", "latest"]))
    assert exc.value.code == "PROVIDER_DISCONTINUED"
    assert not exc.value.retryable
    assert calls == []


def test_overview_preserves_supported_results_and_marks_retired_sources(usecase):
    uc, calls = usecase
    result = uc.execute(MacroIndicatorRequest(indicator="cpi", region="usa", include=["overview"]))
    assert result["overview"]["cpi"]["actual"] == 0.0
    assert "non_farm" not in result["overview"]
    assert result["unavailable"]["non_farm"]["error_code"] == "PROVIDER_DISCONTINUED"
    assert calls == ["macro_usa_cpi_yoy"]


def test_all_retired_overview_does_not_resolve_provider(usecase):
    uc, calls = usecase

    def unexpected(name):
        pytest.fail(f"looked up {name} for a preset with no surviving feeds")

    uc.router = SimpleNamespace(get_provider=unexpected)
    result = uc.execute(MacroIndicatorRequest(indicator="cpi", region="euro", include=["overview"]))
    assert set(result["overview"]) == {"_errors"}
    assert set(result["unavailable"]) == {"cpi", "pmi", "rate"}
    assert calls == []
