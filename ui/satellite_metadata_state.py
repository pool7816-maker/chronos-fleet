"""Stable widget identity tied to the saved metadata, not just the ticker."""
import hashlib
import json


def metadata_revision(metadata: dict) -> str:
    fields = (
        "concentration_group", "risk_exposure_tags", "external_evaluation_ref",
        "external_evaluation_asof", "classification_status", "updated_at",
    )
    payload = {field: metadata.get(field) for field in fields}
    return hashlib.sha256(json.dumps(
        payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:20]


def metadata_widget_key(prefix: str, ticker: str, metadata: dict) -> str:
    return f"{prefix}_{ticker or 'new'}_{metadata_revision(metadata)}"
