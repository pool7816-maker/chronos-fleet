"""Small, dependency-free redaction at display/log boundaries."""
import re
from urllib.parse import quote, quote_plus

_CREDENTIAL = re.compile(
    r"""(?ix)((?:api[_-]?key|x-goog-api-key|key|token|secret|authorization)
    [\s"']*[:=][\s"']*)(?:bearer\s+)?[^&\s"'<>},]+"""
)
_BEARER = re.compile(r"(?i)(bearer\s+)[^\s\"'<>},]+")


def redact_secrets(value, secrets=()) -> str:
    """Mask known values before truncation, plus credentials in URLs/headers."""
    text = str(value)
    for secret in sorted({str(s) for s in secrets if s}, key=len, reverse=True):
        for encoded in {secret, quote(secret, safe=""), quote_plus(secret)}:
            text = text.replace(encoded, "***")
    return _BEARER.sub(r"\1***", _CREDENTIAL.sub(r"\1***", text))
