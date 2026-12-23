# Netdata GUI

An admin-only Home Assistant sidebar for selecting metrics from an existing
Netdata sensor platform. Browse collapsible chart groups, search, and choose
which dimensions become sensors. Long groups load progressively as you scroll.
The interface is inspired by [HomeKit GUI](https://github.com/miamilabs/ha-homekit-gui).

Netdata GUI manages a separate resources file used by the existing platform; it
does not create another platform or alarm sensor. One Netdata server can be
managed per installation.

## Installation

1. Make sure the [built-in Netdata integration](https://www.home-assistant.io/integrations/netdata/)
   is configured and can reach your Netdata server.
2. In HACS, add `https://github.com/fregapple/ha-netdata-gui` as a custom
   **Integration** repository and install Netdata GUI. Alternatively, copy
   `custom_components/netdata_gui` into your Home Assistant `custom_components`
   directory.
3. Restart Home Assistant. Under **Settings > Devices & services**, add
   **Netdata GUI**, using the same host, port, and name as your existing Netdata
   platform. The integration creates an empty `netdata_gui.yaml` in the Home
   Assistant configuration directory. It will not overwrite a pre-existing
   unrelated file.
4. Follow the migration below. Open **Netdata GUI** in the sidebar and refresh.

## One-time migration

Back up your configuration first. Copy every existing entry *under* the
platform's `resources:` into `netdata_gui.yaml`, replacing `{}` but keeping the
first comment line. Keep each existing resource key and its options unchanged.
For example:

```yaml
# Managed by Netdata GUI. Keep this line when migrating resources.
system_load:
  data_group: system.load
  element: load15
  icon: mdi:chip
```

In the existing Netdata platform configuration, replace the original
`resources:` mapping with a direct include:

```yaml
sensor:
  - platform: netdata
    host: 192.168.1.2
    port: 19999
    name: My Server
    resources: !include netdata_gui.yaml
```

Use the **same host, port and name** you entered in the GUI setup; preserve all
other platform settings. Do not add a second `sensor:` key if you already have
one. Home Assistant resolves `!include` relative to the file containing the
include: adjust the path if the Netdata platform is in a subdirectory. The GUI
recognizes the direct single-line `resources: !include ...` form.

Run **Check configuration** in Home Assistant and correct any errors before
restarting. Refresh the panel; migrated resources should appear selected. The
GUI saves to this file only and leaves the rest of your configuration alone.
It preserves migrated resource names, `icon`, and `invert` options, but it does
not preserve comments or YAML formatting inside the managed file after a save.
Unsupported YAML tags or options in that file are rejected rather than removed.

## Using the panel

- Expand a section and chart to see its dimensions; search by chart ID,
  dimension ID, or display name.
- Select metrics, then choose **Save selections**. Check configuration and
  restart Home Assistant to apply changes. A save does not restart Home
  Assistant or immediately create sensors.
- New resource keys use `__` between chart path components and the dimension,
  and `_` between words, for example `system__load__load15`. Existing keys stay
  unchanged. Home Assistant controls the final entity IDs.
- Metrics configured in other Netdata platforms for the same host and port are
  marked and cannot be added again. Hostnames are compared as entered
  (case-insensitively); aliases such as an IP address and DNS name are not
  automatically recognized as the same server.
- If another browser or an editor changes the managed file or matching
  configuration, refresh before saving again. Metrics temporarily missing from
  Netdata remain selected until explicitly removed.

The Netdata endpoint must be reachable over HTTP from Home Assistant. This
initial version does not support authentication, HTTPS, or managing multiple
servers. Removing the GUI integration does not delete the managed resources
file; the existing Netdata platform continues to use it.

## Development

The focused tests use Python, pytest, PyYAML, aiohttp and yarl:

```text
python -m pytest -q tests
ruff check custom_components/netdata_gui tests
```

The tests use Home Assistant API stubs; a running Home Assistant installation is
still needed for end-to-end compatibility testing.
