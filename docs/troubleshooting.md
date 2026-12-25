# Troubleshooting

Symptom, cause and fix for System Command Editor (SCE) 2.1.1. Terms are in the [glossary](glossary.md). Daily use: [operators-guide.md](operators-guide.md). Install and upgrade: [install-guide.md](install-guide.md). Overview: [README](../README.md).

<!-- Proof key. Each fact names its source in a hidden proof note. `__init__.py`, `status.py`, `adapters.py` and `presets.py` are in `octoprint_systemcommandeditor/`. `settings.jinja2` is `octoprint_systemcommandeditor/templates/systemcommandeditor_settings.jinja2`. `editor.js` is `octoprint_systemcommandeditor/static/js/systemcommandeditor.js`. `menu.js` is `octoprint_systemcommandeditor/static/js/systemcommandeditor_menu.js`. Lines are from the code beside these docs. Only symptoms that the code can produce are listed. -->

## First, collect

- `octoprint.log`, in OctoPrint's `logs` folder. SCE logs its settings steps, its first-start changes and its conversion there. It also logs each command it runs or refuses, with the reason, and each control it cannot read. For every request and read, set `octoprint.plugins.systemcommandeditor` to DEBUG under **Settings > Logging**. No restart is needed.<!-- proof: `self._logger` calls in `__init__.py`; README.md, What it logs -->
- The **Reads now** and **Matches** lines in the control editor. They show what the menu would show.<!-- proof: README.md:111-112; settings.jinja2:609-612, 686 -->
- The browser's developer console, for a menu that looks wrong. SCE's menu code runs in the browser.<!-- proof: `get_assets` in `__init__.py:709-718` -->

## A row shows "Unknown"

The menu shows **Unknown** when a check ran and failed, or matched nothing.<!-- proof: menu.js:235-242, 1292, 1355, 1386, 1515 -->

Possible causes, in the order to check:

1. **The status command took too long.** It is stopped after the status timeout, and the result is "timeout". Fix: raise **Stop a status command after N seconds** (1 to 3600, default 10), or make the command faster.<!-- proof: status.py:34-37; `_status_timeout` in `__init__.py:291-304`; settings.jinja2:179 -->
2. **A plugin read took too long.** The error is "timed out". Same fix.<!-- proof: `run_with_timeout` in adapters.py:119-130 -->
3. **A switch's patterns matched nothing.** With at least one pattern set and no match, the state is unknown. Fix: open the control, click **Test**, and read **Matches**. It says "Neither: the menu shows Unknown". Adjust the **On pattern** and **Off pattern**. The patterns are regular expressions checked with a search, so `ON` also matches `STATION`. Use `^ON$` for a whole word.<!-- proof: status.py:216-223; editor.js:702 -->
4. **A pattern is not a valid regular expression.** The state is unknown.<!-- proof: status.py:220-221 -->
5. **A selector's output is not one of its choices' values.** The whole output, trimmed, must equal a choice's value.<!-- proof: status.py:47-49 -->
6. **The read returned an error**, such as a plugin that is missing. See the error table below.

Causes 1, 2 and 6 also leave one line in `octoprint.log`: "Could not read control '<id>': <error>". It comes back only when the error changes, and "reads again" follows when the control works.<!-- proof: `_log_reads` in `__init__.py:240-253` -->

Where the row shows it:

- A switch shows a dot and the word Unknown. Its power button is gray, with the tooltip "State unknown".<!-- proof: menu.js:1291-1293, 1320-1323 -->
- A selector shows Unknown on its row.<!-- proof: menu.js:1386 -->
- An action or a readout shows Unknown under or beside its name.<!-- proof: menu.js:1355, 1515 -->

## An MQTT readout shows nothing or Unknown

Check in this order:

