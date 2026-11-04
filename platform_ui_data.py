"""Server presentation projections; no I/O on import, no new strategy arithmetic."""
from datetime import date
import re

from numeric_utils import finite_or_none


def record_writer_available():
    """Read host policy only; this does not acquire a lease or test a write."""
    import os
    from database import require_database_target
    from host_config import load
    from collect_lease import is_primary_writer
    from write_authority import permitted
    settings=load()
    forced=os.environ.get("CHRONOS_FORCE_READ_ONLY","").strip().lower() in {"1","true","yes","on"}
    if forced or not permitted("API") or (settings and settings["host_role"]!="PRIMARY"):
        return False
    return require_database_target().mode!="shared" or is_primary_writer()


def form_options():
    from external_intelligence import REPORT_SOURCES, REPORT_TYPES, MAX_REPORT_CHARS
    from platform_external_commands import ARCHIVE_VIEWS
    from period_document_store import PERIOD_TYPES
    from manual_observations import INDICATORS
    from manual_source_review import MAX_TEXT_BYTES, supported_indicators
    from analyzers.user_constraints import (
        COST_FIELDS, RISK_FIELDS, RISK_MODE_OPTIONS, COST_LABELS, RISK_LABELS, MODE_LABELS,
        MODE_ORDER, default_user_constraints, NUMERIC_REQUIRED_MODES, MODE_EMPTY_VALUES, VALUE_RANGES,
    )
    from analyzers.performance_periods import PERIOD_OPTIONS
    from config import ADAPTIVE_GROWTH_POLICY
    from decision_journal import INTENTIONS, TIMINGS, GRADES, METRICS, LINK_OPERATIONS
    from record_taxonomy import TRADE_TYPES, TRADE_ACTIONS, CASH_ADJUSTMENTS, COMMAND_TYPES, EXTERNAL_CASH_DIRECTIONS, SATELLITE_STATUSES, TRADE_LEG_LABELS, AMMO_CLOSE_REASONS
    from research_topics import topic_options
    from database import kst_today
    from satellite_taxonomy import concentration_group_options, concentration_group_option_label, risk_tag_options, risk_tag_option_label
    pairs = lambda values: [{"code":code,"label":label} for code,label in values.items()]
    return {"strategy_name":ADAPTIVE_GROWTH_POLICY["display_name_kr"],"today":kst_today().isoformat(),
        "external_archive":{"sources":pairs(REPORT_SOURCES),"types":pairs(REPORT_TYPES),
                            "views":pairs(ARCHIVE_VIEWS),"max_chars":MAX_REPORT_CHARS},
        "document_periods":pairs(PERIOD_TYPES),
        "manual_indicators":[{"code":code,**spec} for code,spec in INDICATORS.items()],
        "manual_source_review":{"indicators":[s.keyword for s in supported_indicators()],"max_text_bytes":MAX_TEXT_BYTES},
        "constraint_fields":{"costs":[{"code":k,"label":COST_LABELS[k],"minimum":VALUE_RANGES[k][0],"maximum":VALUE_RANGES[k][1]} for k in COST_FIELDS],
            "risks":[{"code":k,"label":RISK_LABELS[k],"minimum":VALUE_RANGES[k][0],"maximum":VALUE_RANGES[k][1],"modes":[{"code":m,"label":MODE_LABELS[m],"requires_number":m in NUMERIC_REQUIRED_MODES,"empty_value":MODE_EMPTY_VALUES.get(m)} for m in MODE_ORDER if m in RISK_MODE_OPTIONS[k]]} for k in RISK_FIELDS],
            "defaults":default_user_constraints()},
        "review_grades":pairs(GRADES),"review_metrics":pairs(METRICS),"link_operations":pairs(LINK_OPERATIONS),
        "periods":pairs(dict(PERIOD_OPTIONS)),"trade_types":pairs(TRADE_TYPES),
        "cash_adjustments":pairs(CASH_ADJUSTMENTS),"intentions":pairs(INTENTIONS),"timings":pairs(TIMINGS),
        "topics":topic_options(),"actions":pairs(TRADE_ACTIONS),
        "command_types":pairs(COMMAND_TYPES),"cash_directions":pairs(EXTERNAL_CASH_DIRECTIONS),
        "satellite_statuses":pairs(SATELLITE_STATUSES),"trade_legs":pairs(TRADE_LEG_LABELS),"ammo_close_reasons":pairs(AMMO_CLOSE_REASONS),
        "satellite_groups":[{"code":v,"label":concentration_group_option_label(v)} for v in concentration_group_options()],
        "satellite_risk_tags":[{"code":v,"label":risk_tag_option_label(v)} for v in risk_tag_options()]}


