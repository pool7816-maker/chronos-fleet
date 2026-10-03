"""Same DB snapshot comparison; no production mutation, collection or order."""
from copy import deepcopy
import decision_evidence as evidence
from annex_quality_report import capture as capture_quality
from research_observations import digest,instant,ResearchError
from strategy_registry import LIVE_STRATEGY_POLICY

CONTRACT="chronos.annex_production_comparison.v1"


def compare_packet(packet, *, checkpoint=None):
    """Compare only validated identity/provenance; equality is not certification."""
    from advisor.contracts import validate_decision_packet
    validate_decision_packet(packet)
    production=packet["authority"]["production"]
    ref=packet.get("annex_shadow")
    observed=packet["market"].get("market_state")
    shadow_market_state=None
    if checkpoint is not None:
        if (not ref or checkpoint["sha256"]!=ref["checkpoint_sha256"]
                or digest(checkpoint["payload"])!=checkpoint["sha256"]):
            raise ResearchError("ANNEX_COMPARISON_CHECKPOINT_BINDING")
        shadow_market_state=checkpoint["payload"]["market_state"]
    state="UNAVAILABLE"
    if (production["policy_version"]==LIVE_STRATEGY_POLICY["policy_version"]
            and production["authority"] in ("PRODUCTION_TRANSITION","PRODUCTION_FULLY_LIVE")
            and packet["data_quality"]["level"] in ("ok","degraded") and ref
            and ref["state"]=="MATCH" and observed in ("Green","Amber","Orange","Red")
            and shadow_market_state in ("Green","Amber","Orange","Red")):
        state="SAME_STATE" if observed==shadow_market_state else "DIFFERENT_STATE"
    elif ref and ref["state"]=="BLOCKED_DATA":
        state="NOT_COMPARABLE_BLOCKED_DATA"
    elif ref and ref["state"]=="SOURCE_CHANGED":
        state="NOT_COMPARABLE_SOURCE_CHANGED"
    return {"comparison_state":state,"production_policy_version":production["policy_version"],
            "production_market_state":observed,"production_quality_level":packet["data_quality"]["level"],
            "shadow_market_state":shadow_market_state,"shadow_reference":deepcopy(ref),
            "packet_id":packet["identity"]["packet_id"],"packet_hash":packet["identity"]["packet_hash"],
            "production_state_alignment_certified":False,"execution_authority":False,"production_connected":False}


def capture(con,read_at):
    if not con.in_transaction:
        raise ResearchError("ANNEX_COMPARISON_TRANSACTION_REQUIRED")
    instant(read_at)
    quality=capture_quality(con,read_at)
    # Reuse the DB-only recording engine without inserting a decision/evidence.
    frozen=evidence.capture(con,event_id="read-only-shadow-comparison",question="shadow와 생산 판단의 읽기 전용 비교",
                            request={"kind":"REVIEW"},captured_at=read_at)
    packet=frozen["payload"]["packet"]
    ref=packet.get("annex_shadow")
    shadow=None
    if ref and ref["checkpoint_sha256"]:
        row=con.execute("SELECT sha256,payload_json FROM annex_shadow_checkpoint WHERE sha256=?",(ref["checkpoint_sha256"],)).fetchone()
        if row:
            from research_observations import read_json
            shadow={"sha256":row[0],"payload":read_json(row[1].encode())}
    body={"contract":CONTRACT,"read_at":read_at,"quality_report":quality,
          "comparison":compare_packet(packet,checkpoint=shadow),
          "evidence_sha256":frozen["sha256"],"evidence_source_readset_bytes":len(evidence.canonical_json(frozen["payload"]["source_readset"]).encode()),
          "scope":"SAME_DB_READ_SNAPSHOT_COMPARISON_ONLY","writes":False,
          "production_connected":False,"execution_authority":False}
    return {"payload":body,"sha256":digest(body)}