1. Open the control and read **Reads now**. If it says `mqtt is not installed`, install and enable the MQTT plugin.
2. Check the **State topic** for typos. SCE subscribes the first time it reads a topic. Until a message arrives the value is empty.<!-- proof: adapters.py:141-154 -->
3. If the publisher sets the retain flag, the broker sends the last value as soon as SCE subscribes. If not, the value stays empty until the next message.
4. If the payload is a JSON object, set **JSON field** to the field you want.<!-- proof: adapters.py:166-174 -->
5. Check the **Format**. Use `{value}` with a number format, such as `{value:.1f} °C`. A Format that cannot be used shows the first line as it is.<!-- proof: status.py:83-112 -->
6. A readout with no place in Custom commands is not drawn at all. Click **Place in menu** on its row in Controls.<!-- proof: menu.js:1517-1520 -->
7. A read that takes too long shows Unknown. Raise **Stop a status command after N seconds**.

## "Not read yet" in the editor

**Reads now**, **Matches** or **Choice** says "Not read yet".<!-- proof: editor.js:549, 699, 783 -->

**Cause:** a shell status command runs only when you click **Test**. It never runs by itself while you edit.<!-- proof: README.md:104-105; editor.js:775-776; settings.jinja2:614 -->
**Fix:** click **Test** in the control editor. For a choice command, click **Test** in the command editor.<!-- proof: settings.jinja2:52 -->

A **Printer values** read is also never run by the choice read, so a choice command on such a control stays "Not read yet".<!-- proof: editor.js:495-497 -->

## "Could not read" in the editor

**Cause:** the editor's reading request failed. The editor shows the text "Could not read".<!-- proof: editor.js:300, 309 -->
**Fix:** check that you are logged in, and that your user has the System and Settings permissions. Testing a reading needs both.<!-- proof: `__init__.py:188-199` --> If the request still fails, check `octoprint.log`.

## A 403 on the plugin's calls

**Cause:** every call to the plugin's API needs OctoPrint's System permission, and a reading test needs the Settings permission as well. Without it the server answers 403.<!-- proof: `on_api_command` in `__init__.py:188-199`; `on_api_get` in `__init__.py:506-509` -->
**Fix:** give the user the permission, or log in as a user who has it.

A user without the System permission also cannot run a command from the menu. The click does nothing.<!-- proof: `_runGated` in menu.js:1112-1116 -->

A user without the Settings permission gets none of the editor's changes staged for saving: the editor's before-save step returns at once.<!-- proof: `onSettingsBeforeSave` in editor.js:1760-1762 -->

## Errors the editor or the menu shows

These are the exact texts the code produces. The first column is what you read.

| Text | Where | Cause | Fix |
|---|---|---|---|
| `timeout` | Reads now | a shell status command ran past the status timeout | raise the timeout, or speed up the command<!-- proof: status.py:36-37 --> |
| `timed out` | Reads now, toast | a plugin call ran past its limit | raise the status timeout, or check the plugin<!-- proof: adapters.py:127-128 --> |
| `<plugin> is not installed` | Reads now, toast | the named plugin is not found | install and enable it<!-- proof: adapters.py:82-83 --> |
| `<plugin> has no <name>` | Reads now, toast | the plugin has no such helper, method or API command | update the plugin, or pick a different read<!-- proof: adapters.py:87-89, 93-95, 98-100 --> |
| `mqtt is not installed` | Reads now | the MQTT plugin's `mqtt_subscribe` helper is not there | install and enable the MQTT plugin<!-- proof: adapters.py:145-148 --> |
| `<plugin>: <ErrorType>: <message>` | Reads now, toast | the plugin raised an error | fix the plugin or its settings<!-- proof: adapters.py:103-104 --> |
| `unsupported run kind` | toast | the command's run is not a kind SCE can run | recreate the command<!-- proof: adapters.py:102 --> |
| `unknown device` | status result | the menu asked for a control that no longer exists | reload the page<!-- proof: status.py:243-244 --> |
| `The printer is not connected` | toast | a G-code or printer call needs an operational printer | connect the printer first<!-- proof: adapters.py:255, 292-293, 304-305 --> |
| `No G-code to send` | toast | the G-code command has only blank lines | enter at least one line<!-- proof: adapters.py:295-296 --> |
| `Unknown printer call <name>` | toast | a command names a printer call SCE does not know | recreate it from a preset<!-- proof: adapters.py:301-303 --> |
| `Unknown printer read <name>` | Reads now | a control names a printer read SCE does not know | pick **Printer values**<!-- proof: adapters.py:420 --> |
| `Unknown temperature field <name>` | Reads now | a temperature read names a field other than `actual` or `target` | pick **Printer values**<!-- proof: adapters.py:352, 411-413 --> |
| `Not available while the printer is <state>` | toast | a printer-state limit refused the command | wait for another printer state<!-- proof: `_run` in `__init__.py:336-337` --> |
| `Only available while <states>` or `Not available while <states>` | tooltip on a grayed-out row | a printer-state limit | wait, or change the limit<!-- proof: menu.js:1040-1043; adapters.py:223-227 --> |
| `Not available while <control> is <state>` | tooltip on a grayed-out row | a control-state limit | wait for the control to change, or change the limit<!-- proof: adapters.py:246-247; menu.js:79 --> |

