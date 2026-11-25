"""Join protected FX probe windows and open a registered private review on demand."""
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import re
import uuid

from broker_review_store import _acl, _folder, _no_links, _parse, _read, _secure_new, _time, _write
from installation_paths import DATA_ROOT
from probe_broker_fx_readonly import _Parser, _PrivateWriter, verify_review


INDEX_ROOT = DATA_ROOT / 'broker-fx-review-index'
INDEX_CONTRACT = 'chronos.broker_fx_review_pin.v1'
MANIFEST_CONTRACT = 'chronos.broker_fx_review_manifest.v1'
MAX_SOURCES = 24
HISTORY_INDEX_ROOT = DATA_ROOT / 'broker-history-reconciliation-index'
HISTORY_INDEX_CONTRACT = 'chronos.broker_history_review_pin.v1'
HISTORY_MANIFEST_CONTRACT = 'chronos.broker_history_review_manifest.v1'


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _load_bundle(folder, pin, *, history=False):
    stem = 'history_review' if history else 'fx_review'
    manifest_contract = HISTORY_MANIFEST_CONTRACT if history else MANIFEST_CONTRACT
    review_contract = 'chronos.broker_history_reconciliation.v1' if history else 'chronos.broker_fx_review.v1'
    rows_key = 'source_rows' if history else 'rows'
    _no_links(folder)
    _acl(folder)
    raw_manifest = _read(folder / (stem + '_manifest.json'), limit=16384, inherited=True)
    if _sha(raw_manifest) != pin:
        raise ValueError('FX_REVIEW_PIN_MISMATCH')
    manifest = _parse(raw_manifest)
    raw_review = _read(folder / (stem + '.json'), limit=8_000_000, inherited=True)
    if (manifest.get('contract') != manifest_contract or manifest.get('review_sha256') != _sha(raw_review)
            or manifest.get('review_bytes') != len(raw_review)):
        raise ValueError('FX_REVIEW_CONTENT_MISMATCH')
    review = _parse(raw_review)
    if (review.get('contract') != review_contract or review.get('canonical_write') is not False
            or review.get('financial_import_allowed') is not False or not isinstance(review.get(rows_key), list)):
        raise ValueError('FX_REVIEW_AUTHORITY_MISMATCH')
    return review


def create_review(sources, *, from_date, to_date, output):
    """Verify all caller-held source pins before registering a new review bundle."""
    from broker_fx_review import build_review

    folder = _folder(output)
    if not 1 <= len(sources) <= MAX_SOURCES or folder.exists():
        raise ValueError('FX_REVIEW_INPUTS_INVALID')
    verified = [verify_review(path, pin, include_history=True) for path, pin in sources]
    selected = [{name: source[name] for name in ('provider', 'from_date', 'to_date', 'manifest_sha256', 'history')}
                for source in verified]
    review = build_review(selected, from_date=from_date, to_date=to_date)
    source_pins = [{name: source[name] for name in ('provider', 'from_date', 'to_date', 'manifest_sha256')}
                   for source in verified]
    return store_review_bundle(folder, review, source_pins)


def store_review_bundle(output, review, source_pins, *, history=False):
    """Store an already prepared review from independently verified sources."""
    folder = _folder(output)
    if folder.exists() or not 1 <= len(source_pins) <= MAX_SOURCES:
        raise ValueError('BROKER_REVIEW_OUTPUT_INVALID')
    stem = 'history_review' if history else 'fx_review'
    index_root = HISTORY_INDEX_ROOT if history else INDEX_ROOT
    index_contract = HISTORY_INDEX_CONTRACT if history else INDEX_CONTRACT
    manifest_contract = HISTORY_MANIFEST_CONTRACT if history else MANIFEST_CONTRACT
    rows_key = 'source_rows' if history else 'rows'
    writer = _PrivateWriter()
    writer(str(folder), stem + '.json', review)
    raw = _read(folder / (stem + '.json'), limit=8_000_000, inherited=True)
    manifest = {'contract': manifest_contract, 'review_sha256': _sha(raw), 'review_bytes': len(raw),
                'source_pins': source_pins}
    writer(str(folder), stem + '_manifest.json', manifest)
    pin = _sha(_read(folder / (stem + '_manifest.json'), limit=16384, inherited=True))
    checked = _load_bundle(folder, pin, history=history)
    if checked != review:
        raise ValueError('FX_REVIEW_READBACK_MISMATCH')
    _no_links(index_root.parent)
    if not index_root.exists():
        index_root.mkdir()
        _secure_new(index_root, directory=True)
    _no_links(index_root)
    _acl(index_root)
    _write(index_root / (uuid.uuid4().hex + '.json'), {
        'contract': index_contract, 'registered_at': datetime.now(timezone.utc).isoformat(),
        'folder': folder.name, 'manifest_sha256': pin,
    }, protect=True)
    return {'status': review['status'], 'row_count': len(review[rows_key]), 'manifest_sha256': pin,
            'financial_import_allowed': False}


def _load_latest(*, history=False):
    """Read the latest registered review only after the caller selects review."""
    index_root = HISTORY_INDEX_ROOT if history else INDEX_ROOT
    index_contract = HISTORY_INDEX_CONTRACT if history else INDEX_CONTRACT
    _no_links(index_root)
    _acl(index_root)
    pins = []
    files = list(index_root.iterdir())
    if not 1 <= len(files) <= 256:
        raise ValueError('FX_REVIEW_INDEX_SIZE')
    for path in files:
        if not re.fullmatch(r'[0-9a-f]{32}\.json', path.name):
            raise ValueError('FX_REVIEW_INDEX_NAME')
        item = _parse(_read(path, limit=2048))
        if (not isinstance(item, dict) or set(item) != {'contract', 'registered_at', 'folder', 'manifest_sha256'}
                or item['contract'] != index_contract or not isinstance(item['folder'], str)
                or not isinstance(item['manifest_sha256'], str)
                or not re.fullmatch(r'[0-9a-f]{64}', item['manifest_sha256'])):
            raise ValueError('FX_REVIEW_INDEX_ENTRY')
        pins.append((_time(item['registered_at']), item))
    pins.sort(key=lambda row: row[0], reverse=True)
    if len(pins) > 1 and pins[0][0] == pins[1][0]:
        raise ValueError('FX_REVIEW_INDEX_AMBIGUOUS')
    latest = pins[0][1]
    folder = _folder(index_root.parent / 'record-rehearsals' / latest['folder'])
    if folder.name != latest['folder']:
        raise ValueError('FX_REVIEW_INDEX_FOLDER')
    return _load_bundle(folder, latest['manifest_sha256'], history=history)


def load_latest_fx_review():
    return _load_latest()


def load_latest_history_review():
    return _load_latest(history=True)


def main(argv=None):
    import json
    parser = _Parser(description=__doc__)
    parser.add_argument('--source', action='append', nargs=2, required=True, metavar=('FOLDER', 'SHA256'))
    parser.add_argument('--from-date', required=True)
    parser.add_argument('--to-date', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--apply', action='store_true')
    try:
        args = parser.parse_args(argv)
        if not args.apply:
            print(json.dumps({'status': 'PLAN_ONLY', 'source_count': len(args.source)}))
            return 0
        result = create_review(args.source, from_date=args.from_date, to_date=args.to_date, output=args.output)
    except Exception:
        print(json.dumps({'status': 'FAILED', 'error_code': 'FX_REVIEW_NOT_REGISTERED'}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
