"""Internal isolated worker. No SDK import/fetch before request/plan validation."""
from pathlib import Path
import sys


def main():
    if len(sys.argv) != 3:
        return 2
    root = Path(__file__).resolve().parent
    sys.path.insert(0, str(root))
    try:
        from research_session_acquisition import worker
        worker(sys.argv[1], sys.argv[2])
        return 0
    except Exception:
        # Never copy SDK exception details, URLs, cookies or environment values.
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
