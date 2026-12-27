# Changelog

All notable changes to this project will be documented in this file.

## [Unreleased]

### Security
- Removed the unused direct orjson dependency and synchronized the source constraints and license notices; the previously published 0.2.3 is unchanged.
- Updated the pinned Windows CA bundle (certifi 2026.10.19) for [GHSA-6q48-6c7w-9gw2](https://github.com/certifi/python-certifi/security/advisories/GHSA-6q48-6c7w-9gw2) and synchronized the original license notice.
- Updated the pinned OpenTelemetry API to 1.45.2 for trace-context parsing advisories [GHSA-mf5v-w3w3-f6cg](https://github.com/open-telemetry/opentelemetry-python/security/advisories/GHSA-mf5v-w3w3-f6cg) and [GHSA-xcq7-p3pf-p88h](https://github.com/open-telemetry/opentelemetry-python/security/advisories/GHSA-xcq7-p3pf-p88h), with synchronized original license evidence.
- Updated the pinned HTTPX2 and its exactly matched HTTPcore2 dependency to 2.18.0 for HTTPX2 advisories [GHSA-8xx6-hgc6-gc2m](https://github.com/pydantic/httpx2/security/advisories/GHSA-8xx6-hgc6-gc2m), [GHSA-h4x7-gw46-3wm6](https://github.com/pydantic/httpx2/security/advisories/GHSA-h4x7-gw46-3wm6), [GHSA-pf96-p4fj-6566](https://github.com/pydantic/httpx2/security/advisories/GHSA-pf96-p4fj-6566), [GHSA-5r6f-m46c-mphm](https://github.com/pydantic/httpx2/security/advisories/GHSA-5r6f-m46c-mphm), [GHSA-3w8q-h8jv-vvhw](https://github.com/pydantic/httpx2/security/advisories/GHSA-3w8q-h8jv-vvhw), and [GHSA-9333-m6rv-gmq9](https://github.com/pydantic/httpx2/security/advisories/GHSA-9333-m6rv-gmq9), with synchronized original license evidence.
- Updated pinned urllib3 to 2.8.1 addressing upstream transport and streaming advisories ([GHSA-gh4c-6fx4-qh6g](https://github.com/urllib3/urllib3/security/advisories/GHSA-gh4c-6fx4-qh6g), [GHSA-vxq7-64xx-v4gw](https://github.com/urllib3/urllib3/security/advisories/GHSA-vxq7-64xx-v4gw), [GHSA-8988-9cw3-xx77](https://github.com/urllib3/urllib3/security/advisories/GHSA-8988-9cw3-xx77), [GHSA-rhw4-jf8v-p749](https://github.com/urllib3/urllib3/security/advisories/GHSA-rhw4-jf8v-p749), [GHSA-8qhf-47q9-4g2j](https://github.com/urllib3/urllib3/security/advisories/GHSA-8qhf-47q9-4g2j), [GHSA-3964-798m-7ccq](https://github.com/urllib3/urllib3/security/advisories/GHSA-3964-798m-7ccq), [GHSA-c576-wqhc-7pm8](https://github.com/urllib3/urllib3/security/advisories/GHSA-c576-wqhc-7pm8)), with synchronized original license evidence.
- Updated Soup Sieve in the Windows CPython 3.13 constraints to 4.1.6 (Python 3.11.5+ required by that dependency) for upstream selector and document-handling advisories ([GHSA-5c98-gc4v-vm2w](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-5c98-gc4v-vm2w), [GHSA-6c29-59v4-26r3](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-6c29-59v4-26r3), [GHSA-3f94-v2f2-4x3g](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-3f94-v2f2-4x3g), [GHSA-624v-2mmw-6jvq](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-624v-2mmw-6jvq), [GHSA-gcq2-p324-qj2v](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-gcq2-p324-qj2v), [GHSA-crc3-r666-fwc8](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-crc3-r666-fwc8), [GHSA-98qm-p6jx-5wj2](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-98qm-p6jx-5wj2), [GHSA-f3mv-fm3p-593v](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-f3mv-fm3p-593v), [GHSA-mmhr-3c5m-f64f](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-mmhr-3c5m-f64f), [GHSA-7g44-g9rc-x53w](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-7g44-g9rc-x53w), [GHSA-4j63-6c4x-wfg4](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-4j63-6c4x-wfg4), [GHSA-6655-6qjp-jx7x](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-6655-6qjp-jx7x)), with synchronized original license evidence.
- Updated the pinned PyJWT dependency to 2.15.0 for the upstream [2.14.0 and 2.15.0 security fixes](https://pyjwt.readthedocs.io/en/stable/changelog.html), including [GHSA-42vr-xj54-vc7v](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-42vr-xj54-vc7v) and [GHSA-x33g-cr3x-6449](https://github.com/jpadilla/pyjwt/security/advisories/GHSA-x33g-cr3x-6449). Original license and authorship notices are synchronized.
- Updated MCP and mcp-types together to 2.3.0, including the [upstream 2.1 and 2.2 security fixes](https://github.com/modelcontextprotocol/python-sdk/security/advisories); synchronized their original license notices.
- Published 0.2.3 artifacts and separate HTTPX dependency are unchanged. This candidate does not establish a complete security or native Windows release acceptance.

### Changed
- Removed unused filelock and msgpack Windows constraint entries without altering the supported runtime dependency graph; release dependency auditing remains enabled.

### Fixed
- Finite float values stay JSON numbers in MCP stdio and direct CLI output. Non-finite values still become `null`; existing strings and precision-preserving decimal text stay strings. Consumers that relied on the released 0.2.3 numeric strings should review their decoding before upgrading.
- Capital-flow circuit recovery allows a single probe per endpoint after cooldown and ignores late outcomes from retired circuit state.
- Concurrent capital-flow responses and cached payloads retain their own endpoint provenance.

## [0.2.3] - 2026-09-08

### Changed
- Added original notices for 69 pinned Windows runtime dependencies and a license-bundle integrity gate, preserving upstream notice bytes.
- Clarified free MIT source code and separately charged deployment/runtime support, with customer acceptance distinct from non-live development checks.
- Changed the release workflow to generate its final SBOM from the verified Windows runtime and isolate the PyPI upload directory from the canonical release files.
- Completed Windows-only configuration guides for 13 agent clients, adding OpenCode, Gemini CLI and Cherry Studio; synchronized native config formats, scopes, reload/recovery steps and official sources without running live acceptance.
- Added bounded retail stdio acceptance with plan-only default, allowlisted evidence, explicit non-pass states, and stop-on-failure behavior; packaged the acceptance tools with the wheel.
- Added a successful real-stdio fixture test alongside the invalid-request protocol test, with isolated working directories.
- Completed installed-runtime dependency graph verification, added the missing cffi constraint, and declared packaging so the installed checker works in a clean environment.
- Changed releases to build once, test the exact artifact on Windows, and verify published hashes before/after uploading without replacing existing assets.
- Scoped initial deployment services to Codex and documented 7-day runtime support, customer acceptance/remediation terms, and data-use boundaries with private agreements retained by their owners.
- Fixed the Windows deployment example's PowerShell syntax when matching the runtime-constraints checksum.

## [0.2.2] - 2026-09-05

### Security
- Added token-source diagnostics that report configuration/environment conflicts without exposing credential values.
- Added future-source-time rejection and semantic data-quality anomaly flags for impossible market values.

### Fixed
- Zhitu request timeouts now continue to configured backup tokens.
- Snapshot timeout responses now explicitly describe best-effort cancellation and possible background requests.

### Changed
- Added a pinned Windows CPython 3.13 runtime constraints file, CI validation, release audit, SHA256 asset, and customer install verification.
- Added a sale-readiness gate documenting support, refund, host-compatibility, data-source, and disclaimer requirements before external one-time sales.
- Added repository-history secret scanning, pull-request dependency review, and Dependabot update schedules.

## [0.2.1] - 2026-09-05

### Security
- Removed submitted input values and error contexts from validation diagnostics, expanded token/Bearer/JSON-key redaction, and made logs/stdio use strict JSON without `NaN` or `Infinity`.
- Hardened token configuration precedence and permission checks while retaining access for the identifiable interactive Windows user.

### Fixed
- Repaired `stock_compare` for the current Zhitu list and AKShare tuple contracts and made layer failures explicit.
- Made `doctor-network` fail when the provider report is degraded, completed cross-provider batch quote fallback, and aligned documented/provider routes.
- Added canonical `1M`, ETF/LOF history, AKShare-derived MA/MACD/BOLL/KDJ fallback, all documented market-pool types, and true range return calculation for index enhancement.
- Corrected market-brief missing-value ranking, unavailable pool semantics, and zero-denominator breadth ratios.
- Made unknown tool profiles fail closed to the bounded retail profile.

### Changed
- Moved synchronous provider calls off the MCP event loop, bounded concurrent calls and high-cost sector/theme expansion, locked shared provider state, and enforced configured per-process Zhitu quotas.
- Added per-section snapshot freshness/coverage and stronger empty-record data-quality detection.
- Packaged customer deployment documentation and the bundled OpenClaw Skill in the wheel and added `--docs-path`.
- Made the release workflow version-independent and added installed-document validation.

## [0.2.0] - 2026-08-17

### Added
- Prepared the first public AI-assisted Windows distribution path.
- Added fixed per-user token configuration, initialization, permissions hardening, and diagnostic redaction.
- Added response disclaimers and the bounded `retail_v1_preview` tool profile.
- Updated Codex, Claude Code, OpenClaw, and Hermes Agent templates to avoid embedding tokens.
- Added security, privacy, support, data-source, Windows deployment, and release documentation.
- Added release workflow controls for dependency audit, SBOM, checksums, Trusted Publishing, and build provenance.

### Changed
- Documented the verified Windows development runtime: regular CPython 3.13.2 with the project virtual environment; Python 3.13t is not supported for the Windows/MCP path because `pywin32` has no available `cp313t` wheel.
- Added the P2 delivery record covering live data, date compatibility, MCP stdio, provider health, and dependency validation.
- Reused Provider instances across routers to avoid repeated Windows SSL initialization during MCP registry construction; focused construction time dropped from about 17.9 seconds to 0.33 seconds.
- Synchronized the interface and error-model documentation with the current 52-tool registry.
- Added `meta.freshness` to successful tool responses with server observation time and recognizable source as-of information.
- Promoted provider/fallback/latency observability from business payloads to the response envelope while preserving the nested fields for compatibility.
- Added machine-readable `--doctor --json` and `--doctor-network --json` output, including sanitized token configuration diagnostics.
- Added explicit provider proxy and environment-proxy controls for upstream requests.
- Added capital-flow fresh caching, opt-in stale-if-error behavior, endpoint circuit breaking, empty-result handling, and sector endpoint fallback metadata.
- Added trading-session context to `trading_calendar`, a bounded `stock_snapshot` composite tool, and `data_quality_v1` metadata for successful responses.
- Generated the registry-driven `docs/TOOL_CATALOG.md` and added `--list-tools --json` / `--describe-tool` CLI discovery commands.
- Added `.gitattributes` to keep repository text files on stable line endings across Windows and Unix.
- Extended CI coverage to Python 3.13 and added a Windows CPython 3.13 smoke job.

### Fixed
- Avoided the `market_pool` trading-calendar upstream call when an explicit-date pool result is already cached; cached responses now preserve the requested item count semantics.
- Stopped fallback from swallowing unexpected provider adapter and fallback-policy exceptions.
- Fixed capital-flow summary formatting when upstream rows omit optional large-order fields.
- Added `PROVIDER_CIRCUIT_OPEN` as a retryable error for temporarily blocked unstable endpoints.
- Exposed the valuation section from `stock_profile` so composite snapshots do not silently omit requested valuation data.

## [0.1.0] - 2026-05-21

### Added
- Human-friendly documentation entrypoints: `docs/START_HERE.md`
- Agent / host / skill mapping: `docs/AGENT_AND_SKILL_MAP.md`
- AI integration guide: `docs/AI_ONBOARDING.md`
- Host-specific MCP templates for OpenClaw, Claude Desktop, Claude Code, Continue, VS Code, Cursor, Cline, Windsurf, Hermes, and Codex
- `MANIFEST.in` to slim published artifacts
- CLI entry point `cn-stock-mcp`
- `--version`, `--doctor`, `--doctor-network`, `--list-tools`, `--tool ... --payload ...`
- `docs/HANDOFF_MINIMAL.md` as the one-page user handoff
- `docs/FAQ.md` and host template index
- `tests/test_doctor_service.py`
- `LICENSE`
- `RELEASE_CHECKLIST.md`
- `docs/RELEASE_NOTE_v0.1.0.md`

### Changed
- Split doctor behavior into local base checks and explicit network checks
- Refactored doctor logic into `src/cn_stock_mcp/app/services/doctor.py`
- Reduced CLI test coupling by replacing real network CLI checks with dispatch-level tests
- README reorganized into a human-friendly landing page with clearer navigation
- `Live Smoke` workflow repositioned to manual diagnostic use only
- sdist / wheel no longer include `tests/` and `.github/`
- `build` added to `dev` dependencies so CI can run `python -m build` in clean environments
- `docs/IMPLEMENTATION_STATUS.md` refreshed into a current factual status page

### Fixed
- CI failure caused by missing `build` module in the `.[dev]` environment
- `doctor` no longer misreports local source/dev PATH situations as hard failure
- `sector_lookup(children|members)` guidance now consistently requires explicit `sector_type`
