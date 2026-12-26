"""Scenario YAML loader and registry."""

from __future__ import annotations

from pathlib import Path
import yaml

from agentfault.models.scenario import Scenario


def load_scenarios(scenarios_dir: Path) -> list[Scenario]:
    """Load all YAML scenario definitions sorted by scenario_id."""
    if not scenarios_dir.exists():
        return []
    scenarios: list[Scenario] = []
    for path in sorted(scenarios_dir.glob("*.yaml")):
        with path.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if data:
            scenarios.append(Scenario(**data))
    scenarios.sort(key=lambda s: s.scenario_id)
    return scenarios


def get_scenario_by_id(scenarios_dir: Path, scenario_id: str) -> Scenario | None:
    for sc in load_scenarios(scenarios_dir):
        if sc.scenario_id == scenario_id:
            return sc
    return None
