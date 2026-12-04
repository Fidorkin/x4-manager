"""Validate approved partial dictionaries without installing or activating them."""
import json
from pathlib import Path

MAX_BYTES = 256 * 1024
LANGUAGES = frozenset(("lv", "lt", "et", "de", "fr", "es", "pl", "uk"))

def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_key")
        result[key] = value
    return result

def validate_pack(raw, language, base):
    if language not in LANGUAGES or not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise ValueError("invalid_language_pack")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    if not isinstance(data, dict) or not data:
        raise ValueError("invalid_language_pack")
    for key, value in data.items():
        if key not in base or not isinstance(value, str) or not value.strip() or len(value) > 500:
            raise ValueError("invalid_translation")
        if any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in value):
            raise ValueError("invalid_translation")
    return {"language": language, "translated": len(data), "total": len(base),
            "translations": {**base, **data}}

def preview_pack(raw, language):
    base = json.loads((Path(__file__).resolve().parents[1] / "static/locales/en.json").read_text(encoding="utf-8"))
    return validate_pack(raw, language, base)
