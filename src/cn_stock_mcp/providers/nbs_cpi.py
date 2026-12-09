"""Bounded access to official NBS headline CPI releases (not forecasts)."""
from dataclasses import dataclass
from datetime import date, datetime
from html.parser import HTMLParser
import re
from time import monotonic
from urllib.parse import urljoin, urlsplit

import httpx

from cn_stock_mcp.app.services.market_session import SHANGHAI
from cn_stock_mcp.providers.errors import ProviderError

ORIGIN = "https://www.stats.gov.cn"
ARCHIVE = ORIGIN + "/sj/zxfb/"
ARCHIVE_PAGES = ("", "index_1.html", "index_2.html")
MAX_RELEASES = 3
MAX_BYTES = 768_000
BUDGET_SECONDS = 10.0
_RELEASE_PATH = re.compile(r"/sj/zxfb/([0-9]{6})/t([0-9]{8})_[0-9]+\.html")
_TITLE = re.compile(r"^(\d{4})年(\d{1,2})月份居民消费价格(?:同比|环比)")
_NATIONAL = r"全国居民消费价格"
_YOY = re.compile(r"(\d{4})年(\d{1,2})月份[，,]?" + _NATIONAL + r"同比(上涨|下降|持平)([0-9]+(?:\.[0-9]+)?%|)[。；，,]")
_MOM = re.compile(r"(?<!\d)(\d{1,2})月份[，,]?" + _NATIONAL + r"环比(上涨|下降|持平)([0-9]+(?:\.[0-9]+)?%|)[。；，,]")
_TIMESTAMP = re.compile(r"(?<!\d)(\d{4}/\d{2}/\d{2}|\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})(?!\d)")


class _HTML(HTMLParser):
    def __init__(self, html: str):
        super().__init__()
        self.text = []
        self.links = []
        self.anchor = None
        self.anchor_text = []
        self.hidden = None
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden = tag
        if tag == "a" and not self.hidden:
            self.anchor = dict(attrs)
            self.anchor_text = []

    def handle_endtag(self, tag):
        if tag == self.hidden:
            self.hidden = None
        if tag == "a" and self.anchor is not None:
            self.links.append((self.anchor.get("href"), self.anchor.get("title"), "".join(self.anchor_text)))
            self.anchor = None

    def handle_data(self, data):
        if not self.hidden:
            self.text.append(data)
            if self.anchor is not None:
                self.anchor_text.append(data)


@dataclass(frozen=True)
class CPIRelease:
    period: str
    published_at: datetime
    yoy: float
    mom: float
    url: str


def _safe_release(href: str, page: str) -> tuple[str, date] | None:
    try:
        url = urljoin(page, href)
        parts = urlsplit(url)
        match = _RELEASE_PATH.fullmatch(parts.path)
        if parts.scheme != "https" or parts.netloc != "www.stats.gov.cn" or parts.query or parts.fragment or not match:
            return None
        stamp = date.fromisoformat(match[2])
        if stamp.strftime("%Y%m") != match[1]:
            return None
        return url, stamp
    except ValueError:
        return None


def _parse_value(direction, number):
    if direction == "持平" and not number:
        return 0.0
    if not number or direction == "持平":
        raise ValueError("CPI change is missing or inconsistent")
    value = float(number[:-1])
    if not 0 <= value <= 100:
        raise ValueError("CPI change is outside parser bounds")
    return -value if direction == "下降" else value


def _release(html: str, period: str, stamp: date, url: str) -> CPIRelease:
    text = " ".join(_HTML(html).text)
    compact = re.sub(r"\s+", "", text)
    yoy = _YOY.search(compact)
    mom = _MOM.search(compact)
    times = {datetime.fromisoformat(day.replace("/", "-") + "T" + hm).replace(tzinfo=SHANGHAI)
             for day, hm in _TIMESTAMP.findall(text) if day.replace("/", "-") == stamp.isoformat()}
    if not yoy or not mom or len(times) != 1:
        raise ValueError("headline CPI or publication timestamp not verified")
    if f"{int(yoy[1]):04d}-{int(yoy[2]):02d}" != period or int(mom[1]) != int(yoy[2]):
        raise ValueError("headline CPI reporting period conflicts with archive")
    return CPIRelease(period, times.pop(), _parse_value(yoy[3], yoy[4]), _parse_value(mom[2], mom[3]), url)


