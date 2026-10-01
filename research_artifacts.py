"""Explicit offline ZIP exchange. In-memory by default; no discovery or background writes."""
from __future__ import annotations

import hashlib
from io import BytesIO
import zipfile
from research_observations import encode, digest, read_json, MAX_BYTES, ResearchError, SOURCES_CONTRACT, AXES, validate_sources, validate_observation
from research_replay import CONTRACT


def build_zip(*, sources=None, observation=None, experiment=None, result=None):
    items = {"README.txt": (
        "오프라인 연구 자료. 생산 전략·주문·DB 권한 없음.\n"
        "원천/vintage/시각은 사용자 제공이며 진위 미인증. 과거 복기와 당시 관찰을 구분.\n"
        "비교는 제공 일정의 USD·수수료/슬리피지 가정 실험이며 실제 v2 replay 인증 아님.\n"
        "결과 ZIP은 입력과 함께 보관. 사후 수정 시 새 ZIP으로 보관.\n").encode("utf-8")}
    for name, data in (("sources.json", sources), ("observation.json", observation),
                       ("experiment.json", experiment), ("result.json", result)):
        if data is not None:
            items[name] = encode(data)
    if observation is not None:
        if sources is None or observation.get("sha256") != hashlib.sha256(encode(observation["payload"])).hexdigest():
            raise ResearchError("RESEARCH_OBSERVATION_BINDING")
        if observation["payload"].get("input_sha256") != hashlib.sha256(encode(sources)).hexdigest():
            raise ResearchError("RESEARCH_SOURCE_BINDING")
        validate_observation(sources, observation)
    if result is not None:
        if experiment is None or result.get("sha256") != hashlib.sha256(encode(result["payload"])).hexdigest():
            raise ResearchError("RESEARCH_RESULT_BINDING")
        if result["payload"].get("input_sha256") != hashlib.sha256(encode(experiment)).hexdigest():
            raise ResearchError("RESEARCH_EXPERIMENT_BINDING")
    if experiment is not None and experiment.get("observation_sha256") is not None:
        if observation is None or experiment["observation_sha256"] != observation["sha256"]:
            raise ResearchError("RESEARCH_CHAIN_BINDING")
    if observation is not None and experiment is None and sum(map(len, items.values())) + 4000 > MAX_BYTES:
        raise ResearchError("RESEARCH_OBSERVATION_ARTIFACT_SIZE")
    manifest = {"contract": "chronos.research_artifact.v1", "authority": "RESEARCH_ONLY",
                "files": {name: {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
                          for name, raw in sorted(items.items())}}
    items["manifest.json"] = encode(manifest)
    stream = BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, raw in sorted(items.items()):
            archive.writestr(zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0)), raw)
    return stream.getvalue()


def example_sources():
    # Empty by design; no historical/current market values fabricated.
    return {"contract": SOURCES_CONTRACT, "records": [], "documents": []}


def example_experiment():
    """Small clearly synthetic fixture for users to learn the exchange schema."""
    schedules = [{"execute_on": "2020-01-02", "decided_at": "2020-01-01T20:00:00+00:00",
                  "information_cutoff": "2020-01-01T19:00:00+00:00", "weights": {"TEST": weight}}
                 for weight in (1.0, 0.5)]
    return {"contract": CONTRACT, "currency": "USD", "price_semantics": "ADJUSTED_CLOSE_RESEARCH",
            "initial_cash": 1000, "costs": {"commission_bps": 0, "slippage_bps": 0},
            "prices": [{"date": d, "close_at": d + "T21:00:00+00:00", "prices": {"TEST": p}}
                       for d, p in (("2020-01-02", 100), ("2020-01-03", 110), ("2020-01-06", 99))],
            "flows": {}, "oos_start": "2020-01-03",
            "price_source": {"reference": "SYNTHETIC_EXAMPLE_NOT_MARKET_DATA",
                             "retrieved_at": "2020-01-07T00:00:00+00:00", "vintage": "SYNTHETIC_V1"},
            "strategies": [
                {"id": identifier, "label": label, "role": role,
                 "definition": "합성 예시: 최초 배치 후 보유. 현재 v2 규칙 아님",
                 "frozen_at": "2020-01-01T18:00:00+00:00", "evidence_ref": "SYNTHETIC_EXAMPLE",
                 "schedule": [schedules[i]]}
                for i, (identifier, label, role) in enumerate((
                    ("control", "합성 기준 100%", "CONTROL"), ("candidate", "합성 후보 50%", "OPPORTUNITY")))]}



def read_observation_zip(raw):
    """No extraction/path traversal. Verify all bytes and bindings, not origin authenticity."""
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise ResearchError("RESEARCH_ZIP_SIZE")
    try:
        with zipfile.ZipFile(BytesIO(raw)) as archive:
            entries = archive.infolist()
            allowed = {"manifest.json", "README.txt", "sources.json", "observation.json"}
            names = [item.filename for item in entries]
            if set(names) != allowed or len(names) != len(allowed) or sum(i.file_size for i in entries) > MAX_BYTES:
                raise ResearchError("RESEARCH_ZIP_ENTRIES")
            contents = {name: archive.read(name) for name in names}
        manifest = read_json(contents["manifest.json"])
        if manifest.get("contract") != "chronos.research_artifact.v1" or set(manifest["files"]) != allowed - {"manifest.json"}:
            raise ResearchError("RESEARCH_ZIP_MANIFEST")
        for name, info in manifest["files"].items():
            if info != {"bytes": len(contents[name]), "sha256": hashlib.sha256(contents[name]).hexdigest()}:
                raise ResearchError("RESEARCH_ZIP_HASH")
        sources, observation = read_json(contents["sources.json"]), read_json(contents["observation.json"])
        validate_sources(sources)
        if (observation.get("sha256") != digest(observation["payload"])
                or observation["payload"].get("contract") != "chronos.opportunity_observation.v1"
                or observation["payload"].get("input_sha256") != digest(sources)):
            raise ResearchError("RESEARCH_ZIP_BINDING")
        validate_observation(sources, observation)
        return sources, observation
    except (ValueError, KeyError, TypeError, zipfile.BadZipFile, OSError, RuntimeError) as exc:
        raise ResearchError("RESEARCH_ZIP_INVALID") from exc
