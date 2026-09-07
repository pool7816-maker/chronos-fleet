from satellite_taxonomy import (
    CONCENTRATION_GROUPS,
    RISK_EXPOSURE_TAGS,
    build_satellite_group_view,
    canonical_group_code,
    canonical_risk_tags,
    concentration_group_description,
    concentration_group_label,
    concentration_group_option_label,
    concentration_group_options,
    is_concentration_group_evidence,
    recommended_classification,
    risk_tag_option_label,
    risk_tag_options,
)


def test_taxonomy_codes_and_labels_are_unique():
    assert len({item.code for item in CONCENTRATION_GROUPS}) == len(CONCENTRATION_GROUPS)
    assert len({item.label for item in CONCENTRATION_GROUPS}) == len(CONCENTRATION_GROUPS)
    assert len({item.code for item in RISK_EXPOSURE_TAGS}) == len(RISK_EXPOSURE_TAGS)
    assert len({item.label for item in RISK_EXPOSURE_TAGS}) == len(RISK_EXPOSURE_TAGS)
    assert len(CONCENTRATION_GROUPS) >= 25
    assert all(item.family and item.description for item in CONCENTRATION_GROUPS)
    assert all(item.family and item.description for item in RISK_EXPOSURE_TAGS)


def test_known_korean_labels_are_normalized_but_unknown_legacy_values_are_preserved():
    assert canonical_group_code("AI 플랫폼·인프라") == "AI_PLATFORM_INFRA"
    assert concentration_group_label("AI_PLATFORM_INFRA") == "AI 플랫폼·인프라"
    assert "과거 임의 그룹" in concentration_group_options("과거 임의 그룹")
    assert concentration_group_label("과거 임의 그룹") == "기존 분류 · 과거 임의 그룹"
    assert concentration_group_option_label("SEMICONDUCTOR") == "기술 〉 반도체"
    assert "설계·제조" in concentration_group_description("SEMICONDUCTOR")
    assert risk_tag_option_label("FX") == "공통 〉 환율"


def test_risk_tag_options_preserve_legacy_and_deduplicate_labels():
    assert canonical_risk_tags(["AI·인공지능", "AI", "옛 태그", "옛 태그"]) == [
        "AI", "옛 태그"
    ]
    assert "옛 태그" in risk_tag_options(["옛 태그"])
    assert risk_tag_options([], ["FX", "CONSUMER_STAPLES"])[:2] == [
        "CONSUMER_STAPLES", "FX"
    ]


def test_current_holding_recommendations_use_valid_taxonomy_codes():
    for ticker in ("CRWD", "GOOGL", "ISRG", "NVDA", "WMT"):
        recommendation = recommended_classification(ticker)
        assert recommendation["group"] in {item.code for item in CONCENTRATION_GROUPS}
        assert set(recommendation["risk_tags"]) <= {item.code for item in RISK_EXPOSURE_TAGS}


def test_wmt_recommendation_is_broad_retail_and_nonempty_secondary_exposure():
    recommendation = recommended_classification("wmt")
    assert recommendation["group"] == "CONSUMER_STAPLES_RETAIL"
    assert set(recommendation["risk_tags"]) == {
        "ECOMMERCE_OMNICHANNEL", "CONSUMER_CYCLE", "SUPPLY_CHAIN", "FX"
    }
    assert concentration_group_label(recommendation["group"]) == "종합·식료품 소매"
    assert recommendation["source_url"].startswith("https://www.sec.gov/")
    assert concentration_group_options(
        "OTHER_REVIEW", recommendation["group"]
    )[:2] == ["", "CONSUMER_STAPLES_RETAIL"]


def test_review_placeholder_never_counts_as_concentration_evidence():
    assert not is_concentration_group_evidence("")
    assert not is_concentration_group_evidence("OTHER_REVIEW")
    assert is_concentration_group_evidence("CONSUMER_STAPLES_RETAIL")


def test_satellite_group_view_groups_confirmed_and_exposes_caps():
    view = build_satellite_group_view(
        weights_pct={"GOOGL": 1.25, "NVDA": 1.75, "CRWD": 2.10, "QLD": 28.0},
        metadata_rows=[
            {
                "ticker": "GOOGL",
                "concentration_group": "AI_PLATFORM_INFRA",
                "classification_status": "CONFIRMED",
                "risk_exposure_tags": ["AI", "DIGITAL_ADS"],
            },
            {
                "ticker": "NVDA",
                "concentration_group": "AI 플랫폼·인프라",
                "classification_status": "CONFIRMED",
                "risk_exposure_tags": ["AI", "SEMICONDUCTOR"],
            },
            {
                "ticker": "CRWD",
                "concentration_group": "",
                "classification_status": "UNCLASSIFIED",
                "risk_exposure_tags": [],
            },
        ],
        satellite_tickers=["GOOGL", "NVDA", "CRWD"],
    )

    assert view["total_pct"] == 5.1
    assert view["unclassified_tickers"] == ["CRWD"]
    assert view["individual_breaches"] == ["CRWD"]
    assert view["group_breaches"] == []
    ai_group = next(row for row in view["groups"] if row["group_key"] == "AI_PLATFORM_INFRA")
    assert ai_group["weight_pct"] == 3.0
    assert ai_group["group_headroom_pct"] == 1.0
    assert ai_group["tickers"] == ["GOOGL", "NVDA"]


def test_satellite_group_view_flags_group_breach_without_total_cap():
    view = build_satellite_group_view(
        weights_pct={"GOOGL": 2.0, "NVDA": 2.1, "ISRG": 1.0},
        metadata_rows=[
            {
                "ticker": ticker,
                "concentration_group": group,
                "classification_status": "CONFIRMED",
                "risk_exposure_tags": [],
            }
            for ticker, group in (
                ("GOOGL", "AI_PLATFORM_INFRA"),
                ("NVDA", "AI_PLATFORM_INFRA"),
                ("ISRG", "HEALTHCARE_ROBOTICS"),
            )
        ],
        satellite_tickers=["GOOGL", "NVDA", "ISRG"],
    )

    assert view["total_pct"] == 5.1
    assert view["group_breaches"] == ["AI_PLATFORM_INFRA"]
    assert "total_cap_pct" not in view


def test_satellite_group_view_keeps_other_review_out_of_confirmed_cap_groups():
    view = build_satellite_group_view(
        weights_pct={"WMT": 0.6},
        metadata_rows=[{
            "ticker": "WMT",
            "concentration_group": "OTHER_REVIEW",
            "classification_status": "CONFIRMED",
            "risk_exposure_tags": ["CONSUMER_CYCLE"],
        }],
        satellite_tickers=["WMT"],
    )

    assert view["unclassified_tickers"] == ["WMT"]
    assert view["review_tickers"] == ["WMT"]
    assert view["group_breaches"] == []
    assert view["groups"][0]["status"] == "재검토"
    assert view["groups"][0]["group_cap_pct"] is None
