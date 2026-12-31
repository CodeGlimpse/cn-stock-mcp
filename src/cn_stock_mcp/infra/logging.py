from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any

from cn_stock_mcp.infra.security import redact_sensitive_text, redact_sensitive_value
from cn_stock_mcp.infra.json_utils import dumps_json


# Provider transports can emit complete requests (including URLs or header
# values) at INFO or DEBUG before the application's error mapper runs.
_HTTP_WIRE_LOGGERS = frozenset({
    "httpx", "httpcore", "httpx2", "httpcore2", "urllib3", "curl_cffi",
})
_LOG_URL = re.compile(r"""(?i)\b(?:https?|socks[45]h?)://[^\s<>"'\\]+""")


class _ApplicationLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return (record.name.split(".", 1)[0] not in _HTTP_WIRE_LOGGERS
                and not record.name.startswith("requests.packages.urllib3"))


class _DiagnosticFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        # URL queries may carry credentials under provider-specific names.
        # Also scrub user-info and fragments; no raw URL is needed for logs.
        return redact_sensitive_text(_LOG_URL.sub("<redacted-url>", super().format(record)))


def setup_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.addFilter(_ApplicationLogFilter())
    handler.setFormatter(_DiagnosticFormatter("%(asctime)s %(levelname)s [%(name)s] %(message)s"))
    logging.basicConfig(level=getattr(logging, level.upper(), logging.INFO), handlers=[handler])


def log_event(logger: logging.Logger, event: str, **fields: Any) -> None:
    payload = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "event": event,
        **{key: redact_sensitive_value(value) for key, value in fields.items()},
    }
    logger.info(dumps_json(payload))
