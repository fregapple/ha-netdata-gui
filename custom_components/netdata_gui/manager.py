"""Discover metrics and safely manage the dedicated resources file."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any

import aiohttp
from homeassistant.config import async_hass_config_yaml, find_annotation
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from yarl import URL
import yaml

from .const import MARKER, RESOURCES_FILE
from .model import (
    ConfigurationError,
    Metric,
    configured_platforms,
    external_resources,
    identity,
    metrics_from_api,
    netdata_platforms,
    parse_resources,
    select_resources,
)


class _UniqueKeyLoader(yaml.SafeLoader):
    """Reject duplicate keys rather than silently discarding user configuration."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict:
        self.flatten_mapping(node)
        mapping = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            try:
                duplicate = key in mapping
            except TypeError as err:
                raise yaml.constructor.ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    "found an unhashable key",
                    key_node.start_mark,
                ) from err
            if duplicate:
                raise yaml.constructor.ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    f"found duplicate key {key!r}",
                    key_node.start_mark,
                )
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


async def fetch_metrics(hass: HomeAssistant, host: str, port: int) -> list[Metric]:
    """Fetch the same chart/dimension data consumed by HA's Netdata platform."""
    url = URL.build(
        scheme="http",
        host=host,
        port=port,
        path="/api/v1/allmetrics",
        query={"format": "json"},
    )
    try:
        async with asyncio.timeout(20):
            async with async_get_clientsession(hass).get(url) as response:
                response.raise_for_status()
                data = await response.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        raise ConfigurationError(f"Unable to read metrics from Netdata: {err}") from err
    return metrics_from_api(data)


def _read_resources(path: Path) -> tuple[str, dict]:
    if path.is_symlink():
        raise ConfigurationError("Managed resources must not be a symbolic link.")
    try:
        content = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ConfigurationError(
            "Managed resources file is missing; reload Netdata GUI to recreate it."
        ) from None
    except (OSError, UnicodeError) as err:
        raise ConfigurationError(f"Could not read managed resources: {err}") from err
    if not content.startswith(MARKER):
        raise ConfigurationError(
            "The resources file is not owned by Netdata GUI; it was not changed."
        )
    try:
        resources = yaml.load(content, Loader=_UniqueKeyLoader)
    except yaml.YAMLError as err:
        raise ConfigurationError(
            f"Managed resources are not valid YAML: {err}"
        ) from err
    return content, parse_resources(resources)


def _initialize_resources(path: Path) -> None:
    if path.is_symlink():
        raise ConfigurationError("Managed resources must not be a symbolic link.")
    try:
        with path.open("x", encoding="utf-8", newline="\n") as file:
            file.write(MARKER + "{}\n")
    except FileExistsError:
        _read_resources(path)
    except OSError as err:
        raise ConfigurationError(f"Could not create managed resources: {err}") from err


def _write_resources(path: Path, expected: str, resources: dict) -> None:
    """Replace our file atomically, rejecting changes since it was read."""
    content, _ = _read_resources(path)
    if content != expected:
        raise ConfigurationError(
            "The managed resources changed; refresh before saving."
        )
    output = MARKER + yaml.safe_dump(resources, allow_unicode=True, sort_keys=False)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=path.parent,
            prefix=".netdata_gui_",
            suffix=".tmp",
            delete=False,
        ) as file:
            temporary = Path(file.name)
            file.write(output)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except OSError as err:
        raise ConfigurationError(f"Could not save managed resources: {err}") from err
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def _includes_resources(platform: dict, path: Path) -> bool:
    """Check that the target resources use our documented direct include."""
    annotation = find_annotation(platform, ["resources"])
    if not annotation:
        return False
    source, line_number = annotation
    if not isinstance(line_number, int) or line_number < 1:
        return False
    source_path = Path(source)
    try:
        lines = source_path.read_text(encoding="utf-8").splitlines()
    except OSError as err:
        raise ConfigurationError(
            f"Could not inspect Netdata configuration: {err}"
        ) from err
    if line_number > len(lines):
        raise ConfigurationError(
            "Netdata configuration changed while reading it; refresh."
        )
    match = re.fullmatch(
        r"\s*resources\s*:\s*!include\s+['\"]?([^'\"#\s]+)['\"]?\s*(?:#.*)?",
        lines[line_number - 1],
    )
    return bool(
        match and (source_path.parent / match.group(1)).resolve() == path.resolve()
    )


