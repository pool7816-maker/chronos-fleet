"""Explicit opt-in writer; registered v11, frozen calculator, live same-run lease.

No scheduler/UI hook or lease acquisition. Actual DB apply/automatic activation
is outside development authorization and must be reviewed separately.
"""
from research_observations import ResearchError
from schema_migrations import inspect_schema
import annex_writer as v1_writer
import annex_generation_schema as schema
import annex_generation_history as history
from annex_generation_runtime import verify_bundle


def publish_shadow(con,candidate,token,bundle,pin=None,verified=None,*,deadline=None):
    runtime=candidate["runtime_sha256"]
    frozen=verify_bundle(bundle,runtime)
    if frozen["payload"]["generation"]!=candidate["generation"]:
        raise ResearchError("AGOP_ARCHIVE_GENERATION_MISMATCH")
    def guard(active,b,limit):
        history._budget(limit)
        status=inspect_schema(active)
        if not status.compatible or status.current_version<schema.VERSION or schema.VERSION in status.pending_versions:
            raise ResearchError("AGOP_WRITER_MIGRATION_REQUIRED")
        runs=b["payload"]["raw"]["rows"]["collection_run"]
        if not runs or runs[0][4] not in ("ok","degraded"):
            raise ResearchError("AGOP_WRITER_COMPLETED_RUN_REQUIRED")
        result=v1_writer._writer_guard(active,b,token,deadline=limit)
        verify_bundle(bundle,runtime)
        history._budget(limit)
        return result
    return history._publish(con,candidate,guard,pin,verified,deadline=deadline)