## A command fails with a toast

**Symptom:** a red toast says **The command "X" could not be executed.**<!-- proof: menu.js:1151-1154, 1167-1171 -->

**Cause:** the command failed. For a shell command, the toast adds the server's reply. For a plugin call, it adds one short sentence.<!-- proof: menu.js:1152, 1169-1170 -->
**Fix:** open the command and click **Run now**. For a plugin call, the error shows as a toast titled "The command failed". For a shell command, OctoPrint's own toast shows. Fix the command.<!-- proof: editor.js:1816-1834, 1847 -->

To hide the failure for a command that is allowed to fail, tick **Ignore errors**.<!-- proof: menu.js:1147-1150, 1163-1166; settings.jinja2:475 -->

If the toast has no detail line and the command is a plugin call, the server answered 404 or 400 and the toast carries no message. Causes: the command is not saved yet, or its run is not a kind SCE can run. `octoprint.log` says which: "no saved command with that id" or "unsupported run kind". Save, then try again.<!-- proof: `_run` in `__init__.py:328-334`; menu.js:1191 -->

## A command asks for my password

**Cause:** the command has **Require a recent login** ticked. If the login is not recent, OctoPrint asks you to log in again before it runs.<!-- proof: menu.js:1119-1121; settings.jinja2:474 -->
**Fix:** enter your password. If you cancel, the command is not run.<!-- proof: menu.js:1120-1121 -->

## Saving the settings asks for a password (OctoPrint 2.0)

**Cause:** OctoPrint 2.0 requires a recent login to change system commands.<!-- proof: README.md:44-45; this is OctoPrint's behavior, not checked in SCE's code -->
**Fix:** enter your password in the prompt, then **Save** again if needed.

## A switch is always On

**Cause:** a switch with a plugin read or an MQTT read, and no patterns, reads **On** whenever the read answers without an error. There is no exit code to tell On from Off.<!-- proof: status.py:224; adapters.py:190; editor.js:705 -->
**Fix:** set the **On pattern** and **Off pattern** for the text the read answers. **Matches** then shows what the patterns make of the answer.

With patterns set and the topic silent, the answer is empty text, which matches neither pattern, so the row shows Unknown until a message arrives.<!-- proof: adapters.py:141-154; status.py:222-223 -->

## A switch shows separate On and Off buttons and no state

**Cause:** the control has no status command and no read. A switch with no status shows separate On and Off buttons and no state.<!-- proof: menu.js:136-138, 245-247 -->
**Fix:** give the control a **Status command** or a plugin or MQTT read, and set the patterns.

## A control is not in the System menu

- **A switch, selector or action with no commands.** The menu draws one only when at least one of its commands is in OctoPrint's command list. Fix: add a command with **Control** set to it.<!-- proof: menu.js:998-1005, 1500 -->
- **A readout with no place.** A readout shows only where its placement is in Custom commands. Fix: click **Place in menu** on its row in Controls.<!-- proof: menu.js:1517-1520; settings.jinja2:200-202 -->
- **A command or control hidden by a limit.** Limits can hide a row. Fix: look at the command's limits.<!-- proof: menu.js:1281-1282, 1315 -->
- **The settings have not been saved.** Changes take effect on **Save**.<!-- proof: settings.jinja2:145 -->

