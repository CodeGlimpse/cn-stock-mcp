from __future__ import annotations

import argparse
import json
from functools import partial

import anyio

from cn_stock_mcp.server.stdio_check import verify_stdio


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Verify a real cn-stock-mcp stdio subprocess")
    parser.add_argument("--command", required=True)
    parser.add_argument("--expected-tools", type=int, required=True)
    parser.add_argument("--expected-version", required=True)
    parser.add_argument("--cwd")
    parser.add_argument("--server-arg", action="append", dest="server_args")
    ns = parser.parse_args(argv)
    result = anyio.run(
        partial(
            verify_stdio,
            command=ns.command,
            args=ns.server_args or ["--stdio"],
            expected_tools=ns.expected_tools,
            expected_version=ns.expected_version,
            cwd=ns.cwd,
        )
    )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