def briefing_view(snapshot):
    from analyzers.portfolio_policy_view import build_portfolio_policy_evidence
    stored = snapshot.get("portfolio") or {}
    packet = snapshot.get("packet") or {}
    evidence = build_portfolio_policy_evidence(stored.get("daily_rows") or [],policy_snapshot=snapshot.get("policy") or {})
    ready = (evidence.get("status")=="OK" and stored.get("found") and not stored.get("dirty")
             and stored.get("integrity_ok") and stored.get("source_revision")==snapshot["record_state"]["trade_revision"])
    saved = {row["ticker"]:row for row in stored.get("daily_rows",[])}
    bands = {row["ticker"]:row for row in evidence.get("holdings",[])}
    holdings = []
    for item in (packet.get("portfolio") or {}).get("holdings",[]):
        ticker = item["ticker"]
        daily, band = saved.get(ticker,{}), bands.get(ticker,{})
        matched = ready and daily.get("shares")==item.get("shares") and bool(item.get("price_asof"))
        holdings.append({"ticker":ticker,"shares":item.get("shares"),"avg_cost_usd":item.get("avg_cost_usd"),
            "price_usd":item.get("price_usd"),"price_date":item.get("price_asof"),
            "value_usd":item.get("market_value_usd") if ready else None,
            "weight_pct":band.get("current_pct") if ready else None,
            "target_pct":band.get("target_pct") if ready else None,
            "is_satellite":band.get("is_satellite") if ready else None,
            "pnl_usd":finite_or_none(daily.get("pnl_usd")) if matched else None,
            "pnl_pct":finite_or_none(daily.get("pnl_pct")) if matched else None,
            "daily_pct":finite_or_none(daily.get("daily_ret_pct")) if matched else None,
            "mdd_pct":finite_or_none(daily.get("mdd_from_peak")) if matched else None})
    pnl_complete = ready and holdings and all(h["pnl_usd"] is not None for h in holdings)
    changes = [h["daily_pct"] for h in holdings]
    valid_changes = [v for v in changes if v is not None]
    cash = (packet.get("portfolio") or {}).get("cash") or {}
    quality = packet.get("data_quality") or {}
    findings = (quality.get("health") or {}).get("findings") or []
    return {"state":"AVAILABLE" if ready else "PENDING", "portfolio_date":stored.get("date"),
        "price_date":stored.get("price_asof"),"total_usd":evidence.get("total_value_usd") if ready else None,
        "cash_usd":cash.get("settled_available_usd"),
        "assets_usd":sum(finite_or_none(h["value_usd"]) or 0 for h in holdings) if ready else None,
        "pnl_usd":evidence.get("total_pnl_usd") if pnl_complete else None,
        "holdings":holdings,"holding_count":len(holdings),
        "daily_counts":{"up":sum(v>0 for v in valid_changes),"down":sum(v<0 for v in valid_changes),
            "flat":sum(v==0 for v in valid_changes),"unknown":len(changes)-len(valid_changes)},
        "market_label":(packet.get("market") or {}).get("label"),
        "market_state":(packet.get("market") or {}).get("market_state"),
        "findings":[{"title":f.get("title"),"summary":f.get("summary"),"severity":f.get("severity")} for f in findings],
        "source_dates":quality.get("source_as_of") or {},"actions_usable":quality.get("actions_usable") is True,
        "cash_reminder":((packet.get("portfolio") or {}).get("accounting") or {}).get("cash_reconciliation") or {},
        "generation_state":(packet.get("annex_generation") or {}).get("state"),
        "policy_version":(snapshot.get("policy") or {}).get("policy_version"),
        "band_rows":evidence.get("band_rows",[]) if ready else [],
        "notice":"평가손익은 현재 보유분 기준입니다. 실현손익·배당·세금과 계좌 전체 기간 성과는 별도입니다."}


