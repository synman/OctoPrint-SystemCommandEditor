# Glossary

Terms used in the System Command Editor (SCE) 2.1.0 docs. Daily use: [operators-guide.md](operators-guide.md). Install and upgrade: [install-guide.md](install-guide.md). Problems: [troubleshooting.md](troubleshooting.md). Overview: [README](../README.md).

<!-- Proof key. Each fact that states a count, a state, a default or a limit names its source in a hidden proof note. `__init__.py`, `status.py`, `adapters.py`, `presets.py` and `convert.py` are in `octoprint_systemcommandeditor/`. `settings.jinja2` is `octoprint_systemcommandeditor/templates/systemcommandeditor_settings.jinja2`. `editor.js` is `octoprint_systemcommandeditor/static/js/systemcommandeditor.js`. `menu.js` is `octoprint_systemcommandeditor/static/js/systemcommandeditor_menu.js`. Lines are from the code beside these docs. -->

## The menu and its parts

| Term | Meaning |
|---|---|
| **SCE** | System Command Editor, this plugin. Plugin id `systemcommandeditor`.<!-- proof: `__plugin_name__` in `__init__.py:734`; entry point `systemcommandeditor` in pyproject.toml:24-25 --> |
| **System menu** | The menu behind the power icon in OctoPrint's navigation bar. SCE draws your icons, headings, controls and readouts in it.<!-- proof: README.md:4, 40-42; `#navbar_systemmenu` in menu.js:1200 --> |
| **Settings page** | **Settings > Plugins > System Command Editor**, where you build the menu.<!-- proof: README.md:5 --> |
| **Command** | One entry in the menu that does something when you click it. It is a shell command, a link, G-code or an MQTT publish. Stored in OctoPrint's `system.actions`.<!-- proof: settings.jinja2:388-450; README.md:279-280 --> |
| **Custom command** | A command you made. The **Custom commands** list also holds sections and placed readouts, in menu order.<!-- proof: settings.jinja2:256-258 --> |
| **Built-in command** | OctoPrint's own Shutdown, Reboot, Restart and Restart in safe mode. Their name and what they run are set under **Settings > Server**. SCE lets you change their icon, heading, control and condition.<!-- proof: settings.jinja2:216-219; `CORE_COMMAND_SETTINGS` in `__init__.py:105-110`; editor.js:407 --> |
| **Section** | A divider line in the menu, with an optional heading. Added with **Add section**.<!-- proof: settings.jinja2:344, 357-360 --> |
| **Divider** | A section with no name: a plain line. In `system.actions` a section is an entry whose `action` is `divider`.<!-- proof: settings.jinja2:360; editor.js:8 --> |
| **Heading** | The name shown above the commands that follow a section. A built-in command has its own **Heading above**; Shutdown's is **System** by default.<!-- proof: settings.jinja2:371-374; `__init__.py:164` --> |
| **Plugin devices, Status, Maintenance** | Names of sections the presets create when they need one.<!-- proof: `PLUGIN_DIVIDER` in presets.py:891; `STATUS_SECTION` in `__init__.py:103`; `__init__.py:479` --> |
| **Icon** | A Font Awesome 6 icon class, such as `fa-solid fa-power-off`. The editor has an icon box with suggestions, a color picker and an invert button.<!-- proof: settings.jinja2:1-36 --> |
| **Busy icon** | The icon a command shows while it runs. Default `fa-solid fa-spinner`.<!-- proof: `__init__.py:174`; settings.jinja2:156-163 --> |
| **Success message** | An optional toast after a command finishes. Off by default. Background commands and failures always show a message.<!-- proof: `__init__.py:170`; settings.jinja2:151-154 --> |

## Controls