def _load_html(client: httpx.Client, url: str, deadline: float) -> str:
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError("NBS archive budget exhausted")
    body = bytearray()
    with client.stream("GET", url, timeout=min(remaining, 2.5), follow_redirects=False) as response:
        response.raise_for_status()
        if response.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise ValueError("unexpected NBS content encoding")
        for chunk in (response.content,) if response.is_stream_consumed else response.iter_raw():
            if monotonic() >= deadline:
                raise TimeoutError("NBS archive budget exhausted")
            if len(body) + len(chunk) > MAX_BYTES:
                raise ValueError("NBS response exceeds byte limit")
            body.extend(chunk)
    return body.decode("utf-8-sig")


def _now() -> datetime:
    return datetime.now(SHANGHAI)


def _unindexed_period_ranges(periods: list[str]) -> list[dict[str, str]]:
    # Use complete month ordinals across December/January. Compact ranges
    # keep the response bounded even if a malformed archive is very sparse.
    def ordinal(period: str) -> int:
        year, month = map(int, period.split("-"))
        return year * 12 + month - 1

    def label(value: int) -> str:
        year, month = divmod(value, 12)
        return f"{year:04d}-{month + 1:02d}"

    ordered = sorted({ordinal(period) for period in periods})
    return [
        {"start_period": label(earlier + 1), "end_period": label(later - 1)}
        for earlier, later in zip(ordered, ordered[1:])
        if later - earlier > 1
    ]


def fetch_cpi_releases() -> tuple[list[CPIRelease], dict]:
    deadline = monotonic() + BUDGET_SECONDS
    try:
        with httpx.Client(trust_env=False, follow_redirects=False, headers={"Accept-Encoding": "identity"}) as client:
            candidates = {}
            for suffix in ARCHIVE_PAGES:
                url = ARCHIVE + suffix
                for href, title, text in _HTML(_load_html(client, url, deadline)).links:
                    match = _TITLE.match(re.sub(r"\s+", "", title or "")) or _TITLE.match(re.sub(r"\s+", "", text))
                    accepted = _safe_release(href, url) if href else None
                    if not match or not accepted or not 1 <= int(match[2]) <= 12:
                        continue
                    item_url, stamp = accepted
                    period = f"{int(match[1]):04d}-{int(match[2]):02d}"
                    if period >= stamp.isoformat()[:7] or stamp > _now().date():
                        continue
                    candidates[item_url] = (period, stamp)
            if not candidates:
                raise ValueError("no headline CPI releases found in bounded NBS archive")
            ordered = sorted(candidates, key=lambda url: candidates[url], reverse=True)
            # A report may have more than one archive link; try only its newest indexed publication.
            unique = {}
            for url in ordered:
                unique.setdefault(candidates[url][0], url)
            selected = list(unique.values())[:MAX_RELEASES]
            releases = []
            missed = []
            for url in selected:
                period, stamp = candidates[url]
                try:
                    release = _release(_load_html(client, url, deadline), period, stamp, url)
                    if release.published_at > _now():
                        raise ValueError("publication time is in the future")
                    releases.append(release)
                except (httpx.HTTPError, ValueError, TimeoutError):
                    if not releases:
                        raise
                    missed.append(period)
    except (httpx.HTTPError, ValueError, TimeoutError) as exc:
        raise ProviderError("PROVIDER_UNAVAILABLE", "Could not verify the latest official NBS CPI release", retryable=True) from exc
    releases.sort(key=lambda item: item.published_at)
    return releases, {
        "archive_bounded": True,
        "archive_url": ARCHIVE,
        "archive_pages_scanned": len(ARCHIVE_PAGES),
        "release_limit": MAX_RELEASES,
        "verified_from": releases[0].published_at.date().isoformat(),
        "verified_through": releases[-1].published_at.date().isoformat(),
        "unverified_periods": missed,
        "unindexed_period_ranges": _unindexed_period_ranges([candidates[url][0] for url in selected]),
        "calendar_available": False,
    }
