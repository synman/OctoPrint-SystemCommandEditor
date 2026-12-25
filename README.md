[![Usage Statistics](https://github.com/synman/OctoPluginStats/actions/workflows/get-data.yaml/badge.svg)](https://synman.github.io/OctoPluginStats/#systemcommandeditorContainer)
# System Command Editor Plugin for Octoprint

Add, edit, reorder and group the commands in OctoPrint's System menu, the power icon in the navigation bar,
from **Settings → Plugins → System Command Editor**.

![The System menu with printer, chamber and maintenance controls](extras/screenshots/menu.png)

![The controls list in the settings dialog](extras/screenshots/editor.png)

![Editing an action that shows print progress with Format tokens](extras/screenshots/command.png)

## Documentation

- [Operator's guide](docs/operators-guide.md): how to build and use controls, step by step.
- [Install guide](docs/install-guide.md): install, first start, upgrade and uninstall.
- [Troubleshooting](docs/troubleshooting.md): what a symptom means and how to fix it.
- [Glossary](docs/glossary.md): the terms these documents use.

This README is the reference for every setting and behavior.

## What it does

- Lists your commands the way the System menu shows them, with buttons on each row to move, edit, duplicate
  and delete it. Drag a row by its handle to move it.
- **Add command** opens an editor for the name, the shell command, an icon and these options:
  - ask for confirmation, with your own message
  - run in the background, for commands that stop or restart OctoPrint
  - require a recent login
  - ignore errors
- **Add section** adds a divider line, with an optional heading that the System menu shows above the
  commands that follow it.
- **Add control** adds a control: one row in the System menu that gathers commands. See Controls below.
- **Add from presets** offers ready-made switches, readouts, maintenance commands and plugin controls. See
  Add from presets below.
- **Run now** in the editor runs a saved command so you can try it.
- OctoPrint's built-in entries (Shutdown, Reboot, Restart, Restart in safe mode) get icons. Shutdown's heading is
  "System" out of the box. Their rows at the top of the editor let you change those icons and headings. What they
  run stays under **Settings → Server**, and they appear only once a command is set there.
- The System menu shows each command's icon and each section's heading. Only the plugin's own CSS and
  JavaScript are used; OctoPrint itself is not modified. Icons come from the settings, so users who may run
  system commands but not change settings see headings without icons.

Changes take effect when you click **Save** in the settings dialog. On OctoPrint 2.0 you are asked for your
password, because OctoPrint requires a recent login to change system commands.

## Controls

A control is one row in the System menu. It gathers commands, or shows a status. The editor has four types:

- **Switch**: a power button for something that is on or off, like a smart plug. It has an On command and an
  Off command. It can also have Restart and Restart in safe mode commands. With a status, the menu shows
  one power button: Off while the switch is on, On while it is off. While its state is unknown, the button is
  shown disabled. A switch with no status shows separate On and Off buttons.
- **Selector**: a drop-down in the menu with one command for each choice. The menu shows the name of the choice
  that matches the status. When the status matches no choice, it shows Unknown.
- **Action**: a row with one button for each Run command. The row itself runs nothing. A status, if the action has
  one, shows under its name.
- **Readout**: shows only a status text, with no buttons. A readout is drawn in the menu only where it is placed
  in the custom list.

## Command kinds

The editor's **Kind** choice offers four kinds:

- **Shell command**: runs in a shell as the user OctoPrint runs as.
- **Link**: opens a page in a new tab. Nothing is sent to OctoPrint.
- **G-code**: one G-code line per line, sent to the printer in order.
- **MQTT publish**: publishes its payload to its topic. It is offered only when the MQTT plugin is installed. A
  saved MQTT publish stays editable without the plugin.

Changing the Kind keeps what you typed in the other kinds' boxes until you save, and only the kind you pick is saved.

A G-code run is always the G-code kind, whoever made it, so its lines can be edited. A command another plugin
provides, such as a plugin's helper, API call or method, or an OctoPrint built-in (a printer call or a custom event),
keeps the kind it was saved with and shows no Kind choice.

## Status

A control's state comes from one of two places:

- a **status command**, a shell command that the server runs
- a **read**, which asks a plugin, an MQTT topic or the printer

When you add or edit a control, the **Source** box picks where its state comes from. The list depends on the
control's type and on what is set up:

- **Shell status command** uses the status command box. It saves `status`.
- **MQTT topic** reads a state topic from the MQTT plugin. It is listed only while that plugin is installed and
  enabled. A control already set to an MQTT topic keeps it listed. Type the topic in **State topic**. The
  optional **JSON field** reads one field of a JSON payload. It saves `read` with `mqtt`, and with `field` when
  the box is filled.
- **Printer values** reads the printer's own values, such as state, progress and temperatures. It is listed for
  readouts and actions only, and it saves `read` with `printer: values`. The names of the values appear under
  Format, and an empty Format saves `{state}`.
- A read that a preset set up through another plugin, or another printer read, appears as a fourth pick. The pick
  is labelled with the read's own text, the same text the **Reads** line shows: the Better Grbl Support preset's
  read, `{"plugin": "bettergrblsupport", "helper": "state", "field": "state"}`, shows as
  `bettergrblsupport: state`. The read is kept as it was saved.

Tick **Include in live updates** to have the control refresh with the live updates. Untick it to save
`live: false`, which skips the control in live updates. The tick is shown for every source but a status command.

**Reads now** sits under the Source box and shows what the control reads while you edit it. A shell status command
runs only when you click **Test**, which runs the command on the OctoPrint server and shows its output. An MQTT
topic is read when the editor opens, if it has a topic, and again when its State topic or JSON field box loses focus
after you typed in it. A plugin read is read when the editor opens. While a control is ticked for live updates, an
MQTT topic or a plugin read is read again every live updates interval (5 seconds by default) while the editor stays
open; untick the control to stop that. When an MQTT read gives an empty answer, it is read once more about a second later. A Format change reuses the
last output of a status command instead of running it again, and a Format, Type or pattern change made while a Test
is still running keeps the Test's answer. The reading comes from the same code the System menu uses, so what Reads now shows is what the menu
would show. Testing a reading needs the Settings permission as well as the System permission. **Shows as**, under
the Format box, shows the state the control would show with its Format. Printer values have their own names list
and never read the control.

For a switch, the output is checked against an **On pattern** and an **Off pattern**, both regular expressions.
The first pattern that matches decides the state. If neither pattern matches, the state is unknown. With no
patterns, exit code 0 means on and any other exit code means off. A plugin or MQTT read has no exit code to
vary, so with no patterns it reads On whenever the read answers without an error. **Matches**, under the Off pattern box, shows
what the reading makes of these patterns: On, Off, Unknown, or what the exit code decides. A shell status command
is read only on Test, so Matches shows Not read yet until then.

A command on a control with the choice role has a value box. **Reads now** shows what the control reads now, and
the line under it says whether the value matches that reading. A shell status control is read only when
you click **Test** in the command editor, as in the control editor.

A readout or an action shows the first line of its output, and either can have a **Format**, which uses Python's
format syntax with `{value}`, for example `{value:.1f}%`. The Format field links to the Python reference for the
syntax. If the pattern cannot be used, the first line is shown as it is. A selector matches the whole output
against its choices.

The printer's reads answer named values (`printer: values`), and the Format picks them by name, for example
`{progress:.0f}% · {time_left} left`. The editor lists the names under the Format box with their readings now;
a click inserts one at the caret.

| Name | Value |
|------|-------|
| `state` | the printer state, such as `Printing` |
| `progress` | the job's percent done, a number such as `41.2` |
| `time_left` | the time left on the job, such as `14 min` |
| `time_elapsed` | the time the job has run, such as `1 h 05 min` |
| `file` | the job's file name |
| `z` | the current height, a number |
| `temp_<item>` | the actual temperature of one of OctoPrint's temperature items |
| `temp_<item>_target` | the target temperature of that item |

- A value the printer does not report shows a dash (`–`), and a number format does not change the dash:
  `{progress:.0f}%` with no job shows `–%`.
- Durations read as `59 s`, `14 min`, or `1 h 05 min`.
- A temperature name is `temp_` and the item name with every character other than a letter, digit or underscore
  turned into `_`: `my-sensor` is `temp_my_sensor`. When two items would share a name, the later one gets `_2`,
  `_3` and so on, so that `temp_<item>_target` never collides with another name.
- A Format that names anything else is refused: a name not in the list, `{value}`, a conversion such as `!r`, or
  a number format on a text value. The editor shows `Cannot use` with the field as written, and the row in the
  menu stays blank until the Format is fixed. A misspelled temperature name is still a name, so it shows a dash.

The item names are OctoPrint's: `tool0`, `bed`, `chamber`, or any item a plugin adds. The list also names each
heater the printer profile has, so a heater the printer reports nothing for shows a dash.

The presets offer one temperature readout per item: the tools, bed and chamber the printer profile has, then
every other item the printer reports at that moment.

A status command that runs longer than the status timeout is stopped, and its control shows Unknown. The timeout is
the `status_timeout` setting, in seconds, from 1 to 3600, and 10 by default.

**Live updates** is on by default. When it is on, and the System menu is open, the menu checks the status of
every control again on a timer. The interval is in seconds, from 1 to 3600, and 5 by default. The same interval
also runs the editor's refresh of printer values and plugin reads, which runs even with live updates off, so the
interval box stays editable then. A read saved with `live: false` is skipped during
live updates. Each update runs every status command on the OctoPrint server.

These numbers stay fixed: the editor waits 300 ms after you type before it reads a control again, Reads now keeps
only the first 200 characters of a status output, a plugin command may run for 10 seconds, and preset detection
stops after 10 seconds.

## Add from presets

**Add from presets** lists what this system and its plugins offer. Tick a row to add it.

The popup groups presets by the kind of control they make: Switches, Actions, Readouts, and Commands for a preset
that adds a command with no control. A kind with nothing to show has no heading. Within a kind, the presets
already added come first, then the rest by name. Each row says where it comes from: OctoPrint, this system, or
the plugin's name.

**Only show what this system has** is on when the popup opens. It leaves out a preset this system cannot use,
such as a webcam service that is not installed, and says how many it left out. Turn it off to see every preset;
one that is not available says why at the end of its row. A preset that is already added always stays listed, so
it can be removed.

The presets come from these sources. These are sources, not the popup's headings:

- **OctoPrint's own commands**: a Host switch, named after this machine, with reboot and shutdown; and an
  OctoPrint switch, with restart and restart in safe mode. These join OctoPrint's own commands.
- **System readouts**: free disk, free memory, load, uptime, CPU temperature, power and throttling,
  IP address and Wi-Fi signal.
- **Maintenance**: back up OctoPrint, delete timelapses older than 30 days, delete logs older than 7 days, sync
  the clock, turn Wi-Fi power saving off, and update the system's packages. A row that the system does not
  support says so in the picker.
- **Webcam services**: one switch for each known webcam or stream service. A service that is not on this system
  is marked as not detected. A service that needs passwordless sudo says so in its note.
- **OctoPrint**: a Connection switch, current job commands (pause, resume, cancel), printer commands (home, cool
  down, emergency stop), one temperature readout per heater, a Printer value readout to start any other printer
  readout from, a G-code macro, a custom event, and a webcam snapshot link when a snapshot URL is set.
- **Plugins**: presets from each of these plugins that is installed and enabled: PSU Control, TP-Link Smartplug,
  Tasmota, OctoRelay, GPIO Control, USB Relay Control, Better Grbl Support, and MQTT.

When there are no controls yet, the plugin adds the OctoPrint Connection switch on first start. It also adds each
switch from the other groups that is not marked as unavailable.

An MQTT command never sets the retain flag. The MQTT plugin retains a publish when the flag is left out, and its
broker setting defaults to retained. A switch's command would then run again each time the connection came back.

## Conditions and confirmation

A command can be limited in two ways. Each limit either hides the command or grays it out in the menu. A grayed-out
command says why in a tooltip.

- **Printer states**: a command can be available only while the printer is in some states, or not while it is in
  some states. The states are printing, paused, ready, offline and error.
- **Control states**: a command in a control can be available only while the control is in some of its states.
  The editor reads the control's list of states ("Available when ... is:"). When the list is known, the states
  are checkboxes. Otherwise you type them in. A control that reads a number, such as the current job's percent
  or the temperatures, has no states and offers no limit. An unknown state never blocks a command. A built-in OctoPrint
  command is never judged by its control's state.

The server refuses it too, with the same reason, unless OctoPrint runs it: a shell or built-in OctoPrint command.

Presets add a limit only where the command cannot work in that state. For example, Better Grbl Support's Home
runs only when the control is Idle or Alarm, and its Sleep does not run while it is in Sleep. The Pause command
runs only while printing, and Resume only while paused. Printer Home does not run while printing.

A command with a confirmation shows its message, then the command as it will run: a shell command as typed, a
link as `Link: <url>`, G-code lines after `G-code:`, or a plugin call with its arguments.

## For plugin authors: the `state_values` helper

A plugin can tell the editor which state words its status read can report. It does this by exporting a helper
named `state_values`. The helper is a function with no arguments that returns a list of strings. The editor calls
it on the OctoPrint server, and offers those words in the "Available when" picker.

```python
# in your plugin's __init__.py

def state_values():
    # the words this plugin's status read can report
    return ["On", "Off", "Fault"]

__plugin_helpers__ = {
    "state_values": state_values,
}
```

Better Grbl Support exports this helper since 2.3.3. With an older version, the editor uses a built-in list of its
Grbl states: Idle, Run, Hold, Jog, Alarm, Door, Check, Home, Sleep, Reset and N/A. For any other plugin without the
helper, the picker is a text box.

A helper that raises an error is treated as absent, and the error goes to `octoprint.log` as a warning.

## Examples

Any shell command the OctoPrint user can run works. Some common ones for a printer setup:

| Section | Command | What it runs |
|---|---|---|
| Printer | Turn printer on / off | `curl -s "http://printer-plug.local/cm?cmnd=Power%20On"` on a Tasmota smart plug (`Power%20Off` to turn it off) |
| Chamber | Chamber heater on / off | the same `curl` against the heater's smart plug |
| Chamber | Chamber light on / off | `pinctrl set 17 op dh` / `pinctrl set 17 op dl` for a relay on a Raspberry Pi GPIO pin |
| Camera | Restart camera stream | `sudo systemctl restart camera-streamer` |
| Laser module | Laser power on / off | the same `curl` against the laser's smart plug |
| Maintenance | Back up OctoPrint | `~/oprint/bin/octoprint plugins backup:backup`, run in the background |
| Maintenance | Delete old timelapses | `find ~/.octoprint/timelapse -name '*.mp4' -mtime +30 -delete` |

Turn on **Ask for confirmation** for anything you would not want to click by mistake, like turning the printer off
while the hotend is still hot. A command that uses `sudo` needs a sudoers rule that lets the OctoPrint user run it
without a password. Host names, GPIO pins and paths depend on your setup.

## Where your commands are kept

Commands are stored where OctoPrint keeps them, under `system.actions` in `config.yaml`. The plugin keeps no
copy of its own. If you uninstall it, your commands stay in the System menu. Icons and section headings are
saved with the commands as two extra keys, `icon` and a divider's `name`, which OctoPrint ignores. The icons
and headings of OctoPrint's built-in entries have nowhere to go in OctoPrint's own settings, so they are kept in
the plugin's settings under `plugins.systemcommandeditor.core`.

## What it logs

The plugin writes to `octoprint.log`:

- each command it runs itself, as `Ran '<id>'`, or `Could not run '<id>'` with the error the page shows. OctoPrint
  runs shell commands and logs them itself
- each command it refuses to run, with the reason
- a control it cannot read, once until the error changes, and once when it reads again
- its settings steps, its first-start changes and the conversion from 1.x

To see every request and every read as well, set `octoprint.plugins.systemcommandeditor` to DEBUG under
**Settings > Logging**. No restart is needed. The plugin itself never logs what a command runs or sends, or the text a
read answers, since these can hold a password. A refusal does name the state word, such as `Not available while Lamp is
off`. An error another plugin raises is logged as that plugin wrote it, so read those lines before you share the log.

## Upgrading from 1.x

Versions before 2.0 kept a second copy of the commands in the plugin's own settings and copied it back over
`system.actions` on every start. That could wipe commands on a fresh install, and its editor could save
several copies of a new command.

On the first start after upgrading, 2.0 converts your commands in place, once:

1. Both lists are saved to `data/systemcommandeditor/pre-2.0-backup-<date>.yaml` in OctoPrint's base folder.
2. Commands from the plugin's copy that are missing from `system.actions` are added back at the end.
3. Duplicate commands, which share an identifier, are reduced to the first one.
4. Repeated dividers, a plain divider at the start, and any divider at the end are removed.
5. The plugin's copy is deleted.

The result is written to `octoprint.log`, for example:

```
Converted system commands: 4 commands, 2 duplicates removed ['restart'], 1 restored from the plugin's old copy ['wifi'], 0 invalid entries skipped
```

## Upgrading to 2.1

The plugin's settings have a version number, now 11. On the first start after upgrading, OctoPrint runs one step
for each version the saved settings are behind. Each step changes only what its name says, and each one writes a
line to `octoprint.log` when it changes something:

- **Readouts** get a place in the custom commands list, after the last entry of their section, or at the end.
- **Presets** that are already in use are marked, so the picker can track them by id.
- **Link controls** become standalone link commands at the end of the list.
- **TP-Link and Tasmota plug reads** that were saved with live updates off get live updates again.
- **On and Off switch commands** that had the old default icons get the toggle icons, and then the power icon:
  green for On, red for Off.
- **MQTT publish commands** are saved as non-retained.
- **Job progress controls** with no Format get `{value:.0f}%`, which used to be built in.
- **Printer readouts** (job progress and temperatures) move to the named printer values. A Format that names
  `{value}`, `{actual}` or `{target}` is rewritten to the matching name, such as `{progress:.0f}%` or
  `{temp_bed:.0f}/{temp_bed_target:.0f} °C`; a control with no Format gets its value's name, such as `{progress}`.
  A control whose Format names anything else is left as it is.

**Live updates are now on by default.** This is a new default, not a step, and nothing is logged for it. OctoPrint
does not save a value equal to its default, so every install that had live updates off gets them on at the upgrade.
Each update runs every status command on the server. To turn them off, untick the option and save.

**Live updates with TP-Link Smartplug need version 2.0.4 or later.** Earlier versions open a new connection for every
read, and an HS103 was seen resetting 6 of 15 connects made 1 second apart.

A Printer control saved with 2.1's joined line of temperatures keeps it. The Printer preset now shows the hotend
and the bed by name, and the Printer value preset is a starting point for a readout of any other name.

## Requirements

OctoPrint 1.9 or newer, including 2.0, on Python 3.7 or newer. 2.0 was tested on 1.9.3, 1.10.3, 1.11.8 and
2.0.0rc5. 2.1 was tested on 1.11.8 and 2.0.0rc5, and 2.1.1 on 1.11.0 and 2.0.3.

## Dependencies

Always needed:

- OctoPrint, the host this plugin runs in. The plugin never installs OctoPrint itself.
- `flask` and `pyyaml`. OctoPrint installs both, so installing this plugin adds no package. `pyproject.toml` names them
  because the plugin imports them: `flask` for its API answers, `pyyaml` to save a backup of the system commands.

Only to read another plugin's state in a control: that plugin, such as MQTT, PSU Control or Better Grbl Support.

Only to run the tests: `pytest`, and Node.js for the menu and editor tests. The browser probes and live proofs name
their own needs under [Development](#development).

## Setup

Install it through the Plugin Manager, or with the Python that runs OctoPrint:

    pip install https://github.com/synman/OctoPrint-SystemCommandEditor/archive/master.zip

## Development

Python unit tests cover the conversion, the upgrade steps, the status checks, the presets and the API. They import
OctoPrint's own modules, so run them with a Python that has OctoPrint installed:

    pip install pytest
    python -m pytest tests

Node tests cover the pure model behind the System menu and the editor. They need only Node.js:

    node --test tests/
    node tests/menu_model.test.js

Browser probes and live proofs are scripts under `tests/`. Each one needs:

- `tests/sce-editor-probe.py`: Playwright for Python, and an OctoPrint with this plugin at `SCE_BASE` (default
  `http://127.0.0.1:5097`). The settings are answered from a fixture, so no server setting changes.
- `tests/sce-menu-probe.py`: Playwright for Python, and an OctoPrint with this plugin at `SCE_BASE` (default
  `http://127.0.0.1:5097`). Every API the menu uses is answered from a fixture, so no server setting changes.
- `tests/sce-rig-proof.py`: Playwright for Python, a base URL, and a rig folder that holds an `apikey` file. It
  seeds test commands through the settings API, drives the System menu, and restores the rig's settings afterwards.
- `tests/sce-plugin-proof.py`: a live OctoPrint with PSU Control, Better Grbl Support and MQTT enabled, the test
  records named in its docstring, the arguments for the base URL, the base folder and the Grbl port, and the
  `requests` and `PyYAML` packages.
- `tests/sce-mqtt-proof.py`: a live OctoPrint with the MQTT plugin on an unauthenticated broker, the
  `mosquitto_pub` and `mosquitto_sub` commands, and the `requests` and `PyYAML` packages. It refuses to run when
  the broker has a username.

Files:

| Path | What it holds |
|---|---|
| `octoprint_systemcommandeditor/__init__.py` | the plugin, its API, its settings steps and the upgrade from 1.x |
| `octoprint_systemcommandeditor/convert.py` | the conversion of 1.x commands and the 2.1 settings steps, no OctoPrint imports |
| `octoprint_systemcommandeditor/adapters.py` | calls to other plugins, MQTT reads, printer calls, and the command and control checks |
| `octoprint_systemcommandeditor/status.py` | the status checks, the On and Off patterns and the readout Format |
| `octoprint_systemcommandeditor/presets.py` | the ready-made presets and the state word lists |
| `octoprint_systemcommandeditor/templates/systemcommandeditor_settings.jinja2` | the settings pane and editor |
| `octoprint_systemcommandeditor/static/js/systemcommandeditor.js` | the settings pane and editor logic |
| `octoprint_systemcommandeditor/static/js/systemcommandeditor_menu.js` | icons, headings and controls in the System menu |
| `octoprint_systemcommandeditor/static/css/systemcommandeditor.css` | styles for both |
| `tests/` | pytest suites, Node tests, and the browser probes and live proofs |
