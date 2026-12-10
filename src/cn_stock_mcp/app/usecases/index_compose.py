from __future__ import annotations

from cn_stock_mcp.app.models.index_compose import IndexComposeResult
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.providers.adapters.akshare_index_compose_adapters import (
    adapt_index_compose_rows,
    build_index_compose_summary,
    build_index_compose_summary_text,
    matching_csindex_rows,
    normalize_csindex_code,
)


class IndexComposeUseCase:
    def __init__(self) -> None:
        self.router = ProviderRouter()

    def _normalize_index_code(self, value: str) -> str:
        code = (value or "").strip()
        if "." in code:
            code = code.split(".", 1)[0]
        return code

    def execute(self, request) -> dict:
        index_code = normalize_csindex_code(self._normalize_index_code(request.index_code))
        if index_code is None:
            raise ProviderError("INVALID_ARGUMENT", "Expected a CSI index code", retryable=False)
        top_n = getattr(request, "top_n", None)
        include_weight = getattr(request, "include_weight", True)
        sort_by = getattr(request, "sort_by", "weight")
        descending = getattr(request, "descending", True)

        ak_provider = self.router.get_provider("akshare")
        lib = ak_provider._require_ak()

        endpoint_evidence = []
        used_fallback_endpoint = False
        items = []
        for weighted, endpoint in (
            (True, "index_stock_cons_weight_csindex"),
            (False, "index_stock_cons_csindex"),
        ):
            try:
                df = ak_provider._call_ak_quietly(getattr(lib, endpoint), symbol=index_code)
                rows = df.to_dict(orient="records")
                matched = matching_csindex_rows(rows, index_code)
            except Exception:
                endpoint_evidence.append({"endpoint": endpoint, "status": "unavailable"})
                continue
            endpoint_evidence.append({
                "endpoint": endpoint,
                "status": "matched" if matched else ("no_matching_rows" if rows else "empty_rows"),
                "provider_rows": len(rows),
                "matched_rows": len(matched),
                "discarded_rows": len(rows) - len(matched),
            })
            if matched:
                used_fallback_endpoint = not weighted
                # Weights determine selection even when the client hides them.
                items = adapt_index_compose_rows(
                    matched, include_weight=weighted and (include_weight or sort_by == "weight"),
                )
                break
        if not items:
            raise ProviderError(
                "PROVIDER_UNAVAILABLE", "CSI endpoints returned no verifiable constituents for the requested index",
                retryable=True,
            )

        if sort_by == "weight":
            known = [item for item in items if item.weight is not None]
            unknown = [item for item in items if item.weight is None]
            items = sorted(known, key=lambda item: item.weight, reverse=descending) + unknown
        elif sort_by == "symbol":
            items = sorted(items, key=lambda x: x.symbol, reverse=descending)

        admitted_count = len(items)
        if top_n:
            items = items[:top_n]

        if not include_weight:
            items = [item.model_copy(update={"weight": None}) for item in items]

        summary = build_index_compose_summary(index_code, items)
        summary_text = build_index_compose_summary_text(summary, admitted_count=admitted_count)

        result = IndexComposeResult(summary=summary, items=items, source="akshare")
        payload = result.model_dump()
        payload["summary_text"] = summary_text
        payload["used_fallback_endpoint"] = used_fallback_endpoint
        payload["endpoint_evidence"] = endpoint_evidence
        if used_fallback_endpoint:
            payload["endpoint_note"] = "weight endpoint returned no verifiable constituents; used constituents-only endpoint (no weight data)"
        return payload