| Term | Meaning |
|---|---|
| **Control** | One row in the menu that gathers commands and shows a state. It has a type: Switch, Selector, Action or Readout.<!-- proof: editor.js:734-739; settings.jinja2:185 --> |
| **Switch** | A control for something that is on or off. Its commands have the roles On, Off, Restart and Safe mode restart.<!-- proof: editor.js:451-457 --> |
| **Selector** | A control that shows a drop-down. Each choice is a command with the role Choice. The row shows the name of the choice that matches the reading, or Unknown.<!-- proof: editor.js:459; menu.js:1371, 1386 --> |
| **Action** | A control that has one button for each command with the role Run. The row itself runs nothing. An action can show a status text under its name.<!-- proof: editor.js:458; menu.js:1358-1362, 1355 --> |
| **Readout** | A control that shows only a status text, with no buttons. It is drawn in the menu only where it is placed.<!-- proof: menu.js:1509-1520 --> |
| **Link** | A command of the kind Link: it opens a page in a new tab, and nothing is sent to OctoPrint. Not a control type. It can be a Run button inside an Action control.<!-- proof: menu.js:273-282, 1049-1053; editor.js:442-444 --> |
| **Role** | What a command does for its control. The roles are On, Off, Restart, Safe mode restart, Choice and Run. A switch offers the first four, an action offers Run, a selector offers Choice.<!-- proof: editor.js:143-150, 451-459 --> |
| **Choice role** | The role of a selector's command. It has a **Value**: the text the control reads when this choice is active.<!-- proof: editor.js:459, 466-469; settings.jinja2:47-48 --> |
| **Value** | On a Choice command, the text the control's reading must equal. Matching is on the whole output, trimmed.<!-- proof: status.py:47-49 --> |
| **Member** | A command that belongs to a control. In `system.actions` it carries the control's id as `group` and a `role`.<!-- proof: `API_ENTRY_KEYS` in `__init__.py:82-100`; menu.js:103-124 --> |
| **Placement** | A readout's place in the Custom commands list. It runs nothing and only names the readout. **Place in menu** makes one.<!-- proof: menu.js:296-299; settings.jinja2:200-202 --> |
| **Control id** | The hidden key of a control, made from its name. A rename makes a new one.<!-- proof: editor.js:828-835; `key_for` in presets.py:896-904 --> |

## Command kinds

| Term | Meaning |
|---|---|
| **Kind** | The choice in the command editor: **Shell command**, **Link**, **G-code** or **MQTT publish**.<!-- proof: editor.js:689-694 --> |
| **Shell command** | Runs in a shell as the user OctoPrint runs as.<!-- proof: settings.jinja2:446 --> |
| **G-code** | One G-code line per line, sent to the printer in order. Needs an operational printer.<!-- proof: settings.jinja2:393; adapters.py:291-297 --> |
| **MQTT publish** | Publishes a payload to a topic through the MQTT plugin. Offered only while that plugin is installed and enabled.<!-- proof: menu.js:786-790; `offers` in `__init__.py:208-211` --> |
| **Retained (MQTT)** | A broker keeps the last published message and sends it to new subscribers. SCE never sets the flag on a publish.<!-- proof: presets.py:590-592; `retained_publish` in convert.py:196 --> |
| **Plugin call** | A command that calls another plugin instead of a shell: a helper, an API command or a method. It runs through that plugin.<!-- proof: adapters.py:4-8, 77-104; settings.jinja2:419 --> |
| **Printer call / custom event** | Built-in kinds that run against OctoPrint itself: pause, resume, cancel, home, cool down, connect, disconnect, emergency stop, and firing a named event. They keep the kind they were saved with and show no Kind choice.<!-- proof: `PRINTER_CALLS` in adapters.py:278-287; `BUILTIN_RUN_KEYS` in adapters.py:257; editor.js:362 --> |
| **Helper** | A function another plugin exports in `__plugin_helpers__`. A plugin call can use one.<!-- proof: adapters.py:6, 85-90 --> |
| **Run now** | A button in the command editor that runs the saved command.<!-- proof: settings.jinja2:487; editor.js:598-604 --> |
| **Run in the background** | The menu does not wait for the command to finish. Use it for commands that stop or restart OctoPrint.<!-- proof: settings.jinja2:472-473 --> |
| **Require a recent login** | OctoPrint asks you to log in again before the command runs, if your login is not recent. Saved as `fresh_credentials`.<!-- proof: settings.jinja2:474; menu.js:1119-1121 --> |
| **Ignore errors** | A failure of the command does not raise an error toast.<!-- proof: settings.jinja2:475; menu.js:1147-1150 --> |
| **Confirmation** | A dialog before a command runs. It shows your message and the command as it will run. An empty message becomes "Are you sure?".<!-- proof: editor.js:585; settings.jinja2:468-469; menu.js:291-294 --> |

## Reading a control's state

