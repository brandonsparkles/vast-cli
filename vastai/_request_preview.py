"""Display copies of request data for --explain and --curl."""

import json
import re
from urllib.parse import parse_qsl, urlencode, urlsplit

REDACTED = "<redacted>"
_CREDENTIAL_NAME = re.compile(
    r"auth|cookie|token|secret|password|passwd|passphrase|apikey|privatekey|"
    r"accesskey|sessionkey|credential|signature|verificationcode|recoverycode"
)
# These fields carry arbitrary secrets, even when they have no credential name.
_OPAQUE_FIELDS = {
    "args", "backupcode", "code", "command", "dockerloginpass", "entrypoint",
    "env", "environment", "environmentvariables", "extra", "imagelogin", "key",
    "launchargs", "login", "onstart", "onstartcmd", "pass", "sessionid", "sig", "value",
}


def _redact_field(name, value):
    normalized = re.sub(r"[^a-z0-9]", "", str(name).lower())
    if value is None:
        return None
    if normalized in _OPAQUE_FIELDS or _CREDENTIAL_NAME.search(normalized):
        return REDACTED
    return redact_preview_data(value)


def redact_preview_data(value):
    """Redact credentials and opaque command inputs in a display-only copy."""
    if isinstance(value, dict):
        return {name: _redact_field(name, item) for name, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_preview_data(item) for item in value]
    if isinstance(value, str):
        stripped = value.lstrip()
        if stripped.lower().startswith(("http://", "https://")):
            return redact_preview_url(stripped)
        if stripped.startswith(("{", "[")):
            # Search parameters can contain an already serialized JSON object.
            try:
                decoded = json.loads(value)
            except (ValueError, RecursionError):
                return value
            sanitized = redact_preview_data(decoded)
            if sanitized != decoded:
                return json.dumps(sanitized)
    return value


def redact_preview_url(url: str) -> str:
    """Strip URL user info and fragments, redact sensitive query values."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return REDACTED
    netloc = parts.netloc.rsplit("@", 1)[-1]
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    sanitized = [(name, _redact_field(name, value)) for name, value in pairs]
    query = parts.query if sanitized == pairs else urlencode(sanitized)
    if netloc == parts.netloc and query == parts.query and not parts.fragment:
        return url
    return parts._replace(netloc=netloc, query=query, fragment="").geturl()
