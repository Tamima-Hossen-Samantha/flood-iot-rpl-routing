"""Degradation scenarios: stable, single-link, all-links, sensor-death."""

from dodag import link_etx

SCENARIO = "sensor-death"              # change to: single-link | all-links | sensor-death
DEGRADE_TARGET = 17
DEGRADE_START_S = 60.0
DEGRADE_END_S = 180.0
DEGRADE_MULTIPLIER = 4.0
DEATH_TIME_S = 150.0


def _degradation_factor(now: float) -> float:
    if now < DEGRADE_START_S:
        return 1.0
    if now >= DEGRADE_END_S:
        return DEGRADE_MULTIPLIER
    f = (now - DEGRADE_START_S) / (DEGRADE_END_S - DEGRADE_START_S)
    return 1.0 + f * (DEGRADE_MULTIPLIER - 1.0)


def make_effective_etx(env, initial_parent: dict):
    """Returns a function that computes effective ETX given the current scenario."""
    def effective_etx(from_node, to_node) -> float:
        base = link_etx(from_node, to_node)
        now = env.now

        if SCENARIO == "stable":
            return base

        if SCENARIO == "single-link":
            if from_node.node_id == DEGRADE_TARGET:
                ip = initial_parent.get(DEGRADE_TARGET)
                if ip is not None and to_node.node_id == ip:
                    return base * _degradation_factor(now)
            return base

        if SCENARIO == "all-links":
            if from_node.node_id == DEGRADE_TARGET:
                return base * _degradation_factor(now)
            return base

        if SCENARIO == "sensor-death":
            if (from_node.node_id == DEGRADE_TARGET or
                to_node.node_id == DEGRADE_TARGET) and now >= DEATH_TIME_S:
                return 1000.0
            return base

        return base

    return effective_etx


def is_dead_by_scenario(node_id: int, now: float) -> bool:
    return (SCENARIO == "sensor-death"
            and node_id == DEGRADE_TARGET
            and now >= DEATH_TIME_S)


def describe() -> str:
    if SCENARIO == "stable":
        return "stable (no degradation)"
    if SCENARIO == "single-link":
        return (f"single-link (sensor {DEGRADE_TARGET} -> its initial parent "
                f"degrades {DEGRADE_START_S}-{DEGRADE_END_S}s x{DEGRADE_MULTIPLIER})")
    if SCENARIO == "all-links":
        return (f"all-links (all sensor {DEGRADE_TARGET} outgoing links degrade "
                f"{DEGRADE_START_S}-{DEGRADE_END_S}s x{DEGRADE_MULTIPLIER})")
    if SCENARIO == "sensor-death":
        return f"sensor-death (sensor {DEGRADE_TARGET} dies at t={DEATH_TIME_S}s)"
    return SCENARIO