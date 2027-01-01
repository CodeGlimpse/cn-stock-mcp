"""Synthetic driver checks for the customer-facing doctor network gate."""
from copy import deepcopy
import json

import pytest

from cn_stock_mcp import main as cli

ZHITU = ('zhitu_token', 'zhitu_quote_index', 'zhitu_history_index', 'zhitu_orderbook_star')
AKSHARE = ('akshare_search_stock', 'akshare_history_stock')


def evidence(zhitu=True, akshare=True):
    return {'success': True, 'error': None, 'data': {'overall': 'ok', 'checks': [
        {'name': name, 'status': 'ok' if enabled else 'skipped'}
        for names, enabled in ((ZHITU, zhitu), (AKSHARE, akshare)) for name in names
    ]}}


def malformed(case):
    response = evidence()
    data = response['data']
    rows = data['checks']
    if case == 'no-data':
        response.pop('data')
    elif case == 'no-overall':
        data.pop('overall')
    elif case == 'empty':
        rows.clear()
    elif case == 'missing-enabled-check':
        rows.pop()
    elif case == 'all-skipped':
        for row in rows:
            row['status'] = 'skipped'
    elif case == 'duplicate':
        rows.append(deepcopy(rows[0]))
    elif case == 'wrong-status':
        rows[-1]['status'] = 'error'
    elif case == 'non-boolean-success':
        response['success'] = 'true'
    elif case == 'unknown-name':
        rows[-1]['name'] = 'unexpected-name'
    elif case == 'malformed-item':
        rows[-1] = 'ok'
    else:
        raise AssertionError(case)
    return response


@pytest.mark.parametrize('case', ['no-data', 'no-overall', 'empty', 'missing-enabled-check', 'all-skipped', 'duplicate', 'wrong-status', 'non-boolean-success', 'unknown-name', 'malformed-item'])
def test_missing_or_contradictory_network_evidence_fails_cli(monkeypatch, capsys, case):
    _run_cli(monkeypatch, capsys, True, True, malformed(case), 1)


@pytest.mark.parametrize(('zhitu', 'akshare'), [(True, True), (True, False), (False, True)])
def test_complete_enabled_provider_evidence_passes_cli(monkeypatch, capsys, zhitu, akshare):
    _run_cli(monkeypatch, capsys, zhitu, akshare, evidence(zhitu, akshare), 0)


@pytest.mark.parametrize(('zhitu', 'akshare', 'name'), [(True, False, AKSHARE[0]), (False, True, ZHITU[0])])
def test_disabled_provider_cannot_be_reported_as_observed(monkeypatch, capsys, zhitu, akshare, name):
    result = evidence(zhitu, akshare)
    next(row for row in result['data']['checks'] if row['name'] == name)['status'] = 'ok'
    _run_cli(monkeypatch, capsys, zhitu, akshare, result, 1)


def _run_cli(monkeypatch, capsys, zhitu, akshare, response, expected):
    class Settings:
        mcp_server_name = 'cn-stock-mcp'
        mcp_server_version = '0.2.3'
        log_level = 'INFO'
        zhitu_enabled = zhitu
        akshare_enabled = akshare

        def resolve_zhitu_tokens(self):
            assert zhitu, 'disabled token consulted'
            return ['synthetic-token-do-not-display']

    class App:
        def __init__(self, profile_override=None):
            from types import SimpleNamespace
            self.server = SimpleNamespace(tools={'provider_health': object()} if profile_override == 'full' else {'stock_quote': object()})

        def list_tools(self):
            return [{'name': name} for name in self.server.tools]

        def call_tool(self, name, payload):
            assert name == 'provider_health' and payload == {}
            return response

    monkeypatch.setattr(cli, 'get_settings', Settings)
    monkeypatch.setattr(cli, 'TransportApp', App)
    with pytest.raises(SystemExit) as exc:
        cli.main(['--doctor-network', '--json'])
    output = capsys.readouterr().out
    report = json.loads(output)
    assert exc.value.code == report['exit_code'] == expected
    checks = [row for row in report['checks'] if row['name'] == 'provider_health']
    assert len(checks) == 1 and checks[0]['status'] == ('OK' if expected == 0 else 'FAIL')
    assert 'synthetic-token-do-not-display' not in output
