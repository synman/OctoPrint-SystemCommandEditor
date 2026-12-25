# Operator's Guide

How to build and use controls, readouts, links and sections in the OctoPrint System menu with System Command Editor (SCE) 2.1.1.
Install it first: [install-guide.md](install-guide.md). Terms are in the [glossary](glossary.md).
When something goes wrong: [troubleshooting.md](troubleshooting.md). Overview and reference: [README](../README.md).

<!-- Proof key. Each fact below names its source in a hidden proof note. `__init__.py`, `status.py`, `adapters.py`, `presets.py` and `convert.py` are in `octoprint_systemcommandeditor/`. `settings.jinja2` is `octoprint_systemcommandeditor/templates/systemcommandeditor_settings.jinja2`. `editor.js` is `octoprint_systemcommandeditor/static/js/systemcommandeditor.js`. `menu.js` is `octoprint_systemcommandeditor/static/js/systemcommandeditor_menu.js`. Lines are from the code beside these docs. -->

## Where things are

| Place | What you do there |
|---|---|
| **Settings > Plugins > System Command Editor** | Build and edit everything.<!-- proof: README.md:5, `__plugin_name__` in `__init__.py:734` --> |
| The power icon in the navigation bar | The System menu. It shows your commands, controls and readouts.<!-- proof: README.md:4, `#navbar_systemmenu` in `menu.js:1200` --> |

Changes take effect when you click **Save** in the settings dialog.<!-- proof: settings.jinja2:145 -->

![The editor](../extras/screenshots/editor.png)

![The System menu](../extras/screenshots/menu.png)

## A tour of the settings page

From top to bottom<!-- proof: settings.jinja2:142-345 -->:

1. **Options.** Four settings. Their defaults:

   | Option | Default |
   |---|---|
   | Show a success message when a command finishes | off<!-- proof: `__init__.py:170` --> |
   | Busy icon | `fa-solid fa-spinner`<!-- proof: `__init__.py:174` --> |
   | Update control states and readouts while the System menu is open, every N seconds | on, 5 seconds<!-- proof: `__init__.py:171-172` --> |
   | Stop a status command after N seconds | 10 seconds<!-- proof: `__init__.py:173` --> |

2. **Controls.** One row per control. A control holds a state and the commands that drive it. The buttons below the list are **Add control** and **Add from presets**.<!-- proof: settings.jinja2:183-213 -->
3. **Built-in commands.** OctoPrint's own Shutdown, Reboot and Restart entries. This block shows only when OctoPrint has such commands set. What they run is set under **Server**, not here.<!-- proof: settings.jinja2:215-219, README.md:37-39 -->
4. **Custom commands.** Your own commands, section headings and placed readouts, in the order the System menu shows them. The buttons below the list are **Add command** and **Add section**.<!-- proof: settings.jinja2:256-258, 343-344 -->

Buttons on a row in Custom commands: a drag handle, **Move up**, **Move down**, **Edit**, **Duplicate** and **Delete**.<!-- proof: settings.jinja2:269, 315-335 --> Small badges show which options a command has: Asks for confirmation, Runs in the background, Requires a recent login, Ignores errors.<!-- proof: settings.jinja2:307-310 -->

A row in Controls has **Edit** and **Delete**. A readout that is not yet in the menu also has **Place in menu**.<!-- proof: settings.jinja2:200-205 -->

### The four control types

The **Type** box in the control editor offers Switch, Selector, Action and Readout.<!-- proof: editor.js:734-739 -->

- **Switch.** Power button for something that is on or off. Commands have the roles On, Off, Restart and Safe mode restart.<!-- proof: editor.js:451-457 -->
- **Selector.** A drop-down. Each choice is one command with the role Choice and a value.<!-- proof: editor.js:459, menu.js:1368-1411 -->
- **Action.** A row with one button for each command with the role Run. The row itself runs nothing.<!-- proof: editor.js:458, menu.js:1358-1362 -->
- **Readout.** Shows a status text and has no buttons. It appears in the menu only where it is placed in Custom commands.<!-- proof: menu.js:1509-1520 -->

