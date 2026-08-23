from database import (
    load_satellite_asset_metadata,
    satellite_theme_map,
    upsert_satellite_asset_metadata,
)


def test_satellite_metadata_is_audited_and_drives_theme_map(temp_db):
    with temp_db.conn() as con:
        saved = upsert_satellite_asset_metadata(
            con,
            ticker="nvda",
            concentration_group="AI 반도체",
            risk_exposure_tags=["NASDAQ", "AI", "AI"],
            external_evaluation_ref="company-eval/NVDA",
            external_evaluation_asof="2026-08-23",
            change_note="최초 등록",
        )
        con.commit()
        assert saved["ticker"] == "NVDA"
        assert con.execute(
            "SELECT COUNT(*) FROM satellite_asset_metadata_history "
            "WHERE ticker='NVDA'").fetchone()[0] == 1

    rows = load_satellite_asset_metadata()
    assert rows[0]["risk_exposure_tags"] == ["AI", "NASDAQ"]
    assert satellite_theme_map() == {"NVDA": "AI 반도체"}


def test_unclassified_satellite_is_saved_but_not_used_as_theme_evidence(temp_db):
    with temp_db.conn() as con:
        saved = upsert_satellite_asset_metadata(
            con, ticker="CRWD", concentration_group="",
            change_note="실제 체결 우선 기록")
        con.commit()
    assert saved["classification_status"] == "UNCLASSIFIED"
    assert satellite_theme_map() == {}