## **Run now** is gray

**Cause:** the editor can run only a command that is saved exactly as shown. The tooltip says "Save your changes first".<!-- proof: editor.js:598-604 -->
**Fix:** click **Done**, then **Save** in the settings dialog, then open the command again.

A link has no **Run now**.<!-- proof: editor.js:599 -->

If you get a toast titled "Not available yet" that says "Save your changes, then try again.", the command is not in OctoPrint's list yet. Save the settings.<!-- proof: editor.js:1840-1844 -->

## **Done** is gray in an editor

The editor shows a message under the box that needs fixing.<!-- proof: `valid` in editor.js:490-493, 846 -->

| Message | Fix |
|---|---|
| A name is required. | type a name (editor.js:423, 837) |
| A command is required. | type the shell command (editor.js:431) |
| Enter at least one G-code line. | type a G-code line (editor.js:428) |
| Enter a topic. | type the MQTT topic (editor.js:429) |
| A URL is required for a link. | type the URL (editor.js:435) |
| A status command is required for a readout. | type the command, or pick another source (editor.js:840) |
| Enter a state topic. | type the state topic (editor.js:844) |
| Choose a role for this control. | pick a role (editor.js:464) |
| A value is required for a choice. | type the value (editor.js:468) |
| Choose a control that exists. | pick a control from the list (editor.js:473) |
| This switch already has that role on another entry. | give each role to one command per switch (editor.js:483-486) |
| This control already has custom commands, so a built-in command cannot use it. | pick another control (editor.js:480) |
| A built-in command already uses this control, so a custom command cannot use it. | pick another control (editor.js:481) |
| Choose at least one printer state. | tick a state, or untick **Limit to printer states** (editor.js:168) |
| Pick at least one state. | pick a control state, or untick the limit (editor.js:240) |

## "Cannot use ..." under Format, and a blank row

**Cause:** the Format names something that printer values do not allow. The editor shows "Cannot use" and the field as written. Refused: a name that is not in the list, `{value}`, a conversion such as `!r`, a number format on a text value, and a field inside the format spec.<!-- proof: editor.js:823-824; status.py:155-177 -->
**Fix:** use a name from the list under the Format box, and put number formats only on numbers. A misspelled `temp_` name is not refused; it shows a dash.<!-- proof: status.py:163-165 -->

The menu row stays blank until the Format is fixed.<!-- proof: `_values_text` in status.py:200-209 -->

## A readout shows a dash

**Cause:** the printer does not report that value. A dash `–` is shown, and a number format does not change it, so `{progress:.0f}%` with no job shows `–%`.<!-- proof: status.py:116, 168-169 -->
**Fix:** none needed. The dash goes away when the printer reports the value.

## A plain Format shows the raw text

**Cause:** on a shell or MQTT readout, a Format that cannot be used leaves the first line as it is. This includes a field other than `{value}`, a conversion, and a format spec the text cannot take.<!-- proof: status.py:83-112 -->
**Fix:** use `{value}` with a number format such as `{value:.1f}`, and make sure the status prints a number on its first line.

## The **MQTT topic** or **MQTT publish** choice is missing

**Cause:** these appear only while the MQTT plugin is installed and enabled. A control or command already saved with MQTT keeps its pick.<!-- proof: `offers` in `__init__.py:208-211`; menu.js:519-525, 786-790 -->
**Fix:** install and enable the MQTT plugin, then reopen the editor.

## **Printer values** is not in the Source box

**Cause:** it is offered only for readouts and actions.<!-- proof: menu.js:516-524 -->
**Fix:** change **Type** to Readout or Action.

## No **Control** states to pick

