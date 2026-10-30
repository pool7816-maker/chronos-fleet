"""Explicit, bounded anonymous AAII read. Not installed in collect_all or any UI."""
from datetime import datetime, timezone
import http.client
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urljoin, urlsplit

from collectors.aaii import AAIIError, MAX_BYTES, SOURCE_URL

_WORKER_ERRORS = frozenset({"REDIRECT_NOT_ALLOWED", "NETWORK_DEADLINE", "ACCESS_OR_HTTP_FAILURE",
                           "UNEXPECTED_CONTENT_TYPE", "UNEXPECTED_CONTENT_ENCODING", "SOURCE_SIZE_LIMIT",
                           "INCOMPLETE_SOURCE", "NETWORK_OR_TLS_FAILURE"})


def _read_public_html(*, connection_factory=http.client.HTTPSConnection, clock=time.monotonic):
    """One attempt, at most one same-URL redirect; no auth, cookies or proxies.

    403/429/challenge is a failure, never a reason to impersonate a browser.
    Only the fixed official result path is allowed. No caller-supplied URL.
    """
    started = clock()
    url = SOURCE_URL
    for attempt in range(2):
        if clock() - started >= 30:
            raise AAIIError("NETWORK_DEADLINE")
        parts = urlsplit(url)
        if (parts.scheme != "https" or parts.netloc != "www.aaii.com"
                or parts.path != "/sentimentsurvey/sent_results" or parts.query or parts.fragment):
            raise AAIIError("REDIRECT_NOT_ALLOWED")
        connection = None
        try:
            connection = connection_factory(parts.hostname, timeout=min(5, max(0.01, 30 - (clock() - started))))
            connection.connect()
            remaining = 30 - (clock() - started)
            if remaining <= 0:
                raise AAIIError("NETWORK_DEADLINE")
            connection.sock.settimeout(min(15, remaining))
            connection.request("GET", parts.path, headers={"User-Agent": "Chronos-AAII-Candidate/1.0",
                                                           "Accept": "text/html", "Accept-Encoding": "identity"})
            remaining = 30 - (clock() - started)
            if remaining <= 0:
                raise AAIIError("NETWORK_DEADLINE")
            connection.sock.settimeout(min(15, remaining))
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if attempt or not location:
                    raise AAIIError("REDIRECT_NOT_ALLOWED")
                url = urljoin(url, location)
                continue
            if response.status != 200:
                raise AAIIError("ACCESS_OR_HTTP_FAILURE")
            if response.getheader("Content-Type", "").split(";", 1)[0].strip().lower() != "text/html":
                raise AAIIError("UNEXPECTED_CONTENT_TYPE")
            if response.getheader("Content-Encoding", "identity").lower() != "identity":
                raise AAIIError("UNEXPECTED_CONTENT_ENCODING")
            size = response.getheader("Content-Length")
            if size is not None and (not size.isdigit() or not 0 < int(size) <= MAX_BYTES):
                raise AAIIError("SOURCE_SIZE_LIMIT")
            raw = bytearray()
            while True:
                remaining = 30 - (clock() - started)
                if remaining <= 0:
                    raise AAIIError("NETWORK_DEADLINE")
                connection.sock.settimeout(min(15, remaining))
                block = response.read1(min(16384, MAX_BYTES + 1 - len(raw)))
                if not block:
                    break
                raw.extend(block)
                if len(raw) > MAX_BYTES:
                    raise AAIIError("SOURCE_SIZE_LIMIT")
            if clock() - started > 30:
                raise AAIIError("NETWORK_DEADLINE")
            if not raw or (size is not None and len(raw) != int(size)):
                raise AAIIError("INCOMPLETE_SOURCE")
            return bytes(raw), datetime.now(timezone.utc).isoformat()
        except AAIIError:
            raise
        except (OSError, http.client.HTTPException, ValueError, OverflowError):
            raise AAIIError("NETWORK_OR_TLS_FAILURE") from None
        finally:
            if connection is not None:
                connection.close()
    raise AAIIError("REDIRECT_NOT_ALLOWED")


def fetch_public_html(*, runner=subprocess.run):
    """Hard 40s worker limit includes DNS/TLS waits outside socket deadlines."""
    bootstrap = "import sys;sys.path.insert(0,sys.argv[1]);from collectors.aaii_transport import _worker;sys.exit(_worker())"
    try:
        result = runner([sys.executable, "-I", "-B", "-X", "utf8", "-c", bootstrap,
                         str(Path(__file__).resolve().parents[1])],
                        capture_output=True, timeout=40, check=False,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise AAIIError("NETWORK_WALL_TIMEOUT") from None
    except OSError:
        raise AAIIError("NETWORK_WORKER_UNAVAILABLE") from None
    if result.returncode:
        code = result.stderr.decode("ascii", errors="replace").strip()
        raise AAIIError(code if code in _WORKER_ERRORS else "NETWORK_WORKER_FAILED") from None
    if not isinstance(result.stdout, bytes) or not 0 < len(result.stdout) <= MAX_BYTES:
        raise AAIIError("SOURCE_SIZE_LIMIT")
    return result.stdout, datetime.now(timezone.utc).isoformat()


def _worker():
    try:
        raw, _ = _read_public_html()
        sys.stdout.buffer.write(raw)
        return 0
    except AAIIError as exc:
        sys.stderr.write(str(exc))  # Only local stable codes, never HTTP/helper output.
        return 1
