import json


def error_of(exception: Exception) -> tuple[str, str | None]:
    """Reads errorCode and errorMessage from the body of a complead ApiException; a body without them is "rejected"."""
    try:
        parsed = json.loads(exception.body)
    except (TypeError, ValueError):
        return "rejected", None
    if not isinstance(parsed, dict) or not parsed.get("errorCode"):
        return "rejected", None
    return parsed["errorCode"], parsed.get("errorMessage")
