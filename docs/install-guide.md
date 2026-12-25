# Install Guide

How to install, start, upgrade and remove System Command Editor (SCE) 2.1.1.
Terms used here are defined in the [glossary](glossary.md). Daily use: [operators-guide.md](operators-guide.md). Problems: [troubleshooting.md](troubleshooting.md). Overview: [README](../README.md).

<!-- Proof key. Each fact names its source in a hidden proof note. `__init__.py`, `convert.py` and `presets.py` are in `octoprint_systemcommandeditor/`. `editor.js` is `octoprint_systemcommandeditor/static/js/systemcommandeditor.js`. `menu.js` is `octoprint_systemcommandeditor/static/js/systemcommandeditor_menu.js`. `pyproject.toml` and `README.md` are in the repository root. Lines are from the code beside these docs. -->

## Prerequisites

- OctoPrint 1.9 or newer, including 2.0.<!-- proof: README.md:351 -->
- Python 3.7 or newer, the Python that runs OctoPrint.<!-- proof: `requires-python = ">=3.7,<4"` in pyproject.toml:15; `__plugin_pythoncompat__` in `__init__.py:735` -->
- Tested: 2.1.1 on OctoPrint 1.11.0 and 2.0.3, and 2.1 on 1.11.8 and 2.0.0rc5. 2.0 was tested on 1.9.3, 1.10.3, 1.11.8 and 2.0.0rc5.<!-- proof: README.md:351-352 -->
- Internet access from the OctoPrint host for the Plugin Manager install, or for the `pip` install below.
- No extra Python packages. The plugin needs `flask` and `pyyaml`, and OctoPrint installs both.<!-- proof: `dependencies` in pyproject.toml:16-19 -->

Nice to have, only for some features:

- The MQTT plugin, for the **MQTT topic** source and the **MQTT publish** command kind.<!-- proof: `offers` in `__init__.py:208-211`; README.md:69-70, 88-92 -->
- PSU Control, TP-Link Smartplug, Tasmota, OctoRelay, GPIO Control, USB Relay Control or Better Grbl Support, for their presets.<!-- proof: `PLUGINS` in presets.py:597-606 -->
- Passwordless `sudo` for the OctoPrint user, for any command that uses `sudo`.<!-- proof: README.md:274-275; "Needs passwordless sudo" note in presets.py:306 -->

Permissions: the System menu and the plugin's API need OctoPrint's System permission. Testing a reading in the editor also needs the Settings permission.<!-- proof: `on_api_command` in `__init__.py:188-199` -->

## Install

OctoPrint's Plugin Manager labels are OctoPrint's own and are not checked against this repository.

1. In OctoPrint, open **Settings > Plugin Manager > Get More**.
2. Search for **System Command Editor** and click **Install**.
   Or paste this URL in **...from URL** and click **Install**:
   `https://github.com/synman/OctoPrint-SystemCommandEditor/archive/master.zip`
<!-- proof: README.md:367-371 -->
3. Restart OctoPrint when the Plugin Manager asks.

Or install with the Python that runs OctoPrint:

```bash
pip install https://github.com/synman/OctoPrint-SystemCommandEditor/archive/master.zip
```

<!-- proof: README.md:369-371 --> Use the virtual environment that runs OctoPrint, then restart OctoPrint the way your system does.

## What the first start does

On every start, OctoPrint runs the settings steps that the saved settings have not had yet. A new install has no saved version, so every step runs once. Each step changes only what it names, and writes a line to `octoprint.log` when it changes something. One line before them names both versions: "Bringing the settings from version none to 11" on a new install.<!-- proof: `on_settings_migrate` in `__init__.py:550-571`; `get_settings_version` returns 11 at `__init__.py:178-179` -->

On a clean install there is nothing to change. Steps 3 to 11 return without writing when nothing changed, and step 2 writes no backup when both lists are empty.<!-- proof: `if not changed: return` in each step, `__init__.py:573-653`; `_backup` in `__init__.py:686-687` -->

Then, if the plugin has not yet added its sample controls, it starts a background step that adds them. It runs once. If it fails, the log says "Could not add the sample controls" and the next start tries again.<!-- proof: `on_after_startup` and `_first_start` in `__init__.py:406-417`; `presets_loaded` in `__init__.py:175, 484` -->

When there are no controls yet, that step adds:

