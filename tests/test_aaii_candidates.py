"""Synthetic public-schema fixtures only. No production observations or network."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

import aaii_candidate as tool
from collectors.aaii import AAIIError, parse_candidate

STAMP = '2026-01-20T12:00:00+00:00'
CSV = b'Reported Date,Bullish,Neutral,Bearish\n2026-01-14,30.0,20.0,50.0\n2026-01-07,40.0,30.0,30.0\n'


def html(rows='<tr><td>Jan 14, 2026</td><td>30.0%</td><td>20.0%</td><td>50.0%</td></tr>'):
    return ('<html><h1>Sentiment Survey Historical Data</h1><table><tr><th>Reported Date</th>'
            '<th>Bullish</th><th>Neutral</th><th>Bearish</th></tr>' + rows + '</table></html>').encode()


def parse(raw=CSV, **kwargs):
    return parse_candidate(raw, **({'schema': 'CSV_EXPORT_V1', 'scale': 'percent', 'retrieved_at': STAMP} | kwargs))


def test_percentage_points_and_unknown_dates_never_become_publication_evidence():
    result = parse()
    selected = result['selected']
    assert selected['value'] == -20 and selected['unit'] == '%p' and selected['source_row'] == 2
    assert selected['reported_date'] == '2026-01-14' and selected['year_basis'] == 'SOURCE_FULL_DATE'
    assert selected['observation_date'] is None and selected['publication_at'] is None
    assert result['authority'] == 'CANDIDATE_ONLY' and result['canonical_write'] is False
    assert not result['origin_authenticated'] and result['raw_sha256'] == hashlib.sha256(CSV).hexdigest()
    assert parse(html(), schema='HTML_REPORTED_V1')['selected']['value'] == -20


def test_yearless_report_requires_explicit_assertion_and_never_infers_rollover():
    raw = html().replace(b'Jan 14, 2026', b'Jan 14')
    with pytest.raises(AAIIError, match='REPORTED_YEAR_REQUIRED'):
        parse(raw, schema='HTML_REPORTED_V1')
    out = parse(raw, schema='HTML_REPORTED_V1', reported_year=2026)
    assert out['selected']['year_basis'] == 'CALLER_ASSERTED_YEAR'
    assert 'REPORTED_YEAR_CALLER_ASSERTED' in out['selected']['unknown_reasons']
    rollover = CSV.replace(b'2026-01-14', b'Jan 14').replace(b'2026-01-07', b'Dec 31')
    with pytest.raises(AAIIError, match='FUTURE|UNORDERED'):
        parse(rollover, reported_year=2026)


def test_explicit_fraction_scale_only_and_rounding_tolerance():
    fraction = CSV.replace(b'30.0,20.0,50.0', b'0.300,0.200,0.500').replace(b'40.0,30.0,30.0', b'0.400,0.300,0.300')
    assert parse(fraction, scale='fraction')['selected']['value'] == -20
    with pytest.raises(AAIIError, match='SUM'):
        parse(fraction)
    assert parse(CSV.replace(b'30.0,20.0,50.0', b'38.1,22.6,39.2'))['selected']['value'] == -1.1
    with pytest.raises(AAIIError, match='PRECISION'):
        parse(CSV.replace(b'30.0,20.0,50.0', b'0,0,0'), scale='fraction')


@pytest.mark.parametrize('raw,code', [
    (CSV.replace(b'Bullish,Neutral', b'Neutral,Bullish'), 'HEADERS'),
    (CSV.replace(b'2026-01-07', b'2026-01-14'), 'DUPLICATE'),
    (CSV.replace(b'2026-01-07', b'2026-01-15'), 'UNORDERED'),
    (CSV.replace(b'2026-01-14', b'2026-01-21'), 'FUTURE'),
    (CSV.replace(b'30.0,20.0,50.0', b'30.0,20.0'), 'SHAPE'),
    (CSV.replace(b'30.0,20.0,50.0', b'30.0,20.0,40.0'), 'SUM'),
    (CSV.replace(b'30.0', b'NaN'), 'PERCENTAGE'),
    (CSV.replace(b'30.0', b'101.0'), 'RANGE'),
    (CSV.replace(b'30.0', b'-1.0'), 'PERCENTAGE'),
    (CSV.replace(b'30.0', b'1e2'), 'PERCENTAGE'),
    (b'\xd0\xcf\x11\xe0', 'ENCODING'),
])
def test_drift_invalid_values_and_native_xls_fail_closed(raw, code):
    with pytest.raises(AAIIError, match=code):
        parse(raw)


def test_ambiguous_table_and_access_documents_are_rejected():
    raw = html()
    with pytest.raises(AAIIError, match='AMBIGUOUS'):
        parse(raw + raw, schema='HTML_REPORTED_V1')
    with pytest.raises(AAIIError, match='ACCESS_DOCUMENT'):
        parse(b'<title>Access denied</title>' + raw, schema='HTML_REPORTED_V1')
    for stamp in ('2026-01-20', None, (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()):
        with pytest.raises(AAIIError, match='RETRIEVED'):
            parse(retrieved_at=stamp)


def test_artifact_roundtrip_independent_pin_and_tamper_preservation(tmp_path):
    candidate = parse()
    directory = tmp_path / 'private-candidate'
    receipt = tool.store_candidate(CSV, candidate, directory, acl_check=lambda _: None)
    assert tool.verify_artifact(directory, expected_manifest_sha256=receipt['manifest_sha256']) == candidate
    assert not receipt['activated'] and sorted(p.name for p in directory.iterdir()) == ['candidate.json', 'manifest.json', 'source.bin']
    with pytest.raises(ValueError):
        tool.store_candidate(CSV, candidate, directory, acl_check=lambda _: None)
    with pytest.raises(AAIIError, match='MANIFEST_SHA'):
        tool.verify_artifact(directory, expected_manifest_sha256='0'*64)
    (directory / 'source.bin').write_bytes(b'tampered')
    with pytest.raises(AAIIError, match='SOURCE_SHA'):
        tool.verify_artifact(directory, expected_manifest_sha256=receipt['manifest_sha256'])
    assert (directory / 'candidate.json').exists() and (directory / 'manifest.json').exists()


def test_forged_candidate_rejected_before_any_output(tmp_path):
    candidate = parse()
    candidate['selected']['value'] = 55
    with pytest.raises(AAIIError, match='REPARSE'):
        tool.store_candidate(CSV, candidate, tmp_path / 'absent', acl_check=lambda _: None)
    assert not (tmp_path / 'absent').exists()


def test_equal_numbers_and_record_dates_do_not_certify_equivalence():
    manual = {'value': -20, 'usable': True, 'recorded_date': '2026-01-14'}
    result = tool.compare_reference(manual, parse())
    assert result['reference_difference'] == 0 and not result['parity_certified']
    assert result['reason'] == 'DATE_BASIS_UNCONFIRMED'


def test_cli_default_is_local_plan_and_fetch_requires_explicit_apply(tmp_path, capsys, monkeypatch):
    source = tmp_path / 'source.csv'
    source.write_bytes(CSV)
    args = ['--source-file', str(source), '--expected-source-sha256', hashlib.sha256(CSV).hexdigest(),
            '--retrieved-at', STAMP, '--schema', 'CSV_EXPORT_V1']
    assert tool.main(args) == 0
    assert json.loads(capsys.readouterr().out)['network_executed'] is False
    assert sorted(p.name for p in tmp_path.iterdir()) == ['source.csv']
    import collectors.aaii_transport as transport
    def forbidden():
        raise AssertionError('No network')
    monkeypatch.setattr(transport, 'fetch_public_html', forbidden)
    assert tool.main(['--fetch']) == 1
    assert 'EXPLICIT_HTML_FETCH_APPLY_REQUIRED' in capsys.readouterr().out


def test_imports_do_not_connect_write_or_read_installation(tmp_path):
    root = Path(__file__).resolve().parents[1]
    code = '''import sqlite3,socket,pathlib
def forbidden(*a,**k): raise RuntimeError('IMPORT_IO')
sqlite3.connect=forbidden
socket.socket.connect=forbidden
pathlib.Path.read_bytes=forbidden
pathlib.Path.read_text=forbidden
pathlib.Path.write_bytes=forbidden
pathlib.Path.write_text=forbidden
pathlib.Path.mkdir=forbidden
import indicator_registry,indicator_observations,aaii_candidate,collectors.aaii,collectors.aaii_transport
print('IMPORT_OK')
'''
    result = subprocess.run([sys.executable, '-B', '-c', code], cwd=root, capture_output=True, text=True, timeout=15)
    assert result.returncode == 0 and 'IMPORT_OK' in result.stdout, result.stderr
