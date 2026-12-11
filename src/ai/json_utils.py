import json
import re
from typing import Any


def parse_llm_json(raw: str, expect: type = dict) -> Any:
    """Extract and parse the first JSON object or array from LLM output safely."""
    cleaned = re.sub(r"```(?:json)?", "", str(raw)).strip()
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", cleaned)

    opener = "[" if expect is list else "{"
    start = cleaned.find(opener)
    if start == -1:
        return [] if expect is list else {}

    decoder = json.JSONDecoder(strict=False)
    try:
        parsed, _ = decoder.raw_decode(cleaned, start)
        if isinstance(parsed, expect):
            return parsed
    except json.JSONDecodeError:
        # Collapse literal newlines/tabs and retry once
        normalized = cleaned[start:].replace("\r\n", " ").replace("\n", " ").replace("\t", " ")
        parsed, _ = decoder.raw_decode(normalized)
        if isinstance(parsed, expect):
            return parsed

    return [] if expect is list else {}
