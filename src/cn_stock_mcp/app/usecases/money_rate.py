from __future__ import annotations

from datetime import date, datetime, timedelta

from cn_stock_mcp.app.models.money_rate import MoneyRateResult
from cn_stock_mcp.app.services.market_session import as_shanghai_time
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.providers.adapters.akshare_money_rate_adapters import (
    adapt_interbank_row,
    adapt_repo_row,
    adapt_shibor_row,
    build_money_rate_summary_text,
)

from cn_stock_mcp.providers.errors import ProviderError


def _has_observation_date(value: object) -> bool:
    text = str(value).strip()
    try:
        if len(text) == 8 and text.isascii() and text.isdigit():
            date.fromisoformat(text)
        elif len(text) == 10 and text[4:5] == text[7:8] == "-":
            date.fromisoformat(text)
        elif len(text) > 10 and text[4:5] == text[7:8] == "-" and text[10] in {" ", "T"}:
            datetime.fromisoformat(text)
        else:
            return False
    except ValueError:
        return False
    return True


def _dated_rows(rows: list[dict], date_key: str) -> list[dict]:
    # The SDK can retain NaT after sorting it last. An undated observation
    # must not use a recent-day slot or supply the latest headline rate.
    return [row for row in rows if _has_observation_date(row.get(date_key))]


class MoneyRateUseCase:
    def __init__(self) -> None:
        self.router = ProviderRouter()

    def execute(self, request) -> dict:
        include = request.include
        shibor_days = request.shibor_days
        interbank_indicator = request.interbank_indicator
        interbank_days = request.interbank_days
        repo_mode = request.repo_mode
        start_date = getattr(request, "start_date", None)
        end_date = getattr(request, "end_date", None)

        if "repo" in include and repo_mode == "hist" and end_date is None:
            start = date.fromisoformat(start_date)
            remaining = (as_shanghai_time().date() - start).days
            if remaining < 0:
                raise ProviderError("INVALID_ARGUMENT", "Historical repo start_date is after today's Shanghai date", retryable=False)
            # ChinaMoney accepts dates within one month. A 28-day inclusive
            # default fits even February and never extends past today.
            end_date = (start + timedelta(days=min(27, remaining))).isoformat().replace("-", "")

        provider = self.router.get_provider("akshare")

        shibor = []
        interbank = []
        repo = []

        if "shibor" in include:
            rows = _dated_rows(provider.get_shibor_all(), "日期")
            # rows are chronological; take last N days
            if shibor_days and shibor_days < len(rows):
                rows = rows[-shibor_days:]
            shibor = [adapt_shibor_row(r) for r in rows]

        if "interbank" in include:
            rows = _dated_rows(provider.get_interbank_rate(indicator=interbank_indicator), "报告日")
            if interbank_days and interbank_days < len(rows):
                rows = rows[-interbank_days:]
            interbank = [adapt_interbank_row(r) for r in rows]

        if "repo" in include:
            if repo_mode == "latest":
                rows = provider.get_repo_rate_latest()
            else:
                rows = provider.get_repo_rate_hist(start_date=start_date, end_date=end_date)
            repo = [adapt_repo_row(r) for r in _dated_rows(rows, "date")]

        summary = build_money_rate_summary_text(shibor, interbank, repo)

        result = MoneyRateResult(
            shibor=shibor,
            shibor_count=len(shibor),
            interbank=interbank,
            interbank_count=len(interbank),
            repo=repo,
            repo_count=len(repo),
            summary=summary,
        )
        return result.model_dump()
