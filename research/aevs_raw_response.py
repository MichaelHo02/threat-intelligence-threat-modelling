"""Validate AEVS JSON before upstream missing-list defaults erase shape errors."""


def validate_stage_payload(raw, *, required_key):
    """Return original payload plus status; preserve explicit empty lists as valid."""
    if not isinstance(raw, dict):
        return {"success": False, "error": "Stage payload must be a JSON object"}
    if required_key not in raw:
        return {"success": False, "error": f"Missing required key: {required_key}"}
    if not isinstance(raw[required_key], list):
        return {"success": False, "error": f"Required key is not a list: {required_key}"}
    return {"success": True, "error": None, "payload": raw}
