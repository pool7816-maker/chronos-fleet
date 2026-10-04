"""Generation/evidence envelope. Never overwrites the production packet or plan."""
from research_observations import ResearchError,digest,instant
from advisor.contracts import validate_decision_packet
from analyzers.execution_lineage import validate_execution_plan_identity
import annex_generation as generation
import annex_sources


def capture(source_con,journal_con,descriptor,evidence):
    if not source_con.in_transaction or not journal_con.in_transaction:
        raise ResearchError("AG_BINDING_OWNER_TRANSACTION")
    p=evidence["payload"]
    if digest(p)!=evidence["sha256"]:
        raise ResearchError("AG_BINDING_EVIDENCE_HASH")
    packet=p["packet"];validate_decision_packet(packet)
    plan=packet["execution"].get("plan")
    if plan and not validate_execution_plan_identity(plan)["valid"]:
        raise ResearchError("AG_BINDING_PLAN_HASH")
    head=generation.read(journal_con,descriptor)
    at=p["recorded_at"]
    raw=annex_sources.capture_raw(source_con,at)
    state="EMPTY";shadow=None
    if head:
        bp=head["batch"]["payload"]
        if instant(bp["decision_at"])>instant(at):raise ResearchError("AG_BINDING_FUTURE")
        if digest(raw)!=bp["raw_sha256"]:
            state="SOURCE_CHANGED"
        else:
            current=generation.batch(raw,at,descriptor)["payload"]["snapshot"]
            same=all(current[k]==bp["snapshot"][k] for k in ("quality","measurements","price_layer"))
            state="SOURCE_CHANGED" if not same else "BLOCKED_DATA" if head["checkpoint"]["payload"]["market_state"]=="BLOCKED_DATA" else "MATCH"
        shadow=head["checkpoint"]["payload"]["market_state"]
    production=packet["market"].get("market_state")
    comparable=(state=="MATCH" and shadow in ("Green","Amber","Orange","Red")
                and production in ("Green","Amber","Orange","Red")
                and packet["data_quality"]["level"] in ("ok","degraded"))
    body={"contract":"chronos.annex_generation_evidence_reference.v1",
          "scope":"TEMPORARY_GENERATION_SAME_SOURCE_PRODUCTION_PACKET_REFERENCE",
          "read_at":at,"generation_sha256":descriptor["sha256"],
          "event_sha256":head["event_sha256"] if head else None,
          "checkpoint_sha256":head["checkpoint"]["sha256"] if head else None,
          "raw_sha256":digest(raw),"evidence_sha256":evidence["sha256"],
          "packet_id":packet["identity"]["packet_id"],"packet_hash":packet["identity"]["packet_hash"],
          "plan_id":plan["plan_id"] if plan else None,"plan_hash":plan["plan_hash"] if plan else None,
          "state":state,"production_market_state":production,"shadow_market_state":shadow,
          "comparison":"SAME_STATE" if comparable and shadow==production else "DIFFERENT_STATE" if comparable else "NOT_COMPARABLE_"+state,
          "production_packet_mutated":False,"production_connected":False,"execution_authority":False}
    return {"payload":body,"sha256":digest(body)}