**Cause:** the control reads a number, such as the job's progress or a temperature, so it has no states. A control with no read and no status command offers none either.<!-- proof: `state_list` in presets.py:1053-1056; editor.js:273-277, 281-283 -->
**Fix:** none needed. Use a printer-state limit instead.

If the control is a plugin read and the plugin has no `state_values` helper, the picker is a text box. Type the state words, split by commas. A helper that fails counts as none, and `octoprint.log` says "The state_values helper of <plugin> failed", with the error. Better Grbl Support then shows its built-in list.<!-- proof: presets.py:1063-1065; settings.jinja2:92-94; editor.js:195-213 -->

## The presets dialog

- **"Could not check this system."** The request for the list failed. Close the dialog and open it again.<!-- proof: settings.jinja2:511; editor.js:1187 -->
- **"Checking this system…"** The dialog is still looking. Wait for it.<!-- proof: settings.jinja2:509 -->
- **"No presets to show."** Nothing is offered. Untick **Only show what this system has** to see everything, including what is not available.<!-- proof: settings.jinja2:513; editor.js:1121 -->
- **A row says "Not detected on this system".** The system or plugin it needs was not found.<!-- proof: editor.js:1197, 1213 -->
- **A row says "Needs passwordless sudo".** The command uses `sudo` and `sudo -n true` failed for the OctoPrint user.<!-- proof: presets.py:141, 306 -->
- **Apply is gray.** Nothing is ticked or unticked yet. Apply works only when a tick differs from what is added.<!-- proof: editor.js:1096-1098 -->

## Live updates make a TP-Link plug reset

**Cause:** TP-Link Smartplug before 2.0.4 opens a new connection for every read. An HS103 was seen resetting 6 of 15 connects made 1 second apart.<!-- proof: README.md:343-344; not checked in code -->
**Fix:** update TP-Link Smartplug to 2.0.4 or later. Or untick **Include in live updates** on the plug's control.<!-- proof: `_status` in `__init__.py:230-232` -->

## The menu feels slow, or the server is busy

**Cause:** each live update runs every status command on the OctoPrint server. A new update does not start while the last one is still running.<!-- proof: README.md:169-170; menu.js:1205-1206 -->
**Fix:** raise the interval (up to 3600 seconds), untick **Include in live updates** on slow controls, or turn live updates off in the options.<!-- proof: settings.jinja2:166-171; `__init__.py:230-232` -->

## The log says "Not converting system commands"

**Symptom:** after an upgrade from 1.x, `octoprint.log` says "Not converting system commands: the result would hold fewer commands than system.actions".<!-- proof: `__init__.py:663-668` -->

**Cause:** the merged list would have been shorter than what OctoPrint already has, so SCE wrote nothing. The plugin's old copy is left in place.<!-- proof: `__init__.py:663-669` -->
**Fix:** your existing commands are untouched. The backup file is in the plugin's data folder, `data/systemcommandeditor/` in OctoPrint's base folder, named `pre-2.0-backup-<date>.yaml`. It holds the two lists, `system_actions` and `plugin_actions`. Re-create what you need from it.<!-- proof: `__init__.py:659, 688-697`; README.md:308 --> See the [install guide](install-guide.md#upgrade-from-1x).

## The log says "Could not save a backup"

**Symptom:** `octoprint.log` says "Could not save a backup of the system commands to <path>".<!-- proof: `__init__.py:701` -->
**Cause:** the backup file could not be written, for example because the folder is not writable.
**Fix:** none needed for the conversion: it went on without the backup.<!-- proof: `__init__.py:700-701`, then `_convert_legacy_commands` continues at `__init__.py:661` --> Copy `config.yaml` by hand before you edit more.

<!-- Keeping this current: Add an entry when a fix lands whose symptom a user can hit. Re-check every text in the tables against `adapters.py`, `status.py`, `__init__.py`, `static/js/systemcommandeditor.js`, `static/js/systemcommandeditor_menu.js` and `templates/systemcommandeditor_settings.jinja2` when any of them change. Re-check line numbers in each `<!— proof: ... —>` after any edit to those files. -->
