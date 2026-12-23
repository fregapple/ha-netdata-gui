"""Tests for naming, selection, and existing-resource handling."""

import pytest

from conftest import model


def test_names_distinguish_path_sections_and_words():
    assert model.resource_key("system.load", "cpu usage") == "system__load__cpu_usage"
    assert model.resource_key("system load", "cpu usage") == "system_load__cpu_usage"


def test_names_remain_stable_and_avoid_normalization_collisions():
    current = {
        "system__load__cpu_usage": {
            "data_group": "system.load",
            "element": "cpu usage",
            "icon": "mdi:cpu",
            "invert": True,
        }
    }
    selected = [("system.load", "cpu usage"), ("system.load", "cpu_usage")]
    result = model.select_resources(selected, current, set(selected), set())
    assert result["system__load__cpu_usage"] == current["system__load__cpu_usage"]
    assert result["system__load__cpu_usage_2"]["element"] == "cpu_usage"
    assert model.select_resources(selected, result, set(selected), set()) == result


def test_existing_external_metric_cannot_be_added():
    pair = ("system.load", "load15")
    with pytest.raises(model.ConfigurationError, match="already exists"):
        model.select_resources([pair], {}, {pair}, {pair})
    current = {"existing": {"data_group": pair[0], "element": pair[1]}}
    assert model.select_resources([pair], current, {pair}, {pair}) == current
    assert model.select_resources([], current, set(), {pair}) == {}


def test_existing_missing_metric_can_be_kept_or_removed():
    pair = ("system.load", "missing")
    current = {"old": {"data_group": pair[0], "element": pair[1]}}
    assert model.select_resources([pair], current, set(), set()) == current
    assert model.select_resources([], current, set(), set()) == {}
    with pytest.raises(model.ConfigurationError, match="no longer available"):
        model.select_resources([("unknown", "metric")], current, set(), set())


def test_migration_preserves_options_and_rejects_duplicate_resources():
    resource = {
        "data_group": "system.load",
        "element": "load15",
        "icon": "mdi:chip",
        "invert": "true",
    }
    assert model.parse_resources({"custom_name": resource}) == {"custom_name": resource}
    with pytest.raises(model.ConfigurationError, match="duplicate"):
        model.parse_resources({"one": resource, "two": resource})
    with pytest.raises(model.ConfigurationError, match="invalid resource"):
        model.parse_resources({"one": {**resource, "unexpected": True}})


def test_configured_platforms_find_multiple_sensor_sections():
    manual = {
        "platform": "netdata",
        "host": "HOST",
        "port": "19999",
        "resources": {"custom": {"data_group": "system.load", "element": "load15"}},
    }
    other = {"platform": "netdata", "host": "other", "resources": {}}
    config = {
        "sensor": [manual, other],
        "sensor second": [{"platform": "netdata", "host": "host", "resources": {}}],
    }
    matches = model.configured_platforms(config, "host", 19999)
    assert len(matches) == 2
    assert model.external_resources(matches, matches[1]) == {("system.load", "load15")}


def test_api_uses_dimension_ids_not_display_names():
    data = {
        "system.ipv4": {"dimensions": {"InOctets": {"name": "received", "value": 1}}}
    }
    assert model.metrics_from_api(data) == [
        {"group": "system.ipv4", "element": "InOctets", "label": "received"}
    ]
    with pytest.raises(model.ConfigurationError, match="invalid dimensions"):
        model.metrics_from_api({"system.ipv4": {"dimensions": None}})
