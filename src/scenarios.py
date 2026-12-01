"""Degradation scenarios as explicit configuration objects.

A scenario is a ScenarioConfig value passed into sim.run(). There is no
module-level mutable state: two runs with different scenarios can happen in
the same process (dashboard, experiments) without reloading modules.

Actions:
  none           no degradation (the "stable" preset)
  weaken-parent  link target -> its INITIAL parent degrades linearly from
                 1x at start_s to multiplier at end_s, then stays at multiplier
  weaken-all     every outgoing link of target degrades the same way
  kill           target stops working at start_s (its links become unusable,
                 it generates nothing and drops whatever it holds)

Presets reproduce the four original scenarios exactly (target 17, 60..180 s,
x4.0, death at 150 s). The flood model (rising water + elevated alarm rate
at the target) is active for the two weaken presets, as before.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from dodag import link_etx

ACTIONS = ("none", "weaken-parent", "weaken-all", "kill")
PRESETS = ("stable", "single-link", "all-links", "sensor-death")

DEAD_LINK_ETX = 1000.0


@dataclass(frozen=True)
class ScenarioConfig:
    name: str = "stable"
    action: str = "none"
    target: int = 17
    start_s: float = 60.0
    end_s: float = 180.0
    multiplier: float = 4.0
    flood: bool = False          # rising-water + elevated-alarm model at target
    # Additional simultaneous events (dashboard "custom everything" mode).
    # Each is a ScenarioConfig with its own action/target/times; their nested
    # `extra` is ignored. Empty for all presets and the evaluation.
    extra: tuple = ()

    def __post_init__(self):
        if self.action not in ACTIONS:
            raise ValueError(f"unknown action {self.action!r}; expected one of {ACTIONS}")
        if self.action in ("weaken-parent", "weaken-all"):
            if self.end_s <= self.start_s:
                raise ValueError("end_s must be greater than start_s for weaken actions")
            if self.multiplier < 1.0:
                raise ValueError("multiplier must be >= 1.0")


def preset(name: str, target: int = 17) -> ScenarioConfig:
    """The four original scenarios, parameterised only by target sensor."""
    if name == "stable":
        return ScenarioConfig(name="stable", action="none", target=target)
    if name == "single-link":
        return ScenarioConfig(name="single-link", action="weaken-parent", target=target,
                              start_s=60.0, end_s=180.0, multiplier=4.0, flood=True)
    if name == "all-links":
        return ScenarioConfig(name="all-links", action="weaken-all", target=target,
                              start_s=60.0, end_s=180.0, multiplier=4.0, flood=True)
    if name == "sensor-death":
        return ScenarioConfig(name="sensor-death", action="kill", target=target,
                              start_s=150.0)
    raise ValueError(f"unknown preset {name!r}; expected one of {PRESETS}")


def custom(action: str, target: int, start_s: float, end_s: float = 180.0,
           multiplier: float = 4.0, flood: bool | None = None) -> ScenarioConfig:
    """User-defined scenario (dashboard Stage 2). Flood model defaults to on
    for weaken actions, matching the presets."""
    if flood is None:
        flood = action in ("weaken-parent", "weaken-all")
    return ScenarioConfig(name="custom", action=action, target=target,
                          start_s=float(start_s), end_s=float(end_s),
                          multiplier=float(multiplier), flood=flood)


def events(cfg: ScenarioConfig) -> tuple:
    """The primary event followed by any extra events."""
    return (cfg,) + tuple(cfg.extra)


def multi(event_list: list, name: str = "custom") -> ScenarioConfig:
    """Combine several single events into one scenario (first = primary)."""
    if not event_list:
        return ScenarioConfig(name=name, action="none")
    first = replace(event_list[0], name=name, extra=())
    return replace(first, extra=tuple(replace(e, extra=()) for e in event_list[1:]))


def degradation_factor(cfg: ScenarioConfig, now: float) -> float:
    if now < cfg.start_s:
        return 1.0
    if now >= cfg.end_s:
        return cfg.multiplier
    f = (now - cfg.start_s) / (cfg.end_s - cfg.start_s)
    return 1.0 + f * (cfg.multiplier - 1.0)


def _is_dead_one(cfg: ScenarioConfig, node_id: int, now: float) -> bool:
    return cfg.action == "kill" and node_id == cfg.target and now >= cfg.start_s


def is_dead(cfg: ScenarioConfig, node_id: int, now: float) -> bool:
    if not cfg.extra:
        return _is_dead_one(cfg, node_id, now)
    return any(_is_dead_one(e, node_id, now) for e in events(cfg))


def make_effective_etx(env, cfg: ScenarioConfig, initial_parent: dict):
    """Return f(from_node, to_node) -> true ETX at the current sim time.
    With extra events, a dead endpoint makes the link unusable; otherwise the
    weakening factors of all matching events multiply."""
    if cfg.extra:
        evs = events(cfg)

        def effective_multi(from_node, to_node) -> float:
            base = link_etx(from_node, to_node)
            now = env.now
            a, b = from_node.node_id, to_node.node_id
            factor = 1.0
            for e in evs:
                if e.action == "kill" and (a == e.target or b == e.target) and now >= e.start_s:
                    return DEAD_LINK_ETX
                if e.action == "weaken-parent" and a == e.target \
                        and b == initial_parent.get(e.target):
                    factor *= degradation_factor(e, now)
                elif e.action == "weaken-all" and a == e.target:
                    factor *= degradation_factor(e, now)
            return base * factor

        return effective_multi

    def effective_etx(from_node, to_node) -> float:
        base = link_etx(from_node, to_node)
        now = env.now
        a, b = from_node.node_id, to_node.node_id

        if cfg.action == "weaken-parent":
            if a == cfg.target and b == initial_parent.get(cfg.target):
                return base * degradation_factor(cfg, now)
            return base
        if cfg.action == "weaken-all":
            if a == cfg.target:
                return base * degradation_factor(cfg, now)
            return base
        if cfg.action == "kill":
            if (a == cfg.target or b == cfg.target) and now >= cfg.start_s:
                return DEAD_LINK_ETX
            return base
        return base

    return effective_etx


def flood_window(cfg: ScenarioConfig, lead_time_s: float) -> tuple[float, float] | None:
    """(start, end) of the flood event at the target, or None if no flood."""
    if not cfg.flood:
        return None
    return (cfg.start_s - lead_time_s, cfg.end_s)


def flood_windows(cfg: ScenarioConfig, lead_time_s: float) -> list:
    """[(target, start, end)] for every event with the flood model on."""
    return [(e.target, e.start_s - lead_time_s, e.end_s) for e in events(cfg) if e.flood]


def describe(cfg: ScenarioConfig) -> str:
    if cfg.extra:
        return " + ".join(_describe_one(replace(e, name=f"event {i + 1}"))
                          for i, e in enumerate(events(cfg)))
    return _describe_one(cfg)


def _describe_one(cfg: ScenarioConfig) -> str:
    if cfg.action == "none":
        return f"{cfg.name} (no degradation)"
    if cfg.action == "weaken-parent":
        return (f"{cfg.name}: sensor {cfg.target} -> its initial parent degrades "
                f"{cfg.start_s:g}-{cfg.end_s:g}s to x{cfg.multiplier:g}"
                f"{' + flood' if cfg.flood else ''}")
    if cfg.action == "weaken-all":
        return (f"{cfg.name}: all outgoing links of sensor {cfg.target} degrade "
                f"{cfg.start_s:g}-{cfg.end_s:g}s to x{cfg.multiplier:g}"
                f"{' + flood' if cfg.flood else ''}")
    if cfg.action == "kill":
        return f"{cfg.name}: sensor {cfg.target} dies at t={cfg.start_s:g}s"
    return cfg.name


def with_target(cfg: ScenarioConfig, target: int) -> ScenarioConfig:
    return replace(cfg, target=target)