1. The host and OctoPrint switches, which group OctoPrint's own Shutdown, Reboot, Restart and Restart in safe mode commands.<!-- proof: `_skin_system_entries` in `__init__.py:430-443`; presets.py:110-114 -->
2. The sample readouts this system supports. Of the eight readout presets, Free disk and CPU temperature are the samples. Each is added only if it works on this system. They go under a heading named **Status**.<!-- proof: `sample_devices` in presets.py:133-138; `sample` flags in presets.py:20, 48; `STATUS_SECTION` in `__init__.py:103`; `_load_sample_presets` in `__init__.py:451-459` -->
3. The maintenance commands it can use. Back up OctoPrint now is the one marked as a sample. They go under a heading named **Maintenance**.<!-- proof: presets.py:220; `__init__.py:465-481` -->
4. The OctoPrint Connection switch, and each plugin or webcam switch that is not marked unavailable.<!-- proof: `first_start_presets` in presets.py:1068-1084; `_add_ready_made` in `__init__.py:487-504` -->

If you already have controls, and the sample step has not run before, it adds only the host and OctoPrint switches, and only when neither exists and no built-in command is grouped yet.<!-- proof: `_skin_system_entries` in `__init__.py:430-438`; `_load_sample_presets` in `__init__.py:460-461` -->

