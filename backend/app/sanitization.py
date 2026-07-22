from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any


_SENSITIVE_KEY_MARKERS = (
    "authorization",
    "authheader",
    "apikey",
    "credential",
    "password",
    "secret",
    "privatekey",
    "seedphrase",
)


def _is_sensitive_key(key: object) -> bool:
    if not isinstance(key, str):
        return False
    normalized = "".join(character for character in key.lower() if character.isalnum())
    if normalized == "token":
        return False
    return normalized.endswith("token") or any(
        marker in normalized for marker in _SENSITIVE_KEY_MARKERS
    )


def sanitize_payload(value: Any) -> Any:
    """Return JSON-compatible evidence without credentials or object representations."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        try:
            return sanitize_payload(model_dump(mode="json"))
        except (TypeError, ValueError):
            return None
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Enum):
        return sanitize_payload(value.value)
    if isinstance(value, dict):
        return {
            str(key): sanitize_payload(item)
            for key, item in value.items()
            if not _is_sensitive_key(key)
        }
    if isinstance(value, (list, tuple)):
        return [sanitize_payload(item) for item in value]
    return None