| Term | Meaning |
|---|---|
| **Status command** | A shell command the server runs to find a control's state. It is stored as `status` on the control. A readout needs one, unless it has another source.<!-- proof: editor.js:838-841, 862 --> |
| **`status`** | The saved key for a shell status command.<!-- proof: editor.js:862 --> |
| **Read** | The other way to find a state: a plugin, an MQTT topic or the printer. Stored as `read` on the control.<!-- proof: editor.js:859-863; adapters.py:1-16 --> |
| **Plugin read** | A read that calls another plugin's helper, API command or method. With no patterns, a switch reads On when the read answers without an error.<!-- proof: adapters.py:77-104; status.py:224 --> |
| **MQTT read** | A read of the last message on a topic, through the MQTT plugin. The answer is empty text until a message arrives. Can take a **JSON field**.<!-- proof: adapters.py:133-163, 166-174 --> |
| **Printer values** | A read of the printer's own named values. Offered for readouts and actions only.<!-- proof: menu.js:516-524; adapters.py:372-398 --> |
| **Source** | The box in the control editor that picks where a state comes from: Shell status command, MQTT topic, Printer values, or a read a preset set up.<!-- proof: editor.js:806-815 --> |
| **State topic** | The MQTT topic a control reads.<!-- proof: settings.jinja2:583 --> |
| **JSON field** | Optional. Reads one field of a JSON payload. A payload that is not a JSON object is used as it is.<!-- proof: settings.jinja2:590-593; adapters.py:166-174 --> |
| **State** | What a check finds: On, Off, Unknown, or a text such as a choice value. A switch has On, Off or Unknown.<!-- proof: status.py:41-63, 212-224 --> |
| **Unknown** | The state when a check failed or matched nothing.<!-- proof: menu.js:235-242; status.py:41-43, 222-223 --> |
| **On pattern, Off pattern** | Regular expressions for a switch. The first one that matches the output decides. No match gives Unknown. With no patterns, exit code 0 means On and any other means Off.<!-- proof: status.py:212-224 --> |
| **Exit code** | The number a shell command returns. A shell status with no patterns uses it. A plugin or MQTT read has none, so with no patterns it reads On whenever it answers without an error.<!-- proof: status.py:224; adapters.py:190; editor.js:705 --> |
| **Regular expression** | A search pattern. SCE checks it with a search, so it can match part of the text. Use `^` and `$` to match all of it.<!-- proof: `re.search` in status.py:216-218 --> |
| **Reads now** | The line in the editor that shows what the control reads right now. It keeps the first 200 characters of the output.<!-- proof: settings.jinja2:609-612; status.py:9 --> |
| **Test** | The button that runs a shell status command from the editor. A shell status runs only on Test.<!-- proof: settings.jinja2:614; README.md:104-105 --> |
| **Matches** | The line under **Off pattern** that shows what the patterns make of the reading: On, Off, Unknown, or what the exit code decides.<!-- proof: settings.jinja2:686; editor.js:698-711 --> |
| **Shows as** | The line under **Format** that shows what the control would show.<!-- proof: settings.jinja2:638, 651 --> |
| **Status timeout** | The seconds a status command or plugin read may run before it is stopped and the control shows Unknown. From 1 to 3600, default 10. Saved as `status_timeout`.<!-- proof: `__init__.py:173, 291-304`; settings.jinja2:174-179 --> |
| **Live updates** | The System menu checks every control again on a timer while the menu is open. On by default. Saved as `live_updates`.<!-- proof: `__init__.py:171`; menu.js:1196-1208 --> |
| **Live interval** | The seconds between live updates. From 1 to 3600, default 5. Saved as `live_interval`. It also paces the editor's refresh, which runs even with live updates off.<!-- proof: `__init__.py:172`; settings.jinja2:168, 171; editor.js:1713-1714 --> |
| **Include in live updates** | A tick on a control with a read. Unticked saves `live: false`, and the control is skipped during live updates.<!-- proof: settings.jinja2:624; editor.js:1001, `__init__.py:230-232` --> |

## Format