Everything it adds can be removed in **Settings > Plugins > System Command Editor**. See the [operator's guide](operators-guide.md#add-from-presets-what-is-offered).

## Upgrade from 1.x

Versions before 2.0 kept a second copy of the commands in the plugin's own settings and copied it back over `system.actions` on every start.<!-- proof: README.md:302-304 -->

On the first start after the upgrade, SCE converts your commands in place, once:

1. It saves both lists to a backup file.<!-- proof: `_backup` in `__init__.py:685-701` -->
2. Commands that only the plugin's copy has are added back at the end of `system.actions`. A divider is put before them if the last entry is not one.<!-- proof: `convert` in convert.py:74-80 -->
3. A command whose identifier was already seen is dropped, so duplicates collapse to the first one.<!-- proof: convert.py:60-66 -->
4. Two dividers in a row become one. A plain divider at the start is dropped. Every divider at the end is dropped.<!-- proof: convert.py:81-97 -->
5. The plugin's old copy is deleted.<!-- proof: `self._settings.remove(["actions"])` in `__init__.py:672` -->

### The backup file

- Name: `pre-2.0-backup-<YYYYMMDD-HHMMSS>.yaml`.<!-- proof: `__init__.py:688-690` -->
- Folder: the plugin's data folder, which is `data/systemcommandeditor/` in OctoPrint's base folder.<!-- proof: `get_plugin_data_folder()` in `__init__.py:689`; README.md:308 -->
- Contents: two keys, `system_actions` and `plugin_actions`.<!-- proof: `__init__.py:693-697` -->
- It is written only when at least one of the two lists has something in it.<!-- proof: `__init__.py:686-687` -->
- If the file cannot be written, the log says "Could not save a backup of the system commands to <path>" and the conversion goes on.<!-- proof: `__init__.py:700-701` -->

To undo a conversion, copy the commands you want from the backup back into the editor.

OctoPrint's base folder is `~/.octoprint` on OctoPi and most Linux installs.

After the conversion, the 2.1 steps in [Upgrade from 2.0](#upgrade-from-20-and-to-21) run too, and live updates are on. A 1.x install has no controls, so the first start also adds the sample controls in [What the first start does](#what-the-first-start-does). Remove any you do not want.

### The result in the log

`octoprint.log` gets one line like this<!-- proof: `__init__.py:674-683` -->:

```
Converted system commands: 4 commands, 2 duplicates removed ['restart'], 1 restored from the plugin's old copy ['wifi'], 0 invalid entries skipped
```

If the converted list would hold fewer commands than `system.actions`, SCE writes nothing and logs "Not converting system commands: the result would hold fewer commands than system.actions". The plugin's old copy is then left in place.<!-- proof: `__init__.py:663-668` -->

## Upgrade from 2.0 (and to 2.1)

The plugin's settings carry a version number, now 11. On the first start after the upgrade, OctoPrint runs one step for each version the saved settings are behind.<!-- proof: `__init__.py:178-179, 550-571` -->

| Settings version | What its step changes | Log line when it changes something |
|---|---|---|
| 3 | Readouts get a place in the custom commands list, after the last entry of their section, or at the end.<!-- proof: `place_readouts`, convert.py:356 --> | "Placed readouts in the custom commands list" |
| 4 | Presets already in use are marked, so the picker can track them by id.<!-- proof: `mark_presets`, presets.py:346 --> | "Marked the presets already in use, so the picker can track them by id" |
| 5 | Link controls become standalone link commands at the end of the list.<!-- proof: `link_devices`, convert.py:105 --> | "Turned the link controls into standalone link commands" |
| 6 | TP-Link and Tasmota plug reads that were saved with live updates off get live updates again.<!-- proof: `live_plug_reads`, convert.py:133 --> | "Put the TP-Link and Tasmota plug reads back in live updates" |
| 7 | On and Off switch commands with the old default icons get the toggle icons.<!-- proof: `role_icons`, convert.py:152 --> | "Gave the On and Off switch commands the toggle icons" |
| 8 | Those then get the power icon, green for On and red for Off.<!-- proof: `power_icons`, convert.py:174 --> | "Gave the On and Off switch commands the power icon in green and red" |
| 9 | MQTT publish commands are saved as non-retained.<!-- proof: `retained_publish`, convert.py:196 --> | "Made the MQTT publish commands non-retained" |
| 10 | Job progress controls with no Format get `{value:.0f}%`.<!-- proof: `progress_format`, convert.py:220; README.md:333 --> | "Gave the job progress controls the percent format" |
| 11 | Printer readouts (job progress and temperatures) move to the named printer values.<!-- proof: `printer_values_formats`, convert.py:310 --> | "Moved the printer readouts to the named printer values" |

<!-- proof for the log lines: `__init__.py:579, 587, 595, 603, 611, 619, 629, 641, 653` -->

Version 2 is the conversion from 1.x above. A saved version of 2 or higher skips it.<!-- proof: `current < 2` in `__init__.py:552` -->

Version 11 rewrites a Format that names `{value}`, `{actual}` or `{target}` to the matching printer value, such as `{progress:.0f}%`. A control whose Format names anything else is left as it is.<!-- proof: README.md:334-337; `printer_values_formats` in convert.py:310-327 -->

### Live updates are on by default

Live updates default to on, at 5 seconds.<!-- proof: `get_settings_defaults` in `__init__.py:171-172` --> This is a default, not a step, and nothing is logged for it. OctoPrint does not save a value equal to its default, so an install that had live updates off gets them on at the upgrade.<!-- proof: README.md:339-341 --> Each update runs every status command on the server. To turn them off, untick **Update control states and readouts while the System menu is open** and click **Save**.<!-- proof: `octoprint_systemcommandeditor/templates/systemcommandeditor_settings.jinja2:167` -->

### TP-Link Smartplug and live updates

Live updates with TP-Link Smartplug need TP-Link Smartplug 2.0.4 or later. Earlier versions open a new connection for every read, and an HS103 was seen resetting 6 of 15 connects made 1 second apart.<!-- proof: README.md:343-344; not checked in code --> If your plug misbehaves, update that plugin, or untick **Include in live updates** on the plug's control.

### Upgrade in the usual way

OctoPrint's Software Update can offer new releases of SCE. The plugin registers itself as a `github_release` for `synman/OctoPrint-SystemCommandEditor`.<!-- proof: `get_update_information` in `__init__.py:720-731` --> Restart OctoPrint after an upgrade.

## Uninstall

1. Open **Settings > Plugin Manager**.
2. Click the trash icon beside System Command Editor, then restart OctoPrint. (OctoPrint's labels, not checked here.)

What stays in `config.yaml`:

- Your commands stay in OctoPrint's `system.actions`, and stay in the System menu. SCE keeps no copy of its own.<!-- proof: README.md:279-281; `__init__.py:149-151` -->
- Icons and section headings stay saved on the commands as two extra keys, `icon` and a divider's `name`, which OctoPrint ignores.<!-- proof: README.md:281-282 -->
- A link command has a URL and no shell command, so OctoPrint alone cannot run it.<!-- proof: `isLink` comment in menu.js:273-275, 1049-1050 -->
- The plugin's own settings stay under `plugins.systemcommandeditor`: the controls, the four options, and the icons and headings of OctoPrint's built-in entries.<!-- proof: `get_settings_defaults` in `__init__.py:162-176`; README.md:282-283 --> The plugin has no uninstall step: its class implements only `SettingsPlugin`, `TemplatePlugin`, `AssetPlugin`, `SimpleApiPlugin` and `StartupPlugin`.<!-- proof: `__init__.py:142-148` -->

Only shell commands keep working. Links, G-code, MQTT publishes, plugin calls and readout placements have no shell command for OctoPrint to run. A switch's On and Off commands become two plain commands. Delete what you no longer want in the editor before you uninstall.

What goes away: the plugin's menu icons, headings, controls and readouts. They are drawn by the plugin's own JavaScript.<!-- proof: README.md:40-42; `get_assets` in `__init__.py:709-718` -->

<!-- Keeping this current: Update this guide when any of these change: `pyproject.toml` (Python version, version number), `__init__.py` (`get_settings_version`, `on_settings_migrate`, `_backup`, first-start steps, `get_update_information`), `convert.py` (conversion and settings steps), `presets.py` (`first_start_presets`, sample flags), `README.md` (tested OctoPrint versions, upgrade notes). Re-check the line numbers in each `<!— proof: ... —>` after any edit to those files. -->
