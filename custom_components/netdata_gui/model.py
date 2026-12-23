"""Pure helpers for Netdata resource selection."""

from __future__ import annotations

import re
from typing import Any, NotRequired, TypedDict


class Metric(TypedDict):
    """A discovered metric and its selection state."""

    group: str
    element: str
    label: str
    missing: NotRequired[bool]
    selected: NotRequired[bool]
    external: NotRequired[bool]


class ConfigurationError(ValueError):
    """Managed resources or a selection cannot be safely handled."""


def identity(group: str, element: str) -> tuple[str, str]:
    """Identify a metric by Netdata's exact chart and dimension IDs."""
    return group, element


def resource_key(group: str, element: str) -> str:
    """Separate chart path components and dimensions with double underscores."""

    def slug(part: str) -> str:
        return re.sub(r"[^a-z0-9]+", "_", part.lower()).strip("_") or "metric"

    return "__".join(slug(part) for part in [*group.split("."), element])


def _entity_key(key: str) -> str:
    """Approximate HA's normalized entity name to avoid obvious collisions."""
    return re.sub(r"[^a-z0-9]+", "_", key.lower()).strip("_")


def parse_resources(resources: Any) -> dict[str, dict]:
    """Validate managed resources while retaining existing sensor options."""
    if not isinstance(resources, dict):
        raise ConfigurationError("Managed resources must be a YAML mapping.")
    result = {}
    seen = set()
    for key, resource in resources.items():
        if (
            not isinstance(key, str)
            or not key
            or not isinstance(resource, dict)
            or not {"data_group", "element"} <= set(resource)
            or not set(resource) <= {"data_group", "element", "icon", "invert"}
            or not isinstance(resource["data_group"], str)
            or not resource["data_group"]
            or not isinstance(resource["element"], str)
            or not resource["element"]
            or ("icon" in resource and not isinstance(resource["icon"], str))
            or (
                "invert" in resource
                and not (
                    isinstance(resource["invert"], bool)
                    or isinstance(resource["invert"], str)
                    and resource["invert"].lower()
                    in {"true", "false", "on", "off", "yes", "no", "1", "0"}
                )
            )
        ):
            raise ConfigurationError("Managed file contains an invalid resource.")
        pair = identity(resource["data_group"], resource["element"])
        if pair in seen:
            raise ConfigurationError("Managed file contains duplicate resources.")
        seen.add(pair)
        result[key] = dict(resource)
    return result


def netdata_platforms(config: dict) -> list[dict]:
    """Find all Netdata platforms in merged Home Assistant YAML."""
    result: list[dict] = []
    for key, platforms in config.items():
        if not isinstance(key, str) or key.split(" ", 1)[0] != "sensor":
            continue
        if not isinstance(platforms, list):
            continue
        for platform in platforms:
            if not isinstance(platform, dict) or platform.get("platform") != "netdata":
                continue
            if not isinstance(platform.get("resources"), dict):
                raise ConfigurationError("A Netdata sensor has invalid resources.")
            result.append(platform)
    return result


def configured_platforms(config: dict, host: str, port: int) -> list[dict]:
    """Find Netdata platforms for a server in merged Home Assistant YAML."""
    result = []
    for platform in netdata_platforms(config):
        try:
            same_server = (
                str(platform.get("host", "localhost")).casefold() == host.casefold()
                and int(platform.get("port", 19999)) == port
            )
        except (TypeError, ValueError):
            raise ConfigurationError("A Netdata sensor has an invalid port.") from None
        if same_server:
            result.append(platform)
    return result


def external_resources(
    platforms: list[dict], target: dict | None
) -> set[tuple[str, str]]:
    """Find resources on other platforms; do not alter or duplicate them."""
    result = set()
    for platform in platforms:
        if platform is target:
            continue
        for resource in platform["resources"].values():
            if (
                not isinstance(resource, dict)
                or not isinstance(resource.get("data_group"), str)
                or not isinstance(resource.get("element"), str)
            ):
                raise ConfigurationError("A Netdata sensor has an invalid resource.")
            result.add(identity(resource["data_group"], resource["element"]))
    return result


def select_resources(
    selected: list[tuple[str, str]],
    current: dict[str, dict],
    known: set[tuple[str, str]],
    external: set[tuple[str, str]],
) -> dict[str, dict]:
    """Retain stable keys and allocate collision-free names to new selections."""
    if len(set(selected)) != len(selected):
        raise ConfigurationError("Selection contains duplicate metrics.")
    existing = {identity(v["data_group"], v["element"]): k for k, v in current.items()}
    wanted = set(selected)
    if not wanted <= (known | existing.keys()):
        raise ConfigurationError(
            "Selection contains a metric that is no longer available."
        )
    if (wanted - existing.keys()) & external:
        raise ConfigurationError(
            "A selected metric already exists in another Netdata configuration."
        )
    result = {
        key: value
        for key, value in current.items()
        if identity(value["data_group"], value["element"]) in wanted
    }
    used = {_entity_key(key) for key in result}
    for group, element in sorted(wanted - existing.keys()):
        base = resource_key(group, element)
        key = base
        suffix = 2
        while _entity_key(key) in used:
            key = f"{base}_{suffix}"
            suffix += 1
        result[key] = {"data_group": group, "element": element}
        used.add(_entity_key(key))
    return result


def metrics_from_api(data: Any) -> list[Metric]:
    """Convert allmetrics chart and dimension IDs to panel rows."""
    if not isinstance(data, dict):
        raise ConfigurationError("Netdata returned an invalid metrics response.")
    rows: list[Metric] = []
    for group, chart in data.items():
        if not isinstance(group, str) or not group or not isinstance(chart, dict):
            raise ConfigurationError("Netdata returned an invalid chart.")
        dimensions = chart.get("dimensions")
        if not isinstance(dimensions, dict):
            raise ConfigurationError(f"Netdata chart {group!r} has invalid dimensions.")
        for element, dimension in dimensions.items():
            if (
                not isinstance(element, str)
                or not element
                or not isinstance(dimension, dict)
            ):
                raise ConfigurationError(
                    f"Netdata chart {group!r} has an invalid dimension."
                )
            label = dimension.get("name", element)
            rows.append(
                {
                    "group": group,
                    "element": element,
                    "label": label if isinstance(label, str) else element,
                }
            )
    return sorted(
        rows, key=lambda row: (row["group"].casefold(), row["element"].casefold())
    )
