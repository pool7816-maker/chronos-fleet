"""Loss-declared consultation projection. Never a canonical order packet."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from advisor.contracts import canonical_json


def database_stamp() -> str:
    """Conservative DB/WAL file change guard, not a whole-database snapshot proof."""
    from database import require_database_path
    from chronos_mcp.research import RecordChanged
    path = Path(require_database_path())
    parts = []
    try:
        for item in (path, Path(str(path) + '-wal')):
            try:
                value = item.stat()
                parts.append((value.st_size, value.st_mtime_ns))
            except FileNotFoundError:
                if item == path:
                    raise
                parts.append(None)
    except OSError as exc:
        raise RecordChanged('DATA_VERSION_UNAVAILABLE: start a new decision session') from exc
    return sha256(canonical_json(parts).encode()).hexdigest()


def project_packet(packet: dict) -> dict:
    """Copy canonical facts, omit duplicate plans/inactive essays, disclose omissions."""
    p = deepcopy(packet)
    authority = p.get('authority') or {}
    for role in ('production', 'destination'):
        if isinstance(authority.get(role), dict):
            authority[role].pop('actions', None)
    authority.pop('activation_checks', None)
    portfolio = p.get('portfolio') or {}
    portfolio.pop('risk_budget', None)
    portfolio.pop('deep_buy_ammo', None)
    tactics = p.get('tactics') or {}
    catalog = tactics.pop('catalog', [])
    tactics['active_details'] = [row for row in catalog if row.get('active')]
    tactics['states'] = [{key: row.get(key) for key in ('id', 'label', 'active')}
                         for row in catalog]
    execution = p.get('execution') or {}
    return {
        'schema_version': 'chronos.consultation_summary.v1',
        'source_packet_identity': p.get('identity'),
        'authority': authority, 'portfolio': portfolio,
        'market': p.get('market'), 'tactics': tactics,
        'data_quality': p.get('data_quality'), 'time_basis': p.get('time_basis'),
        'methodology': p.get('methodology'),
        'execution_status': {key: execution.get(key) for key in (
            'state', 'production_gate', 'plan_diagnostic')},
        'execution_authority': False, 'orders_enabled': False,
        'omitted': ['canonical plans and order quantities', 'activation check detail',
                    'risk budget detail', 'ammo snapshot', 'inactive tactic essays',
                    'transition projections', 'full methodology and trade history'],
        'detail_recovery': 'Use same-session purpose tools or context_mode=full; never infer omitted values.',
    }


def journal_reference(profile: str, include_notes: bool) -> dict:
    from advisor.native_context import _journal_context
    scaffold, sources, blocks, excluded = _journal_context(profile, include_notes)
    return {'profile': profile, 'sources': sources, 'excluded': excluded,
            'text': scaffold + '\n\n' + '\n\n'.join(b['text'] for b in blocks),
            'authority': 'LOWER_PRIORITY_REFERENCE', 'whole_documents_read': False}
