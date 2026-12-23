"""Tests of managed-file safety and the save lifecycle with HA API stubs."""

import asyncio
from unittest.mock import AsyncMock

import pytest
import yaml

from conftest import const, model


class FakeHass:
    def __init__(self, path):
        self.config = self
        self.root = path

    def path(self, filename):
        return str(self.root / filename)

    async def async_add_executor_job(self, func, *args):
        return func(*args)


def test_file_creation_refuses_unowned_content_and_stale_writes(
    manager_module, tmp_path
):
    path = tmp_path / "netdata_gui.yaml"
    path.write_text("existing: value\n", encoding="utf-8")
    with pytest.raises(model.ConfigurationError, match="not owned"):
        manager_module._initialize_resources(path)
    assert path.read_text(encoding="utf-8") == "existing: value\n"
    path.unlink()
    manager_module._initialize_resources(path)
    original, _ = manager_module._read_resources(path)
    path.write_text(original + "# changed\n", encoding="utf-8")
    with pytest.raises(model.ConfigurationError, match="changed"):
        manager_module._write_resources(path, original, {})
    assert path.read_text(encoding="utf-8").endswith("# changed\n")


def test_duplicate_yaml_keys_are_rejected(manager_module, tmp_path):
    path = tmp_path / "netdata_gui.yaml"
    content = const.MARKER + (
        "same:\n  data_group: system.load\n  element: load1\n"
        "same:\n  data_group: system.load\n  element: load5\n"
    )
    path.write_text(content, encoding="utf-8")
    with pytest.raises(model.ConfigurationError, match="duplicate key"):
        manager_module._read_resources(path)
    assert path.read_text(encoding="utf-8") == content


def test_include_check_requires_exact_managed_file(
    manager_module, tmp_path, monkeypatch
):
    source = tmp_path / "configuration.yaml"
    target = tmp_path / "netdata_gui.yaml"
    source.write_text(
        "sensor:\n  - platform: netdata\n    resources: !include netdata_gui.yaml # GUI\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(manager_module, "find_annotation", lambda *_: (str(source), 3))
    assert manager_module._includes_resources({}, target)
    source.write_text(
        "sensor:\n  - platform: netdata\n    resources: !include another.yaml\n",
        encoding="utf-8",
    )
    assert not manager_module._includes_resources({}, target)


def test_state_and_save_preserve_existing_options_and_block_duplicates(
    manager_module, tmp_path, monkeypatch
):
    source = tmp_path / "configuration.yaml"
    source.write_text(
        "sensor:\n  - platform: netdata\n    resources: !include netdata_gui.yaml\n",
        encoding="utf-8",
    )
    path = tmp_path / "netdata_gui.yaml"
    old = {
        "old_name": {
            "data_group": "system.load",
            "element": "load1",
            "icon": "mdi:chip",
            "invert": True,
        }
    }
    path.write_text(const.MARKER + yaml.safe_dump(old), encoding="utf-8")
    manual = {
        "platform": "netdata",
        "host": "host",
        "port": 19999,
        "name": "Server",
        "resources": {"external": {"data_group": "system.load", "element": "load15"}},
    }

    async def config(_hass):
        resources = yaml.safe_load(path.read_text(encoding="utf-8"))
        target = {
            "platform": "netdata",
            "host": "host",
            "port": 19999,
            "name": "Server",
            "resources": resources,
        }
        return {"sensor": [target, manual]}

    monkeypatch.setattr(manager_module, "async_hass_config_yaml", config)
    monkeypatch.setattr(
        manager_module,
        "find_annotation",
        lambda platform, _: (str(source), 3) if platform is not manual else None,
    )
    monkeypatch.setattr(
        manager_module,
        "fetch_metrics",
        AsyncMock(
            return_value=[
                {"group": "system.load", "element": "load1", "label": "load1"},
                {"group": "system.load", "element": "load5", "label": "load5"},
                {"group": "system.load", "element": "load15", "label": "load15"},
            ]
        ),
    )
    manager = manager_module.NetdataGuiManager(
        FakeHass(tmp_path), {"host": "host", "port": 19999, "name": "Server"}
    )

    async def run():
        await manager.initialize()
        state = await manager.state()
        assert state["included"]
        assert next(row for row in state["metrics"] if row["element"] == "load15")[
            "external"
        ]
        await manager.save(
            [
                {"group": "system.load", "element": "load1"},
                {"group": "system.load", "element": "load5"},
            ],
            state["revision"],
        )
        saved = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert saved["old_name"] == old["old_name"]
        assert saved["system__load__load5"] == {
            "data_group": "system.load",
            "element": "load5",
        }
        with pytest.raises(model.ConfigurationError, match="changed"):
            await manager.save([], state["revision"])
        state = await manager.state()
        with pytest.raises(model.ConfigurationError, match="already exists"):
            await manager.save(
                [{"group": "system.load", "element": "load15"}], state["revision"]
            )
        assert yaml.safe_load(path.read_text(encoding="utf-8")) == saved

        async def change_config_during_fetch(*_):
            manual["resources"]["new"] = {
                "data_group": "system.load",
                "element": "load5",
            }
            return [{"group": "system.load", "element": "load5", "label": "load5"}]

        monkeypatch.setattr(manager_module, "fetch_metrics", change_config_during_fetch)
        with pytest.raises(model.ConfigurationError, match="changed"):
            await manager.save(
                [{"group": "system.load", "element": "load5"}], state["revision"]
            )
        assert yaml.safe_load(path.read_text(encoding="utf-8")) == saved

    asyncio.run(run())


def test_shared_managed_file_is_rejected(manager_module, tmp_path, monkeypatch):
    path = tmp_path / "netdata_gui.yaml"
    path.write_text(const.MARKER + "{}\n", encoding="utf-8")
    platforms = [
        {"platform": "netdata", "host": "host", "name": "Server", "resources": {}},
        {"platform": "netdata", "host": "other", "name": "Other", "resources": {}},
    ]

    async def config(_hass):
        return {"sensor": platforms}

    monkeypatch.setattr(manager_module, "async_hass_config_yaml", config)
    monkeypatch.setattr(manager_module, "_includes_resources", lambda *_: True)
    manager = manager_module.NetdataGuiManager(
        FakeHass(tmp_path), {"host": "host", "port": 19999, "name": "Server"}
    )
    with pytest.raises(model.ConfigurationError, match="multiple Netdata platforms"):
        asyncio.run(manager._configuration())
