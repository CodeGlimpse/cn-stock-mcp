from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from cn_stock_mcp.app.models.derivatives_data import DerivativesDataResult, FuturesHistItem, QVIXItem
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.providers.adapters.akshare_derivatives_data_adapters import (
    adapt_futures_hist_row,
    adapt_futures_spot_row,
    adapt_option_sse_row,
    adapt_option_szse_row,
    adapt_qvix_row,
    build_derivatives_summary_text,
)


_T = TypeVar("_T")
_HistoryItem = TypeVar("_HistoryItem", FuturesHistItem, QVIXItem)


def _sorted_daily_history(
    rows: list[dict], adapt: Callable[[dict], _HistoryItem | None],
) -> list[_HistoryItem]:
    observations = [item for row in rows if (item := adapt(row)) is not None]
    # ISO calendar dates sort in chronological order regardless of wire order.
    return sorted(observations, key=lambda item: item.date)


class DerivativesDataUseCase:
    def __init__(self) -> None:
        self.router = ProviderRouter()

    def execute(self, request) -> dict:
        include = request.include
        futures_symbol = request.futures_symbol
        option_exchange = request.option_exchange
        qvix_underlying = request.qvix_underlying
        history_n = request.history_n
        option_type_filter = request.option_type_filter

        provider = self.router.get_provider("akshare")

        sections: dict[str, str] = {}
        failures: list[tuple[str, ProviderError]] = []

        def load(section: str, fetch: Callable[[], list[_T]]) -> list[_T]:
            try:
                items = fetch()
            except Exception as exc:
                sections[section] = "error"
                error = ProviderError(
                    exc.code if isinstance(exc, ProviderError) else "INTERNAL_ERROR",
                    "Derivatives section could not be loaded",
                    retryable=isinstance(exc, ProviderError) and exc.retryable,
                )
                failures.append((section, error))
                return []
            sections[section] = "ok" if items else "empty"
            return items

        futures_spot = []
        futures_hist = []
        option_list = []
        qvix = []

        if "futures_spot" in include:
            futures_spot = load("futures_spot", lambda: [
                adapt_futures_spot_row(row) for row in provider.get_futures_spot()
            ])

        if "futures_hist" in include:
            futures_hist = load("futures_hist", lambda: _sorted_daily_history(
                provider.get_futures_hist(symbol=futures_symbol), adapt_futures_hist_row,
            ))

        if "option_list" in include:
            if option_exchange in ("SSE", "both"):
                option_list.extend(load("option_list.SSE", lambda: [
                    adapt_option_sse_row(row) for row in provider.get_option_list_sse()
                ]))
            if option_exchange in ("SZSE", "both"):
                option_list.extend(load("option_list.SZSE", lambda: [
                    adapt_option_szse_row(row) for row in provider.get_option_list_szse()
                ]))

            # This filter affects displayed rows, not whether an exchange responded.
            if option_type_filter in {"call", "put"}:
                option_list = [o for o in option_list if o.side == option_type_filter]

        if "qvix" in include:
            qvix = load("qvix", lambda: _sorted_daily_history(
                provider.get_qvix(underlying=qvix_underlying), adapt_qvix_row,
            ))

        if failures and len(failures) == len(sections):
            raise failures[0][1]

        # Summary evidence includes all peers on the latest dated row even
        # when history_n leaves only one of those peers in the output.
        summary = build_derivatives_summary_text(futures_spot, futures_hist, option_list, qvix)
        futures_hist = futures_hist[-history_n:]
        qvix = qvix[-history_n:]
        if failures:
            summary += "；部分请求分段不可用：" + "、".join(section for section, _ in failures)

        result = DerivativesDataResult(
            futures_spot=futures_spot,
            futures_spot_count=len(futures_spot),
            futures_hist=futures_hist,
            futures_hist_count=len(futures_hist),
            option_list=option_list,
            option_list_count=len(option_list),
            qvix=qvix,
            qvix_count=len(qvix),
            summary=summary,
        )
        return {
            **result.model_dump(),
            "section_status": sections,
            "partial_failure": bool(failures),
            "errors": [
                {
                    "section": section, "error_code": error.code,
                    "message": error.message, "retryable": error.retryable, "provider": "akshare",
                }
                for section, error in failures
            ],
        }
