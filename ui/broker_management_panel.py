"""증권사 대사와 수집 상태를 명시적 조회 버튼으로 여는 관리 화면."""


def render_broker_management_panel() -> None:
    from broker_collection_review import load_broker_collection_review
    from broker_review_store import load_latest_review, load_latest_trade_candidates
    from broker_rollforward_store import load_latest_fx_review, load_latest_history_review
    from broker_sync_review import load_sync_review
    from broker_sync_snapshot import load_account_snapshot
    from server_monitor import read_broker_status
    from ui.broker_candidate_panel import render_broker_candidate_panel
    from ui.broker_collection_panel import render_broker_collection_panel
    from ui.broker_fx_review_panel import render_broker_fx_review_panel
    from ui.broker_history_reconciliation_panel import render_broker_history_reconciliation_panel
    from ui.broker_review_panel import render_broker_review_panel
    from ui.broker_sync_panel import render_broker_sync_panel

    render_broker_review_panel(load_review=load_latest_review)
    render_broker_candidate_panel(load_candidates=load_latest_trade_candidates)
    render_broker_fx_review_panel(load_review=load_latest_fx_review)
    render_broker_history_reconciliation_panel(load_review=load_latest_history_review)
    render_broker_collection_panel(
        load_review=load_broker_collection_review, load_monitor=read_broker_status,
    )
    render_broker_sync_panel(load_review=load_sync_review, load_accounts=load_account_snapshot)
