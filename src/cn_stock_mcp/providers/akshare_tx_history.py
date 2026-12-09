"""Check the actual price convention at the Tencent SDK boundary."""

import json
from urllib.parse import urlsplit

from cn_stock_mcp.providers.errors import ProviderError

_KLINE_HOST = "proxy.finance.qq.com"
_KLINE_PATH = "/ifzqgtimg/appstock/app/newfqkline/get"
_SERIES_SELECTION_ORDER = ("day", "hfqday", "qfqday")


def _unverified_adjustment() -> ProviderError:
    return ProviderError(
        "PROVIDER_BAD_RESPONSE",
        "AKShare Tencent stock history did not verify the requested price adjustment",
        retryable=True,
    )


class TencentStockHistoryVerification:
    def __init__(self, symbol: str, adjust: str):
        self.symbol = symbol
        self.adjust = adjust
        self.verified = False

    def __call__(self, method, url, params, response) -> None:
        target = urlsplit(str(url))
        if method.upper() != "GET" or (target.hostname, target.path) != (_KLINE_HOST, _KLINE_PATH):
            return

        parts = str((params or {}).get("param", "")).split(",")
        if len(parts) != 6 or parts[:2] != [self.symbol, "day"] or parts[-1] != self.adjust:
            raise _unverified_adjustment()
        # Recognize the SDK's JSONP envelope. Use its parser for non-strict
        # JSON while avoiding a second costly SDK parse on ordinary chunks.
        payload = response.text
        body = payload[payload.find("={") + 1:]
        try:
            envelope = json.loads(body)
        except json.JSONDecodeError:
            from akshare.utils import demjson

            try:
                envelope = demjson.decode(body)
            except demjson.JSONDecodeError:
                return  # Retain the SDK's existing malformed-response path.
        try:
            series = envelope["data"][self.symbol]
        except (KeyError, TypeError):
            return
        if not isinstance(series, dict):
            return
        # AKShare 1.18.84 selects the first present key in this order,
        # independently of the requested mode. A lower-priority companion
        # does not affect the series actually selected. Check each chunk.
        selected = next((key for key in _SERIES_SELECTION_ORDER if key in series), None)
        if selected is None:
            return
        if selected != f"{self.adjust}day" or not isinstance(series[selected], list):
            raise _unverified_adjustment()
        self.verified = True

    def require_adjusted_evidence(self) -> None:
        if self.adjust and not self.verified:
            raise _unverified_adjustment()