def read_performance(query):
    """Same-snapshot stored-date reference. Account comparison remains uncertified."""
    from platform_api_core import readonly_snapshot, APIError, digest, _capability
    from analyzers.performance import load_fleet_returns, load_benchmark_returns, cumulative
    from analyzers.account_performance_coverage import read_coverage
    from analyzers.performance_periods import resolve_period, performance_years, slice_date_range
    from database import kst_today
    import pandas as pd
    allowed={"period","year","start","end"}
    if set(query)-allowed:
        raise APIError("INVALID_PERIOD","허용된 기간 선택을 확인하세요.",422)
    anchor = kst_today()
    with readonly_snapshot() as scope:
        con=scope.connection
        _capability(con)
        bounds=con.execute("SELECT MIN(date),MAX(date) FROM portfolio_daily_state WHERE date<=?",(anchor.isoformat(),)).fetchone()
        coverage_start=date.fromisoformat(bounds[0]) if bounds[0] else anchor
        try:
            code=query.get("period","RECENT_1Y")
            def iso(value):
                if value is None: return None
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value): raise ValueError("ISO 날짜를 확인하세요.")
                return date.fromisoformat(value)
            start,end=resolve_period(code,anchor=anchor,coverage_start=coverage_start,
                year=int(query["year"]) if "year" in query else None,
                custom_start=iso(query.get("start")),custom_end=iso(query.get("end")))
        except (ValueError,TypeError,OverflowError) as exc:
            raise APIError("INVALID_PERIOD",str(exc),422) from exc
        fleet=load_fleet_returns(con=con)
        benchmark=load_benchmark_returns("QQQ", con=con)
        common=pd.concat([fleet,benchmark],axis=1,join="inner").dropna().sort_index()
        common=slice_date_range(common,start,end)
        if len(common)>20000:
            raise APIError("PERIOD_TOO_LARGE","관측 조회 범위를 줄이세요.",422)
        valid=not common.empty
        curves=cumulative(common) if valid else common
        observations=[{"date":d.date().isoformat(),"fleet":float(row["fleet"]),"qqq":float(row["QQQ"])}
            for d,row in curves.iterrows()]
        account_coverage=read_coverage(con,start.isoformat(),end.isoformat())
        result={"contract":"chronos.platform.performance.v1","period":code,
            "requested_start":start.isoformat(),"requested_end":end.isoformat(),"anchor":anchor.isoformat(),
            "years":performance_years(coverage_start,anchor),"available_start":bounds[0],"available_end":bounds[1],
            "observed_start":common.index.min().date().isoformat() if valid else None,
            "observed_end":common.index.max().date().isoformat() if valid else None,
            "observation_count":len(common),"reference_state":"AVAILABLE" if valid else "EMPTY",
            "account_comparison_state":"UNVERIFIED","account_coverage":account_coverage,"points":observations,
            "reference_return_pct":float((curves["fleet"].iloc[-1]/100-1)*100) if valid else None,
            "qqq_reference_return_pct":float((curves["QQQ"].iloc[-1]/100-1)*100) if valid else None,
            "basis":"STORED_DATE_WEIGHT_RETURN_REFERENCE_NOT_ACCOUNT_TWR",
            "limitations":["저장일 기준 비중·가격 변화 합성입니다. 계좌 전체 수익률이 아닙니다.",
                "기존 합성은 0 변화일을 제외하고 자산 비중을 정규화합니다. 관측 사이 공백은 연속 자료 인증이 아닙니다.",
                "현금·입출금·수수료·배당·분할과 원본 가격일의 같은 계산 기준 검증이 남아 있습니다."],
            "external_network_used":False,"read_evidence_sha256":digest(scope.queries)}
    return result