A link is not a control type. It is a kind of command. See [Open a web page](#open-a-web-page-link).

### The four command kinds

The **Kind** box in the command editor offers Shell command, Link, G-code and MQTT publish. MQTT publish is offered only when the MQTT plugin is installed and enabled.<!-- proof: editor.js:689-694, `offers` in `__init__.py:208-211`; README.md:64-70 -->

## Add a smart-plug printer power switch

Goal: one row in the System menu that shows the plug's state and has a power button.

### With shell commands

You need two commands that turn the plug on and off. The example below is the one in the README for a Tasmota plug. Replace the address with yours.<!-- proof: README.md:265 -->

1. Open **Settings > Plugins > System Command Editor**.
2. Under Controls, click **Add control**. The **Add control** dialog opens.<!-- proof: editor.js:826, settings.jinja2:211 -->
3. **Type**: Switch.
4. **Name**: `Printer power`.
5. **Source**: Shell status command (the first pick).
6. **Status command**: a shell command that prints the plug's state. Leave it empty if you have none. With no status, the menu shows separate On and Off buttons instead of one power button.<!-- proof: a status is required only for a readout, editor.js:838-841; no status gives separate buttons, menu.js:131-138 -->
7. **On pattern** and **Off pattern**: regular expressions checked against what the status command printed. If it prints `ON` and `OFF`, use `^ON$` and `^OFF$`. The first pattern that matches decides the state. If neither matches, the state is Unknown. With no patterns, exit code 0 means On and any other exit code means Off.<!-- proof: status.py:212-224 -->
8. Click **Test**. The status command runs on the OctoPrint server. **Reads now** shows its output. **Matches** shows On, Off, or "Neither: the menu shows Unknown".<!-- proof: settings.jinja2:614-616, 686; editor.js:699-710 -->
9. Click **Done**. The control is in the Controls list. It is not in the System menu yet: a switch is drawn only once it has at least one command.<!-- proof: menu.js:998-1005, 1500 -->
10. Under Custom commands, click **Add command**. **Name**: `Printer on`. **Kind**: Shell command. **Command**: `curl -s "http://printer-plug.local/cm?cmnd=Power%20On"`. **Control**: Printer power. **Role**: On. Click **Done**.<!-- proof: settings.jinja2:381-446, 44-46 -->
11. Click **Add command** again. **Name**: `Printer off`. **Command**: `curl -s "http://printer-plug.local/cm?cmnd=Power%20Off"`. **Control**: Printer power. **Role**: Off.
12. Tick **Ask for confirmation before running** and type a message, such as `The hotend may still be hot.` Click **Done**.<!-- proof: settings.jinja2:464-466; README.md:273-274 -->
13. Click **Save** in the settings dialog.

What you see: open the System menu. A **Printer power** row shows a dot and the word On or Off. It has one power button. The button turns it Off while it is On, and On while it is Off. While the state is Unknown, the button is gray and its tooltip reads "State unknown".<!-- proof: menu.js:132-145, 1291-1293, 1320-1323 -->

The new commands are placed at the end of Custom commands. Move them where you want them. See [Reorder](#reorder-sections-controls-and-commands).

### With a plugin preset

If you run PSU Control, TP-Link Smartplug, Tasmota, OctoRelay, GPIO Control or USB Relay Control, a preset builds the control and its On and Off commands for you.<!-- proof: presets.py:597-606 -->

1. Open **Settings > Plugins > System Command Editor**.
2. Click **Add from presets**. The **Presets** dialog says "Checking this system…" while it looks.<!-- proof: settings.jinja2:498, 509 -->
3. Leave **Only show what this system has** ticked. It is on when the dialog opens.<!-- proof: editor.js:1121, 1161 -->
4. Under **Switches**, tick the plug. A plugin's rows come from the plugin's own settings:
   - PSU Control: one row, named `Printer power`.<!-- proof: presets.py:427-439 -->
   - TP-Link Smartplug: one row per plug that has an IP address, named by its label, or by the IP if it has no label.<!-- proof: presets.py:442-462 -->
   - Tasmota: the same, one row per plug that has an IP address.<!-- proof: presets.py:465-486 -->
   - OctoRelay: one row per active relay, `r1` to `r8`.<!-- proof: presets.py:489-509 -->
   - GPIO Control and USB Relay Control: one row per configured entry.<!-- proof: presets.py:512-551 -->
5. Click **Apply**.<!-- proof: settings.jinja2:534 -->
6. Click **Save** in the settings dialog.

What you see: a control and its On and Off commands, under a heading named **Plugin devices** in Custom commands. The On and Off commands carry the power icon in green and red.<!-- proof: editor.js:1285, `PLUGIN_DIVIDER` in presets.py:891; presets.py:410-413, 421-422 -->

A plugin preset reads the plugin's state, so the menu shows the state without a shell command. The preset sets the On and Off patterns for you. For example, the TP-Link preset matches `"currentState": "on"` and `"currentState": "off"`.<!-- proof: presets.py:452-458 -->

In the System menu, the plug looks like the shell example above: a dot, the word On or Off, and one power button. The preset sets no confirmation. Add one as in [Confirmation](#confirmation).

No row for your plug? With **Only show what this system has** ticked, a preset this system cannot use is hidden, and the dialog says how many with "N not available here". Untick it to see the row and the reason at its end. A TP-Link or Tasmota plug needs an IP address in its own plugin's settings.

TP-Link Smartplug needs version 2.0.4 or later for live updates. See [troubleshooting](troubleshooting.md#live-updates-make-a-tp-link-plug-reset).

To remove a preset later, open **Add from presets**, untick its row and click **Apply**. A row that is already added stays listed, even if the plugin is gone.<!-- proof: editor.js:1297-1347, README.md:185-189; menu.js:496-499 -->

## Add a readout: free disk space

A readout shows one line of text in the menu.

### From a preset

1. Click **Add from presets**.
2. Under **Readouts**, tick **Free disk**. Its row says "This system".<!-- proof: presets.py:17-18, editor.js:1171-1172 -->
3. Click **Apply**, then **Save**.

What you see: a **Free disk** row under a **Status** heading, with text such as `14Gi free`.<!-- proof: editor.js:1324, `STATUS_SECTION` in `__init__.py:103`; screenshot below -->

### By hand

1. Under Controls, click **Add control**.
2. **Type**: Readout. **Name**: `Free disk`.
3. **Source**: Shell status command.
4. **Status command**: `df -h / | awk 'NR==2{print $4" free"}'` (the command the Free disk preset uses). A readout needs a status command.<!-- proof: presets.py:21; editor.js:838-841 -->
5. Click **Test**. **Reads now** shows the first 200 characters of the output.<!-- proof: settings.jinja2:612, status.py:9 -->
6. Optional: type a **Format**. A format uses Python's format syntax with `{value}`, for example `{value:.1f}%` for a status command that prints a number. A number is used only if the format has a format spec after a colon; a bare `{value}` keeps the text. If the format cannot be used, the first line shows as it is. **Shows as** under the box shows the result.<!-- proof: status.py:83-112; settings.jinja2:634-646 -->
7. Click **Done**.

A new readout is placed at the end of Custom commands for you.<!-- proof: editor.js:1621-1625 --> A readout with no placement is not drawn in the menu.<!-- proof: menu.js:1517-1520 --> If you delete the placement, the control's row in Controls shows **Place in menu** to bring it back.<!-- proof: settings.jinja2:200-202 -->

The menu shows the first line of the output.<!-- proof: status.py:54-56 -->

![The System menu](../extras/screenshots/menu.png)

## Add a readout: chamber temperature over MQTT

You need the MQTT plugin installed and enabled, and a topic that carries the chamber temperature. The **MQTT topic** pick appears under **Source** only while the plugin is installed and enabled. A control already set to MQTT keeps the pick.<!-- proof: `sourcePick.choices` in menu.js:519-525, `offers` in `__init__.py:208-211` -->

1. Under Controls, click **Add control**.
2. **Type**: Readout. **Name**: `Chamber temperature`.
3. **Source**: MQTT topic.
4. **State topic**: the topic that carries the value. The box needs a topic before you can click **Done**.<!-- proof: editor.js:842-846 -->
5. **JSON field**: optional. If the payload is a JSON object, type the name of the field to show. A payload that is not a JSON object is used as it is.<!-- proof: adapters.py:166-174; settings.jinja2:589-594 -->
6. **Format**: for example `{value:.1f} °C`.
7. **Include in live updates** is ticked by default. Untick it to leave this readout out of live updates.<!-- proof: editor.js:761; `_status` in `__init__.py:230-232` -->
8. Read **Reads now** under the Source box. The topic is read when the editor opens. It is read again when you leave the State topic or JSON field box after typing in it. While the control is ticked for live updates, it is read again every live updates interval while the editor stays open.<!-- proof: README.md:104-109; editor.js:772-777, 1714 -->
9. Click **Done**, then **Save**.

Right after OctoPrint starts, the topic may have sent nothing yet. The plugin subscribes the first time it reads a topic, and the answer is empty text until a message arrives.<!-- proof: adapters.py:141-154 -->

## Add a selector: chamber heater presets

Goal: a drop-down with one entry per heater setting. The menu shows the name of the choice that matches the heater's current reading.

The example uses MQTT. Use your own topics and values.

1. Under Controls, click **Add control**. **Type**: Selector. **Name**: `Chamber Heater`.
2. **Source**: MQTT topic. **State topic**: the topic that carries the heater setpoint, such as `home/chamber/state`. Click **Done**. (A shell status command works too. The status text must equal a choice's value.)
3. Under Custom commands, click **Add command**.
4. **Name**: `PLA (45 °C)`. **Kind**: MQTT publish. **Topic**: the command topic, such as `home/chamber/set`. **Payload**: `45`.<!-- proof: settings.jinja2:400-411 -->
5. **Control**: Chamber Heater. **Role**: Choice. A **Value** box appears. Type `45`: the text the control reads when this choice is active.<!-- proof: settings.jinja2:42-48; editor.js:466-469 -->
6. Under the Value box, **Reads now** shows what the control reads now, and **Choice** says "Matches this choice" or "Does not match: the control reads something else now".<!-- proof: settings.jinja2:50-55; editor.js:708-710 -->
7. Click **Done**. Repeat steps 3 to 7 for each choice, such as `ABS / ASA (55 °C)` with payload and value `55`.
8. Click **Save**.

What you see: a **Chamber Heater** row with a small arrow. Hover it to open the choices. The choice that matches the reading carries a check mark and its name is shown on the row. When no choice matches, the row shows **Unknown**.<!-- proof: menu.js:1368-1411; matching is on the whole output, status.py:47-49 -->

Notes:

- An MQTT publish command is never retained.<!-- proof: presets.py:590-592 and `retained_publish` in convert.py:196 -->
- A Kind of MQTT publish needs the MQTT plugin. A saved MQTT publish stays editable without it.<!-- proof: README.md:69-70 -->

## Show print progress on an action row

An action row has buttons and an optional status text. This example uses the **Current job** preset, which has Pause, Resume and Cancel buttons and the progress under its name.

1. Click **Add from presets**.
2. Under **Actions**, tick **Current job**. Its row says "OctoPrint".<!-- proof: presets.py:706-720, 754; editor.js:1122-1128 -->
3. Click **Apply**, then **Save**.

The preset's Format is `{progress:.0f}% · {time_left} left`.<!-- proof: presets.py:719 -->

To change it:

1. Under Controls, click **Edit** (the pencil) beside **Current job**.
2. **Format**: type `{progress:.1f}% / {time_left} left`. Use `.0f` instead of `.1f` for a whole percent. You can click a name in the list under the box to add it at the caret.
3. **Shows as** previews the result. For example `42.7% / 1 h 18 min left`.
4. Click **Done**, then **Save**.

![Editing the Current job action](../extras/screenshots/command.png)

What you see: the menu shows the Current job name with the text under it, and the three buttons. Pause works only while printing, Resume only while paused, and Cancel while printing or paused. The buttons are gray when they do not apply.<!-- proof: presets.py:710-716; menu.js:1349-1357 -->

### The Format names

With **Source** set to **Printer values**, the Format picks values by name in curly braces. An empty Format is saved as `{state}`.<!-- proof: menu.js:549-553, adapters.py:372-398 -->

| Name | Value |
|---|---|
| `state` | the printer state, such as `Printing` |
| `progress` | percent done, a number |
| `time_left` | time left, such as `14 min` |
| `time_elapsed` | time the job has run, such as `1 h 05 min` |
| `file` | the job's file name |
| `z` | the current height, a number |
| `temp_<item>` | the actual temperature of a temperature item |
| `temp_<item>_target` | the target temperature of that item |

<!-- proof: `PRINTER_VALUE_KINDS` in `__init__.py:73-80`; `printer_values` in adapters.py:372-398 -->

- A value the printer does not report shows a dash, `–`, and a number format does not change the dash.<!-- proof: `DASH` in status.py:116, 168-169 -->
- A time reads as seconds under a minute (`59 s`), minutes under an hour (`14 min`), then hours and minutes (`1 h 05 min`).<!-- proof: status.py:119-128 -->
- A temperature name is `temp_` plus the item's name, with every character that is not a letter, digit or underscore turned into `_`. `my-sensor` gives `temp_my_sensor`. If two items would share a name, the later one gets `_2`, `_3` and so on.<!-- proof: status.py:131-148 -->
- A name that is not in the list, `{value}`, a conversion such as `!r`, or a number format on a text value is refused. The editor shows "Cannot use" and the field as written. A misspelled `temp_` name is still a name and shows a dash.<!-- proof: status.py:155-177; editor.js:823-824 -->
- Clicking a number name inserts it with a format spec: `{z:.2f}` for z and `{progress:.0f}` for the other numbers. Text names are inserted bare.<!-- proof: `_value_row` in `__init__.py:119-125` -->

## Open a web page (link)

A link command opens a page in a new tab. Nothing is sent to OctoPrint.

1. Under Custom commands, click **Add command**.
2. **Name**: `Camera snapshot`. **Kind**: Link.
3. **URL**: the page address. The command needs a URL.<!-- proof: settings.jinja2:433-438; editor.js:433-436 -->
4. Optional: **Control**. A link can join an Action control as a Run button. Only Action controls are offered for a link.<!-- proof: editor.js:442-444 -->
5. Optional: tick **Ask for confirmation before running**. The confirmation shows your message and `Link: <url>`.<!-- proof: menu.js:279-282, 1051-1061 -->
6. Click **Done**, then **Save**.

**Run now** is not offered for a link.<!-- proof: editor.js:599 -->

If a snapshot URL is set in OctoPrint's webcam settings, **Add from presets** also offers a **Webcam snapshot** link.<!-- proof: `_snapshot_url` in `__init__.py:398-404`; presets.py:776-780 -->

## Sections and headings

A section is a divider line in the menu with an optional heading above the commands that follow.

1. Click **Add section**. The **Add section** dialog opens.<!-- proof: editor.js:406-411 -->
2. **Section name**: `Printer`. Leave it empty for a plain divider line.<!-- proof: settings.jinja2:357-360 -->
3. Click **Done**, then **Save**.
4. Move the commands under the new section. See [Reorder](#reorder-sections-controls-and-commands).

The presets use the section names **Status** (readouts), **Maintenance** and **Plugin devices**. If a section with that name does not exist, the preset makes it at the end of the list.<!-- proof: editor.js:1225-1237, 1324; `__init__.py:479`; presets.py:891 -->

A built-in command can have a heading too. See [Built-in commands](#built-in-commands).

## Reorder sections, controls and commands

- Drag a row by its handle.<!-- proof: settings.jinja2:266-269 -->
- Or click **Move up** or **Move down** on the row.<!-- proof: settings.jinja2:315-316 -->
- A control's commands move together as one unit.<!-- proof: editor.js:2060-2062, 2072-2089 -->
- A heading moves with the whole block under it.<!-- proof: editor.js:2072-2075 -->
- A switch, selector or action is drawn in the menu where its first command sits. A readout is drawn where its placement is.<!-- proof: menu.js:1505, 1518-1519 -->

To make a copy, click **Duplicate** on a row.<!-- proof: settings.jinja2:326-333 -->

## Conditions: hide or gray out a command

A command can be limited in two ways. Each limit either grays the command out or hides it. A grayed-out command shows the reason in a tooltip.<!-- proof: menu.js:1295, 1316-1318; settings.jinja2:129-132 -->

### By printer state

1. Open the command with **Edit**.
2. Tick **Limit to printer states**.
3. Pick **only while** or **except while**, tick states, and pick **gray it out** or **hide it**.
4. Click **Done**, then **Save**.

The states are Printing, Paused, Ready, Offline and Error. At least one must be ticked.<!-- proof: settings.jinja2:111-132; editor.js:14, 168 -->

SCE reads the printer state in this order: paused, printing, error, ready if the printer is operational, else offline.<!-- proof: `printer_state` in `__init__.py:128-139` --> A paused print is Paused, not Printing. To hide a command for the whole print, tick both Printing and Paused.

### By control state

A command that belongs to a control can also depend on the control's state.

1. Open the command with **Edit**. **Control** and **Role** must be set.
2. Tick **Limit to <control> states**.
3. In the sentence **Available when <control> is:**, pick **Only when** or **Never when**, tick states, and pick **Gray out** or **Hide**.

<!-- proof: editor.js:243-244; settings.jinja2:75-100 -->

- The states are checkboxes when SCE knows the control's state words. Otherwise you type them, split by commas.<!-- proof: editor.js:195-213, 232-237; settings.jinja2:87-94 -->
- A control that reads a number, such as the job's progress or a temperature, has no states and offers no limit.<!-- proof: presets.py:1055-1056, editor.js:281-283 -->
- A state that is unknown never blocks a command. Matching ignores upper and lower case.<!-- proof: adapters.py:233-234, 243-244 -->
- A built-in OctoPrint command is never judged by its control's state.<!-- proof: settings.jinja2:72 shows the block only when the command is not built in; menu.js:47-52 -->

If you run a limited plugin call, G-code, printer action, event or MQTT command anyway, the server refuses it and gives the same reason. `octoprint.log` names the command and the reason. A shell command, a built-in OctoPrint command and a link are limited in the menu only: OctoPrint or your browser runs them, and neither knows the limit.<!-- proof: `_run` and `_refused` in `__init__.py:324-357` answer only entries with a `run` key; menu.js:1093 hands a shell command to OctoPrint's own `triggerCommand` -->

The presets set limits only where the command cannot work in that state. Examples: Pause runs only while printing, Resume only while paused, Home on the Printer control does not run while printing, and Better Grbl Support's Home runs only while the control reads Idle or Alarm.<!-- proof: presets.py:710-716, 725-726, 561-562 -->

## Confirmation

1. Open the command with **Edit**.
2. Tick **Ask for confirmation before running**.
3. Type a message. If you leave it empty, the message is "Are you sure?".<!-- proof: editor.js:585 -->
4. The dialog shows **The confirmation will show your message and this command:** and the command as it will run.<!-- proof: settings.jinja2:468-469 -->

The confirmation shows the command as it will run: a shell command as typed, a link as `Link: <url>`, G-code after `G-code:`, or a plugin call with its arguments.<!-- proof: menu.js:259-282, 291-294 -->

Other command options in the same editor: **Run in the background** (the menu does not wait; use it for commands that stop or restart OctoPrint), **Require a recent login**, and **Ignore errors**.<!-- proof: settings.jinja2:472-475 -->

**Run now** in the command editor runs the saved command. It is available only for a command that is saved exactly as shown. Its tooltip says "Save your changes first" when it is not.<!-- proof: editor.js:598-604 --> It really runs it, so a power-off command turns the device off. A shell command shows its confirmation first, through OctoPrint. A G-code, MQTT or plugin command runs at once, with no confirmation.<!-- proof: `self.run` in editor.js:1816-1847 -->

## Live updates

With live updates on, the System menu checks the state of every control again on a timer while the menu is open.<!-- proof: menu.js:1196-1208 -->

- Set it under **Update control states and readouts while the System menu is open, every N seconds**.
- The interval is from 1 to 3600 seconds. The default is 5.<!-- proof: settings.jinja2:168; `__init__.py:172`; menu.js:1198 -->
- Live updates is on by default.<!-- proof: `__init__.py:171` -->
- The menu also checks every control once when you open it.<!-- proof: menu.js:1590-1592 -->
- A check does not start while the last one is still running.<!-- proof: menu.js:1205 -->
- Each update runs every status command on the OctoPrint server.<!-- proof: README.md:166-170; menu.js:1206 -->
- A control saved with live off is skipped during live updates. Untick **Include in live updates** in the control's editor to do this.<!-- proof: `__init__.py:230-232`; menu.js:1210-1212 -->
- The same interval also paces the editors' refresh of printer values and plugin reads. That refresh runs even with live updates off, so the interval box stays editable then.<!-- proof: settings.jinja2:171; editor.js:1713-1714 -->

**Stop a status command after N seconds** is the time limit for a status command or plugin read. It is from 1 to 3600 seconds and 10 by default. A command that takes longer shows Unknown.<!-- proof: settings.jinja2:179; `_status_timeout` in `__init__.py:291-304`; `run_status` in status.py:21-38 -->

The editor waits 300 ms after you type before it reads a control again.<!-- proof: editor.js:317 -->

## Built-in commands

OctoPrint's own Shutdown, Reboot, Restart and Restart in safe mode commands show in the **Built-in commands** block, once they are set under **Settings > Server**.<!-- proof: `CORE_COMMAND_SETTINGS` in `__init__.py:105-110`; settings.jinja2:215-219 -->

1. Click the pencil beside a built-in command. The **Edit built-in command** dialog opens.<!-- proof: editor.js:407 -->
2. Change **Icon**, **Heading above**, **Control** and **Role**, or the condition. The command's name is shown but cannot be changed, and what it runs is not shown here.<!-- proof: settings.jinja2:365-377, 367-369 -->
3. Click **Done**, then **Save**.

Out of the box, Shutdown has the heading **System**. All four have icons.<!-- proof: `get_settings_defaults` in `__init__.py:163-168` -->

On first start with no controls, SCE groups them into two switches: one named after the host with Reboot (role Restart) and Shutdown (role Off), and an **OctoPrint** switch with Restart and Restart in safe mode. The presets dialog adds or removes these two.<!-- proof: presets.py:110-130; `_skin_system_entries` in `__init__.py:430-443`; editor.js:1301-1310 -->

A built-in command that is on a control cannot share it with a custom command.<!-- proof: editor.js:478-482 -->

## Backups of your commands

SCE stores your commands in OctoPrint's own `system.actions` setting in `config.yaml`. It keeps no copy of its own.<!-- proof: `__init__.py:149-151, 528-537` --> Controls and the options are saved in the plugin's settings in the same file, under `plugins.systemcommandeditor`.<!-- proof: `get_settings_defaults` in `__init__.py:162-176`; README.md:282-283 -->

SCE makes one backup automatically: a file written once when you upgrade from 1.x. See the [install guide](install-guide.md#upgrade-from-1x).

To back up your menu in any other case, copy `config.yaml` before you make big changes. SCE does not do it for you.<!-- proof: `_backup` is called only from `_convert_legacy_commands`, `__init__.py:659, 685-701` -->

## Add from presets: what is offered

**Add from presets** groups presets by the kind of control they make: Switches, Selectors, Actions, Readouts, and Commands (a preset that adds a command with no control). A kind with nothing to show has no heading. Within a kind, rows already added come first, then the rest by name.<!-- proof: editor.js:1122-1128, menu.js:469-506 -->

**Only show what this system has** hides a preset this system cannot use and says how many it left out, as "N not available here". Untick it to see all. A row that is not available says why at the end of its row. A row that is already added always stays listed.<!-- proof: editor.js:1150-1153, 1195-1198, menu.js:496-499 -->

Sources of presets:

| Source | What it offers |
|---|---|
| Host and OctoPrint switches | a host switch with reboot and shutdown, and an OctoPrint switch with restart and restart in safe mode<!-- proof: presets.py:110-114 --> |
| System readouts | Free disk, Free memory, Load, Uptime, CPU temperature, Power and throttling, IP address, Wi-Fi signal<!-- proof: presets.py:15-72 --> |
| Maintenance | Back up OctoPrint now, Delete timelapses older than 30 days, Delete logs older than 7 days, Sync the clock, Turn Wi-Fi power saving off, Update the system's packages<!-- proof: presets.py:196-197, 207-282 --> |
| Webcam services | one switch per known webcam or stream service, plus one for each camera named in the octoprint_deploy file, plus OctoPrint Docker<!-- proof: presets.py:786-886 --> |
| OctoPrint | Connection, Current job, Printer, G-code macros, Custom event, one temperature readout per heater, Printer value, and a Webcam snapshot link when a snapshot URL is set<!-- proof: presets.py:683-781 --> |
| Plugins | PSU Control, TP-Link Smartplug, Tasmota, OctoRelay, GPIO Control, USB Relay Control, Better Grbl Support, MQTT<!-- proof: presets.py:597-606 --> |

Notes:

- A maintenance row that needs `sudo` says "Needs passwordless sudo" when the system lacks it. A webcam service that is not on the system is marked "Not detected on this system".<!-- proof: presets.py:306, 885; editor.js:1197 -->
- **Printer** (home, cool down, emergency stop) says "Not for Grbl machines: use the Grbl control's Home and Reset".<!-- proof: presets.py:764-765 -->
- **Printer value** is a starting point for a readout of any other printer value. It starts with the Format `{state}`.<!-- proof: presets.py:769-774 -->
- An MQTT command never sets the retain flag.<!-- proof: presets.py:590-592 -->

## First start

When SCE starts for the first time and there are no controls yet, it adds the OctoPrint Connection switch, the host and OctoPrint switches, the readouts that this system supports (Free disk and CPU temperature when they work), the maintenance commands it detects (Back up OctoPrint now when OctoPrint's own command is found), and each plugin or webcam switch that is not marked unavailable.<!-- proof: `_load_sample_presets` in `__init__.py:445-485`; `first_start_presets` in presets.py:1068-1084; `sample` flags in presets.py:20, 48, 220 -->

This runs once.<!-- proof: `presets_loaded` in `__init__.py:175, 407-411, 484` -->

## For plugin authors: the `state_values` helper

A plugin can tell SCE which state words its status read can report. Export a helper named `state_values`: a function with no arguments that returns a list of strings. SCE calls it on the OctoPrint server and offers the words as checkboxes in the **Available when ... is:** picker.<!-- proof: `_helper_states` in presets.py:1029-1041 -->

```python
# in your plugin's __init__.py

def state_values():
    # the words this plugin's status read can report
    return ["On", "Off", "Fault"]

__plugin_helpers__ = {
    "state_values": state_values,
}
```

- A helper that is missing, raises, or returns anything other than a list of strings is ignored. One that raises also writes "The state_values helper of <plugin> failed" to `octoprint.log`.<!-- proof: presets.py:1033-1041 -->
- Without the helper, SCE uses a built-in list for Better Grbl Support: Idle, Run, Hold, Jog, Alarm, Door, Check, Home, Sleep, Reset and N/A. For any other plugin the picker is a text box.<!-- proof: `STATE_LISTS` in presets.py:1016-1018, 1057-1065 -->
- The word a control reports is the first line of its read text, cut at the first `:` and trimmed.<!-- proof: `state_word` in adapters.py:193-201 -->

<!-- Keeping this current: Update this guide when any of these change: `__init__.py` (settings defaults, `printer_state`, API, first start), `status.py` (patterns, Format, limits), `adapters.py` (reads, conditions), `presets.py` (presets and their names), `templates/systemcommandeditor_settings.jinja2` (UI labels), `static/js/systemcommandeditor.js` (editor behavior and messages), `static/js/systemcommandeditor_menu.js` (menu behavior). Re-check the line numbers in each `<!— proof: ... —>` after any edit to those files. -->