| Term | Meaning |
|---|---|
| **Format** | Optional text on a readout or an action that shapes what it shows. It uses Python's format syntax.<!-- proof: settings.jinja2:629-671; editor.js:743 --> |
| **Token** | A name in curly braces in a Format, such as `{progress}` or `{temp_bed:.0f}`. Also: the `temp_` part of a temperature name, made from an item's name.<!-- proof: status.py:131-148, 180-197 --> |
| **`{value}`** | The token for a shell or MQTT readout's first line of output. A number is used only if the token has a format spec.<!-- proof: status.py:83-112 --> |
| **Format spec** | The part after a colon in a token, such as `.1f`.<!-- proof: status.py:88-102 --> |
| **Printer value names** | `state`, `progress`, `time_left`, `time_elapsed`, `file`, `z`, `temp_<item>` and `temp_<item>_target`.<!-- proof: `PRINTER_VALUE_KINDS` in `__init__.py:73-80`; adapters.py:380-398 --> |
| **Temperature item** | One of OctoPrint's temperature items, such as `tool0`, `bed`, `chamber` or a plugin's item. The printer profile's heaters are listed even when the printer reports nothing for them.<!-- proof: `heater_items` in presets.py:633-655; `_heater_names` in `__init__.py:384-386` --> |
| **Dash** | The `–` shown for a value the printer does not report. A number format does not change it.<!-- proof: `DASH` in status.py:116 --> |
| **Cannot use** | What the editor shows under Format when a field is refused.<!-- proof: editor.js:823-824 --> |

## Conditions

| Term | Meaning |
|---|---|
| **Condition** | A limit on when a command is available. It hides the command or grays it out.<!-- proof: settings.jinja2:108-139; menu.js:1295, 1315-1318 --> |
| **Printer state** | One of printing, paused, ready, offline or error.<!-- proof: editor.js:14; `printer_state` in `__init__.py:128-139` --> |
| **Control state** | The state word a control reads. For a command in a control, the condition can depend on it. The word is the first line of the read, cut at the first `:`.<!-- proof: `state_word` in adapters.py:193-201; settings.jinja2:71-105 --> |
| **State word** | See control state. A plugin read's state words come from its `state_values` helper, a built-in list, or a text box.<!-- proof: presets.py:1044-1065 --> |
| **Effect (Gray out, Hide)** | What happens to a command that is not available. Gray out keeps it visible with the reason as a tooltip. Hide removes it.<!-- proof: settings.jinja2:95-98, 129-132; adapters.py:204-213 --> |
| **Only when, Never when** | A control-state condition is "only when" or "never when" the control is in the chosen states. For printer states the words are "only while" and "except while".<!-- proof: settings.jinja2:80-83, 116-119 --> |
| **`state_values` helper** | A function with no arguments that a plugin exports to list its state words. It returns a list of strings.<!-- proof: `_helper_states` in presets.py:1029-1041 --> |

## Presets

| Term | Meaning |
|---|---|
| **Preset** | A ready-made control or command you add with **Add from presets**.<!-- proof: settings.jinja2:212 --> |
| **Add from presets** | The button that opens the **Presets** dialog. Tick a row and click **Apply** to add it, untick to remove it.<!-- proof: settings.jinja2:212, 498, 534; editor.js:1297-1347 --> |
| **Only show what this system has** | A filter in the Presets dialog. On when the dialog opens. It hides presets this system cannot use.<!-- proof: editor.js:1121, 1161; settings.jinja2:502 --> |
| **Preset marker** | The `preset` key on a control or command that marks it as made by a preset, so the picker can track it. A rename makes it your own.<!-- proof: editor.js:1632-1636; `mark_presets` in presets.py:346-401 --> |
| **Sample** | A preset the first start adds when this system supports it: Free disk, CPU temperature and Back up OctoPrint now.<!-- proof: presets.py:20, 48, 220 --> |
| **First start** | The first time SCE runs. With no controls yet, it adds the samples, the host and OctoPrint switches, the Connection switch and available plugin switches.<!-- proof: `__init__.py:406-417, 445-485` --> |
| **Passwordless sudo** | Letting the OctoPrint user run `sudo` without a password. Some presets need it.<!-- proof: `SUDO_CHECK` in presets.py:141; README.md:274-275 --> |
| **Webcam service** | A system service that streams a camera. Each known one is a switch preset.<!-- proof: `WEBCAM_SERVICES` in presets.py:786-798 --> |

## Storage and upgrades

