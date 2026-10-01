"""Explicit local research runner. Dry-run default; never connects DB/network."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from research_artifacts import build_zip, read_observation_zip
from research_observations import MAX_BYTES, read_json
from research_replay import run_experiment


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", type=Path)
    parser.add_argument("--output", type=Path, help="New ZIP path; existing file is never overwritten")
    parser.add_argument("--observation-zip", type=Path, help="Prior observation archive, if the experiment binds its hash")
    parser.add_argument("--apply", action="store_true", help="Explicitly create the requested ZIP")
    args = parser.parse_args(argv)
    if args.apply and args.output is None:
        parser.error("--apply requires --output")
    try:
        with args.experiment.open("rb") as stream:
            spec = read_json(stream.read(MAX_BYTES + 1))
        sources = observation = None
        if args.observation_zip is not None:
            with args.observation_zip.open("rb") as stream:
                sources, observation = read_observation_zip(stream.read(MAX_BYTES + 1))
        result = run_experiment(spec, observation=observation)
        raw = build_zip(sources=sources, observation=observation, experiment=spec, result=result)
        if args.apply:
            # Exclusive creation prevents overwriting an earlier observation/result.
            with args.output.open("xb") as stream:
                stream.write(raw)
        print(json.dumps({"status": "EXPORTED" if args.apply else "DRY_RUN",
                          "result_sha256": result["sha256"], "writes": args.apply,
                          "production_comparator_certified": False,
                          "metrics": {k: v["metrics"] for k, v in result["payload"]["results"].items()}},
                         ensure_ascii=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print(json.dumps({"status": "FAILED", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
