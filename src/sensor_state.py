"""Map water-level readings to sensor state: NORMAL / WARNING / DANGER."""

WARNING_LEVEL_M = 2.0
DANGER_LEVEL_M = 3.0


def classify(water_level_m: float) -> str:
    if water_level_m >= DANGER_LEVEL_M:
        return "DANGER"
    if water_level_m >= WARNING_LEVEL_M:
        return "WARNING"
    return "NORMAL"