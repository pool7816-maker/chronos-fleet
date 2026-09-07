import pytest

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


def test_review_placeholder_is_not_confirmed_concentration_evidence(temp_db):
    with temp_db.conn() as con:
        saved = upsert_satellite_asset_metadata(
            con,
            ticker="WMT",
            concentration_group="OTHER_REVIEW",
            risk_exposure_tags=["CONSUMER_CYCLE"],
            change_note="산업군 선택 전 임시 보존",
        )
        con.commit()

    assert saved["classification_status"] == "UNCLASSIFIED"
    rows = load_satellite_asset_metadata()
    assert rows[0]["classification_status"] == "UNCLASSIFIED"
    assert satellite_theme_map() == {}


def test_legacy_confirmed_review_placeholder_is_downgraded_on_read(temp_db):
    with temp_db.conn() as con:
        upsert_satellite_asset_metadata(
            con, ticker="WMT", concentration_group="OTHER_REVIEW")
        con.execute(
            "UPDATE satellite_asset_metadata SET classification_status='CONFIRMED' "
            "WHERE ticker='WMT'"
        )
        con.commit()

    row = load_satellite_asset_metadata()[0]
    assert row["stored_classification_status"] == "CONFIRMED"
    assert row["classification_status"] == "UNCLASSIFIED"
    assert satellite_theme_map() == {}


def test_known_labels_are_stored_as_codes_and_legacy_labels_share_one_cap_bucket(
    temp_db,
):
    with temp_db.conn() as con:
        saved = upsert_satellite_asset_metadata(
            con,
            ticker="GOOGL",
            concentration_group="AI 플랫폼·인프라",
            risk_exposure_tags=["AI·인공지능", "환율"],
        )
        upsert_satellite_asset_metadata(
            con,
            ticker="NVDA",
            concentration_group="AI_PLATFORM_INFRA",
            risk_exposure_tags=["AI"],
        )
        con.commit()

    assert saved["concentration_group"] == "AI_PLATFORM_INFRA"
    assert saved["risk_exposure_tags"] == ["AI", "FX"]
    assert satellite_theme_map() == {
        "GOOGL": "AI_PLATFORM_INFRA",
        "NVDA": "AI_PLATFORM_INFRA",
    }

    with temp_db.conn() as con:
        con.execute(
            "UPDATE satellite_asset_metadata SET concentration_group=? "
            "WHERE ticker='GOOGL'",
            ("AI 플랫폼·인프라",),
        )
        con.commit()
    assert satellite_theme_map() == {
        "GOOGL": "AI_PLATFORM_INFRA",
        "NVDA": "AI_PLATFORM_INFRA",
    }


def test_new_nonstandard_external_evaluation_date_is_rejected(temp_db):
    with temp_db.conn() as con:
        with pytest.raises(ValueError, match="기존 DB 값을 그대로"):
            upsert_satellite_asset_metadata(
                con, ticker="NVDA", concentration_group="AI_SEMICONDUCTOR",
                external_evaluation_asof="2026/08/23",
            )
    assert load_satellite_asset_metadata() == []


def test_exact_existing_legacy_external_evaluation_date_can_be_preserved(temp_db):
    with temp_db.conn() as con:
        upsert_satellite_asset_metadata(
            con, ticker="NVDA", concentration_group="AI_SEMICONDUCTOR",
        )
        con.execute(
            "UPDATE satellite_asset_metadata "
            "SET external_evaluation_asof='legacy-2026-Q2' WHERE ticker='NVDA'"
        )
        con.commit()

    with temp_db.conn() as con:
        saved = upsert_satellite_asset_metadata(
            con, ticker="NVDA", concentration_group="AI_SEMICONDUCTOR",
            external_evaluation_asof="legacy-2026-Q2",
            change_note="legacy value preserved",
        )
        con.commit()
    assert saved["external_evaluation_asof"] == "legacy-2026-Q2"

    with temp_db.conn() as con:
        with pytest.raises(ValueError, match="기존 DB 값을 그대로"):
            upsert_satellite_asset_metadata(
                con, ticker="NVDA", concentration_group="AI_SEMICONDUCTOR",
                external_evaluation_asof="legacy-2026-Q3",
            )
    assert load_satellite_asset_metadata()[0][
        "external_evaluation_asof"] == "legacy-2026-Q2"