class NetdataGuiManager:
    """Coordinate resource writes and serialize saves from browser clients."""

    def __init__(self, hass: HomeAssistant, data: dict[str, Any]) -> None:
        self.hass = hass
        self.host = data["host"]
        self.port = data["port"]
        self.name = data["name"]
        self.path = Path(hass.config.path(RESOURCES_FILE))
        self.lock = asyncio.Lock()

    async def initialize(self) -> None:
        await self.hass.async_add_executor_job(_initialize_resources, self.path)
        await self.hass.async_add_executor_job(_read_resources, self.path)

    async def _configuration(self) -> tuple[str, dict, bool, set[tuple[str, str]], str]:
        content, current = await self.hass.async_add_executor_job(
            _read_resources, self.path
        )
        config = await async_hass_config_yaml(self.hass)
        platforms = configured_platforms(config, self.host, self.port)
        matching = [
            platform
            for platform in platforms
            if platform.get("name", "Netdata") == self.name
        ]
        targets = []
        for platform in netdata_platforms(config):
            if await self.hass.async_add_executor_job(
                _includes_resources, platform, self.path
            ):
                targets.append(platform)
        if len(targets) > 1:
            raise ConfigurationError(
                "The managed resources file is included by multiple Netdata platforms."
            )
        target = targets[0] if targets else None
        if target is not None and not any(target is platform for platform in matching):
            raise ConfigurationError(
                "The managed resources file belongs to a different Netdata platform."
            )
        included = target is not None
        if target is not None and target["resources"] != current:
            raise ConfigurationError(
                "Included resources do not match the managed file; refresh."
            )
        external = external_resources(platforms, target if included else None)
        revision_data = json.dumps(
            [content, included, sorted(external)], ensure_ascii=True
        )
        revision = hashlib.sha256(revision_data.encode("utf-8")).hexdigest()
        return content, current, included, external, revision

    async def state(self) -> dict:
        async with self.lock:
            _, current, included, external, revision = await self._configuration()
            rows = await fetch_metrics(self.hass, self.host, self.port)
            known = {identity(row["group"], row["element"]) for row in rows}
            selected = {
                identity(v["data_group"], v["element"]) for v in current.values()
            }
            for group, element in sorted(selected - known):
                rows.append(
                    {
                        "group": group,
                        "element": element,
                        "label": element,
                        "missing": True,
                    }
                )
            for row in rows:
                pair = identity(row["group"], row["element"])
                row["selected"] = pair in selected
                row["external"] = pair in external
            return {
                "host": self.host,
                "port": self.port,
                "name": self.name,
                "included": included,
                "revision": revision,
                "metrics": rows,
            }

    async def save(self, selected: list[dict], expected_revision: str) -> None:
        async with self.lock:
            content, current, included, external, revision = await self._configuration()
            if revision != expected_revision:
                raise ConfigurationError(
                    "Configuration changed; refresh before saving."
                )
            if not included:
                raise ConfigurationError(
                    "Include the managed resources in your Netdata platform before saving."
                )
            pairs = []
            for item in selected:
                if (
                    not isinstance(item, dict)
                    or set(item) != {"group", "element"}
                    or not isinstance(item["group"], str)
                    or not item["group"]
                    or not isinstance(item["element"], str)
                    or not item["element"]
                ):
                    raise ConfigurationError("Selection contains an invalid metric.")
                pairs.append(identity(item["group"], item["element"]))
            rows = await fetch_metrics(self.hass, self.host, self.port)
            known = {identity(row["group"], row["element"]) for row in rows}
            resources = select_resources(pairs, current, known, external)
            _, _, still_included, _, latest_revision = await self._configuration()
            if latest_revision != revision or not still_included:
                raise ConfigurationError(
                    "Configuration changed; refresh before saving."
                )
            await self.hass.async_add_executor_job(
                _write_resources, self.path, content, resources
            )