| Term | Meaning |
|---|---|
| **`system.actions`** | OctoPrint's own list of System menu commands, stored in `config.yaml`. SCE keeps no copy.<!-- proof: `__init__.py:149-151, 528-537`; README.md:279-280 --> |
| **`config.yaml`** | OctoPrint's settings file. Holds `system.actions` and the plugin's settings.<!-- proof: README.md:279 --> |
| **`plugins.systemcommandeditor`** | The plugin's settings in `config.yaml`: `core`, `devices`, `success_toast`, `live_updates`, `live_interval`, `status_timeout`, `busy_icon`, `presets_loaded`.<!-- proof: `get_settings_defaults` in `__init__.py:159-176` --> |
| **`core` (settings)** | Icons, headings and control membership for OctoPrint's built-in commands.<!-- proof: `__init__.py:160-168`; README.md:282-283 --> |
| **`devices` (settings)** | The list of controls.<!-- proof: `__init__.py:169` --> |
| **Settings version** | The number that says which settings steps have run. Now 11.<!-- proof: `get_settings_version` in `__init__.py:178-179` --> |
| **Settings step** | A change OctoPrint runs once for each version the saved settings are behind. Each logs a line when it changes something.<!-- proof: `on_settings_migrate` in `__init__.py:550-571` --> |
| **Conversion (1.x to 2.0)** | The one-time merge of the plugin's old copy of the commands into `system.actions`.<!-- proof: `_convert_legacy_commands` in `__init__.py:655-683` --> |
| **Backup file** | `pre-2.0-backup-<YYYYMMDD-HHMMSS>.yaml` in the plugin's data folder, written before the conversion. Holds `system_actions` and `plugin_actions`.<!-- proof: `__init__.py:688-697` --> |
| **Plugin data folder** | `data/systemcommandeditor/` in OctoPrint's base folder.<!-- proof: README.md:293; `get_plugin_data_folder` in `__init__.py:689` --> |
| **`octoprint.log`** | OctoPrint's log. SCE writes its settings steps, first-start changes, conversion report, runs and read faults there. See [What it logs](../README.md#what-it-logs).<!-- proof: `self._logger` calls in `__init__.py` --> |
| **System permission** | The OctoPrint permission the plugin's API requires.<!-- proof: `__init__.py:189-191, 507-509` --> |
| **Settings permission** | The OctoPrint permission needed to test a reading, and for the editor to stage its changes for saving.<!-- proof: `__init__.py:197-199`; editor.js:1761 --> |
| **Plugin Manager** | OctoPrint's settings page to install and remove plugins. |
| **Software Update** | OctoPrint's updater. SCE registers as a `github_release` for `synman/OctoPrint-SystemCommandEditor`.<!-- proof: `get_update_information` in `__init__.py:720-731` --> |

## Other plugins named in the docs

| Term | Meaning |
|---|---|
| **PSU Control, TP-Link Smartplug, Tasmota, OctoRelay, GPIO Control, USB Relay Control** | Plugins whose switches SCE offers as presets.<!-- proof: `PLUGINS` in presets.py:597-606 --> |
| **MQTT plugin** | OctoPrint's MQTT plugin. SCE uses its `mqtt_subscribe` and `mqtt_publish` helpers.<!-- proof: adapters.py:145; presets.py:589-592 --> |
| **Better Grbl Support** | A plugin for Grbl lasers and CNC machines. SCE offers a **Grbl** action control for it.<!-- proof: presets.py:554-575 --> |
| **Grbl** | Open-source firmware for CNC machines and lasers. Its states, such as Idle and Alarm, are SCE's built-in state words for Better Grbl Support.<!-- proof: `STATE_LISTS` in presets.py:1016-1018 --> |
| **G-code** | The command language of 3D printers, lasers and CNC machines. A G-code command sends its lines to the printer.<!-- proof: adapters.py:291-297 --> |

<!-- Keeping this current: Update this glossary when a term in the other three docs is added, renamed or removed, and when any of these change: `__init__.py` (settings defaults and keys), `status.py` (patterns, Format, limits), `adapters.py` (reads and calls), `presets.py` (presets, state lists), `templates/systemcommandeditor_settings.jinja2` (UI labels), `static/js/systemcommandeditor.js` and `static/js/systemcommandeditor_menu.js` (editor and menu behavior). Re-check the line numbers in each `<!— proof: ... —>` after any edit to those files. -->
