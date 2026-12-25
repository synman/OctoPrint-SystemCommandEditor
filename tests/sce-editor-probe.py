#!/usr/bin/env python3
"""Browser probe for the System Command Editor settings editor (devices, roles, conditions, consent preview).

Run: ~/.virtualenvs/main/bin/python tests/sce-editor-probe.py   (env SCE_BASE, default http://127.0.0.1:5097)

GET /api/settings is fetched once through the route and answered with a fixture (two custom commands, a divider
named Webcam, no devices). POST /api/settings is captured and answered 200 with the posted settings merged into the
fixture; it is never forwarded, so no server setting changes. Prints one PASS or FAIL line per check and exits
non-zero on any FAIL.
"""
import copy
import json
import os
import re
import sys
import time

from playwright.sync_api import sync_playwright

BASE = os.environ.get("SCE_BASE", "http://127.0.0.1:5097")
SETTINGS_URL = "**/api/settings"
REAUTH_URL = "**/api/settings/reauthReq"
COMMANDS_URL = "**/api/system/commands"
PLUGIN_URL = "**/api/plugin/systemcommandeditor"
# built-in commands the core editor needs; a rig whose server.commands does not set them lists none
CORE_FIXTURE = [
    {"action": "shutdown", "name": "Shutdown system", "confirm": "Shutdown the system?"},
    {"action": "reboot", "name": "Reboot system", "confirm": "Reboot the system?"},
]
STATE_PICK = "label:has-text('{}') input"
FIXTURE_DEVICES = [
    {"id": "disk", "type": "readout", "name": "Disk", "icon": "fa-solid fa-hard-drive", "status": "df -h", "preset": "disk"},
    # made by hand with a preset's id but no marker: the picker must not count it as that preset
    {"id": "throttle", "type": "readout", "name": "My throttle", "icon": "fa-solid fa-bolt", "status": "echo ok"},
]
# answer to the presets call: one available preset, one unavailable, and one whose id is already a device
PRESETS = [
    {"id": "cpu", "type": "readout", "name": "CPU temperature", "icon": "fa-solid fa-microchip",
     "status": "vcgencmd measure_temp", "section": "Status", "sample": True, "available": True, "value": "42°C"},
    {"id": "throttle", "type": "readout", "name": "Throttling", "icon": "fa-solid fa-bolt",
     "status": "vcgencmd get_throttled", "section": "Status", "sample": True, "available": False, "value": ""},
    {"id": "disk", "type": "readout", "name": "Disk free", "icon": "fa-solid fa-hard-drive",
     "status": "df -h", "section": "Status", "sample": True, "available": True, "value": "18 GB"},
]

# maintenance answer: backup is a sample and available, Wi-Fi power saving is available with a sudo note, clock is unavailable
MAINTENANCE = [
    {"action": "backup_now", "name": "Back up OctoPrint now", "icon": "fa-solid fa-box-archive",
     "command": "octoprint --basedir /home/pi/.octoprint plugins backup:backup", "confirm": "", "async": True,
     "sample": True, "available": True, "note": ""},
    {"action": "wifi_powersave_off", "name": "Turn Wi-Fi power saving off", "icon": "fa-solid fa-wifi",
     "command": "sudo iw dev wlan0 set power_save off", "confirm": "", "async": False,
     "sample": False, "available": True, "note": "Needs passwordless sudo"},
    {"action": "sync_clock", "name": "Sync the clock", "icon": "fa-solid fa-clock-rotate-left",
     "command": "sudo chronyc makestep", "confirm": "", "async": False,
     "sample": False, "available": False, "note": ""},
]

# switches answer: the host and OctoPrint switches, as the server builds them; neither is in the fixture yet
SWITCHES = [
    {"id": "host", "type": "switch", "name": "probe-host", "icon": "fa-solid fa-server",
     "members": {"reboot": "restart", "shutdown": "off"}, "available": True},
    {"id": "octoprint", "type": "switch", "name": "OctoPrint", "icon": "fa-solid fa-print",
     "members": {"restart": "restart", "restart_safe": "safe_restart"}, "available": True},
]

# plugin presets answer: a PSU Control switch reading get_psu_state with On and Off runs, and a Better Grbl Support
# action reading state with one field, with Home and a confirmed Reset
SNAPSHOT_URL = "http://probe-octo.local/webcam/?action=snapshot"
PLUGINS = [
    {"plugin": "psucontrol", "name": "PSU Control", "presets": [
        {"preset": "psucontrol:psu", "name": "PSU Control",
         "control": {"type": "switch", "name": "PSU Control", "icon": "fa-solid fa-bolt",
                     "read": {"plugin": "psucontrol", "api": "get_psu_state"}},
         "commands": [
             {"name": "On", "run": {"plugin": "psucontrol", "api": "turn_psu_on"}, "role": "on"},
             {"name": "Off", "run": {"plugin": "psucontrol", "api": "turn_psu_off"}, "role": "off"}]}]},
    {"plugin": "bettergrblsupport", "name": "Better Grbl Support", "presets": [
        {"preset": "bettergrblsupport:grbl", "name": "Grbl",
         "control": {"type": "action", "name": "Grbl", "icon": "fa-solid fa-ruler",
                     "read": {"plugin": "bettergrblsupport", "api": "state", "field": "state"}},
         "commands": [
             {"name": "Home", "run": {"plugin": "bettergrblsupport", "api": "home"}, "role": "run",
              "icon": "fa-solid fa-house",
              "when_control": {"mode": "only", "states": ["Idle", "Alarm"], "effect": "disable"}},
             {"name": "Reset", "run": {"plugin": "bettergrblsupport", "api": "reset"}, "role": "run",
              "confirm": "Reset the controller?",
              "when": {"mode": "never", "states": ["printing"], "effect": "disable"}}]}]},
    # a webcam services group: one preset not detected (available false), a switch with a status and shell commands
    {"plugin": "webcam", "name": "Webcam services", "presets": [
        {"preset": "webcam:ustreamer", "name": "Webcam (ustreamer)", "available": False, "note": "",
         "control": {"type": "switch", "name": "Webcam (ustreamer)", "icon": "fa-solid fa-video",
                     "status": "systemctl is-active ustreamer.service",
                     "on_pattern": "^active$", "off_pattern": "^(inactive|failed)$"},
         "commands": [
             {"name": "Start", "command": "sudo systemctl start ustreamer", "role": "on",
              "icon": "fa-solid fa-power-off", "icon_color": "#00c800"},
             {"name": "Stop", "command": "sudo systemctl stop ustreamer", "role": "off",
              "icon": "fa-solid fa-power-off", "icon_color": "#c80000"},
             {"name": "Restart", "command": "sudo systemctl restart ustreamer", "role": "restart",
              "icon": "fa-solid fa-rotate-right"}]}]},
    # the OctoPrint group, as octoprint_presets() builds it with a snapshot URL: a command-only webcam link, and the
    # G-code macros control with its one named macro
    {"plugin": "octoprint", "name": "OctoPrint", "presets": [
        {"preset": "octoprint:snapshot", "name": "Webcam snapshot", "control": None,
         "commands": [{"name": "Webcam snapshot", "url": SNAPSHOT_URL, "icon": "fa-solid fa-camera"}]},
        {"preset": "octoprint:gcode", "name": "G-code macros",
         "control": {"type": "action", "name": "G-code macros", "icon": "fa-solid fa-terminal"},
         "commands": [{"name": "Show a message", "run": {"gcode": ["M117 Hello from System Commands"]}, "role": "run",
                       "icon": "fa-solid fa-paper-plane", "confirm": "Send this G-code?"}]}]},
]

FIXTURE_ACTIONS = [
    {"action": "divider", "name": "Webcam"},
    {"action": "laser_on_cmd", "name": "Laser on", "command": "echo on", "icon": "fa-solid fa-lightbulb"},
    {"action": "laser_off_cmd", "name": "Laser off", "command": "echo off", "icon": "fa-solid fa-circle"},
    # a hand edit that doubled a key: the pane renames the later one when it loads
    {"action": "laser_off_cmd", "name": "Spare twin", "command": "echo off twin"},
]

results = []
posts = []
# a control with a plugin read, added to the saved settings only by Phase S, so earlier phases see FIXTURE_DEVICES alone
GRBL_DEVICE = {"id": "grbl", "type": "action", "name": "Grbl", "icon": "fa-solid fa-microchip",
               "read": {"plugin": "bettergrblsupport", "helper": "state"}}
# a second control with a read and no commands, for Phase C: a built-in command may join only a control with no
# custom commands, so Grbl, which has some by then, cannot take one
SPINDLE_DEVICE = {"id": "spindle", "type": "action", "name": "Spindle", "icon": "fa-solid fa-fan",
                  "read": {"plugin": "bettergrblsupport", "helper": "state"}}
# the states calls the page made, and the words the fixture answers a plugin read with
state_calls = []
GRBL_WORDS = ["Idle", "Run", "Hold", "Jog", "Alarm", "Door", "Check", "Home", "Sleep", "Reset", "N/A"]
# plugin Run now: the run calls the probe saw, OctoPrint's own command executes (must stay empty for a plugin
# command), and the answer the route gives
runs = []
executes = []
RUN_ANSWER = {"ok": True, "output": "done"}
# the values call and the preview call the page makes: the calls the probe saw, the rows the values call answers
# with, and the preview answer for each format the checks type (any other format previews as blank and no error)
values_calls = []
values_times = []
preview_calls = []
VALUE_ROWS = [
    {"name": "state", "kind": "text", "now": "Printing", "insert": "{state}"},
    {"name": "progress", "kind": "number", "now": "41.2", "insert": "{progress:.0f}"},
    {"name": "temp_bed", "kind": "number", "now": "–", "insert": "{temp_bed:.0f}"},
]
PREVIEW_ANSWERS = {
    "{progress:.0f}%": {"text": "41%", "error": None},
    "{state:.0f}": {"text": "", "error": "{state:.0f}"},
    "{temp_bed:.0f}": {"text": "HELD", "error": None},
    "{state}": {"text": "Printing", "error": None},
}
# a preview for these formats is not answered until the probe releases it, so an older answer can arrive late
HELD_PREVIEWS = {"{temp_bed:.0f}"}
held_previews = []
# the reading calls the editor makes (the device as typed, with an output and exit when it evaluates a kept answer).
# READING_TEXT is what a control's read says, by control name; READING_HOLD counts how many of a control's calls are
# held until release_reading answers them, so a late answer can arrive after a newer one or after the editor moved on
reading_calls = []
reading_times = []
held_readings = []
READING_TEXT = {"Reads status": "42", "Reads long": "x" * 200, "Reads plugin": "on", "Reads plugin off": "on",
                "Reads mqtt": "live", "Reads mqtt empty": "", "Reads hold": "old", "Reads error": ""}
READING_HOLD = {}
# a control whose reading call is answered with a server error, so the editor's failure path runs
READING_FAIL = {"Reads fail"}
READING_TEXT.update({"Reads switch": "42", "Reads status switch": "42", "Reads plugin switch": "on"})
READING_TEXT.update({"Matches sw": "on", "Matches status sw": "on", "Matches exit": "", "Choice plugin": "on",
                     "Choice plugin b": "off", "Choice status": "on", "Choice mqtt set": "", "Choice live": "on"})
# the exit code a plugin read answers with when the control is not in this table: 0
READING_EXIT = {"Matches exit": 1}
# the offers call the editor makes when it opens: what the probe answers (MQTT installed or not) and the calls it saw
OFFERS = {"mqtt": False}
offers_calls = []
state = {"base": None, "current": None}
page = None


# the MQTT plugin's group, offered only while MQTT_INSTALLED is on, so the plugin rows of the earlier phases keep their
# counts; the MQTT phase turns it on for one picker and off again
MQTT_INSTALLED = {"on": False}
MQTT_GROUP = {"plugin": "mqtt", "name": "MQTT", "presets": [
    {"preset": "mqtt:readout", "name": "MQTT readout",
     "control": {"type": "readout", "name": "MQTT readout", "icon": "fa-solid fa-tower-broadcast",
                 "read": {"mqtt": "home/sensor/state"}, "format": "{value:.1f} units"},
     "commands": []},
    {"preset": "mqtt:switch", "name": "MQTT switch",
     "control": {"type": "switch", "name": "MQTT switch", "icon": "fa-solid fa-tower-broadcast",
                 "read": {"mqtt": "home/switch/state"}, "on_pattern": "^ON$", "off_pattern": "^OFF$"},
     "commands": [
         {"name": "On", "role": "on", "icon": "fa-solid fa-power-off", "icon_color": "#00c800",
          "run": {"plugin": "mqtt", "helper": "mqtt_publish", "args": {"topic": "home/switch/set", "payload": "ON"}}},
         {"name": "Off", "role": "off", "icon": "fa-solid fa-power-off", "icon_color": "#c80000",
          "run": {"plugin": "mqtt", "helper": "mqtt_publish", "args": {"topic": "home/switch/set", "payload": "OFF"}}}]}]}


def check(name, ok, detail=""):
    results.append(bool(ok))
    suffix = "" if ok or not detail else " -- " + detail
    print(("PASS: " if ok else "FAIL: ") + name + suffix, flush=True)


def deep_merge(target, patch):
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            deep_merge(target[key], value)
        else:
            target[key] = value
    return target


def handle_settings(route, request):
    if request.method == "POST":
        body = request.post_data_json or {}
        posts.append(copy.deepcopy(body))
        deep_merge(state["current"], body)
        route.fulfill(status=200, content_type="application/json", body=json.dumps(state["current"]))
        return
    if state["base"] is None:
        # the real response, once; only the parts the editor reads are replaced
        real = route.fetch().json()
        real.setdefault("system", {})["actions"] = copy.deepcopy(FIXTURE_ACTIONS)
        real.setdefault("plugins", {}).setdefault("systemcommandeditor", {})["devices"] = copy.deepcopy(FIXTURE_DEVICES)
        # the timing checks below were written for a 3 second refresh; the plugin's default is 5, so the fixture keeps 3
        real["plugins"]["systemcommandeditor"]["live_interval"] = 3
        state["base"] = real
        state["current"] = copy.deepcopy(real)
    route.fulfill(status=200, content_type="application/json", body=json.dumps(state["current"]))


def handle_presets(route, request):
    body = request.post_data_json or {} if request.method == "POST" else {}
    if body.get("command") == "states":
        # a plugin read answers its helper's words; a shell status answers free, with no list
        state_calls.append(copy.deepcopy(body))
        if "read" in body:
            answer = {"source": "helper", "states": GRBL_WORDS}
        else:
            answer = {"source": "free", "states": []}
        route.fulfill(status=200, content_type="application/json", body=json.dumps(answer))
        return
    if body.get("command") == "offers":
        offers_calls.append(copy.deepcopy(body))
        route.fulfill(status=200, content_type="application/json", body=json.dumps(OFFERS))
        return
    if body.get("command") == "values":
        values_calls.append(copy.deepcopy(body))
        values_times.append(time.time())
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"values": VALUE_ROWS}))
        return
    if body.get("command") == "preview":
        preview_calls.append(copy.deepcopy(body))
        answer = json.dumps(PREVIEW_ANSWERS.get(body.get("format"), {"text": "", "error": None}))
        if body.get("format") in HELD_PREVIEWS:
            held_previews.append((route, answer))
            return
        route.fulfill(status=200, content_type="application/json", body=answer)
        return
    if body.get("command") == "reading":
        # a control's reading: recorded, answered from READING_TEXT, never forwarded; a held one waits for release
        reading_calls.append(copy.deepcopy(body))
        reading_times.append(time.time())
        answer = json.dumps(reading_answer(body))
        name = (body.get("device") or {}).get("name")
        if name in READING_FAIL:
            route.fulfill(status=500, content_type="text/plain", body="boom")
            return
        if READING_HOLD.get(name, 0) > 0:
            READING_HOLD[name] -= 1
            held_readings.append((route, answer))
            return
        route.fulfill(status=200, content_type="application/json", body=answer)
        return
    if body.get("command") == "run":
        # a plugin command's Run now: recorded, answered from RUN_ANSWER, never forwarded
        runs.append(copy.deepcopy(body))
        route.fulfill(status=200, content_type="application/json", body=json.dumps(RUN_ANSWER))
        return
    if body.get("command") != "presets":
        route.continue_()
        return
    route.fulfill(status=200, content_type="application/json",
                  body=json.dumps({"presets": PRESETS, "maintenance": MAINTENANCE, "switches": SWITCHES,
                                   "plugins": PLUGINS + ([MQTT_GROUP] if MQTT_INSTALLED["on"] else [])}))


def handle_commands(route, request):
    if request.method != "GET":
        route.continue_()
        return
    real = route.fetch().json()
    core = list(real.get("core") or [])
    present = {c.get("action") for c in core}
    core += [c for c in CORE_FIXTURE if c["action"] not in present]
    real["core"] = core
    route.fulfill(status=200, content_type="application/json", body=json.dumps(real))


def handle_execute(route, request):
    # OctoPrint's own execute of a custom command: recorded and answered, never forwarded
    if request.method == "POST":
        executes.append(request.url)
        route.fulfill(status=204, body="")
        return
    route.continue_()


def visible(selector):
    return page.locator(selector).first.is_visible()


def wait_visible(selector, timeout=8000):
    page.locator(selector).first.wait_for(state="visible", timeout=timeout)


def wait_hidden(selector, timeout=8000):
    page.locator(selector).first.wait_for(state="hidden", timeout=timeout)


def show_all_presets():
    # the popup opens listing only what this system has; this turns that filter off
    box = page.locator("#sce-presets .sce-filter input")
    if box.is_checked():
        box.uncheck()


def command_row(name):
    return page.locator("#settings_plugin_systemcommandeditor .sce-command", has_text=name).first


def core_row(action):
    """The edit button of a built-in command: on its control row when grouped, on its own row when not."""
    button = page.locator("#settings_plugin_systemcommandeditor .sce-core-list button[data-core-action='%s']" % action)
    return button.first if button.count() else None


def open_settings():
    tab = 'a[href="#settings_plugin_systemcommandeditor"]'
    if not visible(tab):
        page.click("#navbar_show_settings")
        wait_visible(tab)
    page.click(tab)
    wait_visible("#settings_plugin_systemcommandeditor .sce-add-buttons")


def save_settings():
    if os.environ.get("SCE_DEBUG"):
        print("debug state: %s" % page.evaluate("""() => {
            const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
            const p = vm.settingsViewModel.settings.plugins.systemcommandeditor;
            return {perm: vm.loginState.hasPermission(vm.access.permissions.SETTINGS),
                    devices: ko.toJS(p.devices), dirty: vm._dirty, coreDirty: vm._coreDirty};
        }"""), flush=True)
    before = len(posts)
    page.click('[data-test-id="settings-save"]')
    end = time.time() + 8
    while len(posts) == before and time.time() < end:
        page.wait_for_timeout(100)
    page.wait_for_timeout(800)  # the settings dialog closes after a successful save
    return posts[-1] if len(posts) > before else None


def modal_done(modal):
    page.locator(modal + " .modal-footer .btn-primary").click()
    wait_hidden(modal)


def add_switch_device(name):
    page.get_by_role("button", name="Add control").click()
    wait_visible("#sce-device-editor")
    page.fill("#sce-device-name", name)
    modal_done("#sce-device-editor")


def custom_button(name):
    """The edit button of a custom command on its control row, when the command is grouped; else None."""
    action = page.evaluate(
        """(name) => { const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
            const e = vm.entries().find(x => x.action !== 'divider' && x.name === name); return e ? e.action : null; }""",
        name)
    if action is None:
        return None
    button = page.locator("#settings_plugin_systemcommandeditor button[data-action='%s']" % action)
    return button.first if button.count() else None


def edit_command(name, device=None, role=None):
    button = custom_button(name)
    if button is None:
        button = command_row(name).locator('button[title="Edit"]')
    button.click()
    wait_visible("#sce-editor")
    if device is not None:
        page.select_option("#sce-editor-device", label=device)
    if role is not None:
        page.select_option("#sce-editor .sce-role", value=role)


def core_actions():
    return page.evaluate(
        """() => [...document.querySelectorAll('#settings_plugin_systemcommandeditor .sce-core-list [data-core-action]')]
            .map(el => el.getAttribute('data-core-action'))""")


def core_edit(action, device, role, condition=False):
    button = core_row(action)
    if button is None:
        print("core actions on this rig: %s" % core_actions(), flush=True)
        return False
    button.click()
    wait_visible("#sce-editor")
    page.select_option("#sce-editor-device", label=device)
    page.select_option("#sce-editor .sce-role", value=role)
    if condition:
        page.check("#sce-editor label:has-text('Limit to printer states') input")
        page.select_option("#sce-editor .sce-condition select >> nth=0", value="never")
        page.check("#sce-editor .sce-state-picks " + STATE_PICK.format("Printing"))
    modal_done("#sce-editor")
    return True


def first_actions(body):
    return {a.get("action"): a for a in ((body.get("system") or {}).get("actions") or []) if isinstance(a, dict)}


def icon_picker_checks():
    """Icon suggestions in the command editor. Opens the 'Laser on' fixture command and cancels it at the end."""
    edit_command("Laser on")
    # the editor moves focus to its first field 300 ms after it opens; wait for that so it cannot steal the typing
    page.wait_for_function("() => document.activeElement && document.activeElement.id === 'sce-editor-name'",
                           timeout=5000)
    icon = page.locator("#sce-editor-icon")
    over = page.evaluate("""() => { const b = document.querySelector('#sce-editor .modal-body');
        return b.scrollWidth - b.clientWidth; }""")
    check("the command editor has no horizontal scroll", over <= 0, "overflow=%spx" % over)
    classes = page.locator("#sce-editor .sce-icon-suggest-item .sce-icon-suggest-cls")

    icon.click()
    icon.fill("")
    icon.type("trash", delay=30)
    wait_visible("#sce-editor .sce-icon-suggest-item")
    texts = classes.all_inner_texts()
    check("typing trash lists solid and regular trash-can",
          "fa-solid fa-trash-can" in texts and "fa-regular fa-trash-can" in texts, "items=%r" % texts)

    second = classes.nth(1).inner_text().strip()
    icon.press("ArrowDown")
    icon.press("Enter")
    check("ArrowDown then Enter sets the input to the second suggestion",
          icon.input_value() == second, "input=%r want=%r" % (icon.input_value(), second))
    check("picking hides the suggestion list", not visible("#sce-editor .sce-icon-suggest"))
    check("Enter does not close the modal", visible("#sce-editor"))

    icon.fill("")
    icon.type("fa-brands git", delay=30)
    wait_visible("#sce-editor .sce-icon-suggest-item")
    texts = classes.all_inner_texts()
    check("fa-brands git lists only brands classes",
          len(texts) > 0 and all(t.startswith("fa-brands ") for t in texts), "items=%d" % len(texts))

    icon.press("Escape")
    check("Escape hides the suggestion list", not visible("#sce-editor .sce-icon-suggest"))
    check("Escape leaves the typed text unchanged", icon.input_value() == "fa-brands git",
          "input=%r" % icon.input_value())
    check("Escape keeps the modal open", visible("#sce-editor"))

    # per-icon color: picking a color tints the preview and sets icon_color; the clear button empties it
    page.evaluate("""() => { const i = document.querySelector('#sce-editor .sce-icon-color input[type=color]');
        i.value = '#00ff00'; i.dispatchEvent(new Event('change', {bubbles: true})); }""")
    picked = page.evaluate("""() => ({
        color: ko.dataFor(document.querySelector('#sce-editor-icon')).iconColor(),
        preview: getComputedStyle(document.querySelector('#sce-editor .sce-icon-input .add-on i')).color})""")
    check("picking an icon color sets it and tints the preview",
          picked["color"] == "#00ff00" and picked["preview"] == "rgb(0, 255, 0)", json.dumps(picked))
    page.locator("#sce-editor .sce-icon-invert").click()
    inverted = page.evaluate("""() => ({on: ko.dataFor(document.querySelector('#sce-editor-icon')).iconInvert(),
        badge: document.querySelector('#sce-editor .sce-icon-input .add-on i').classList.contains('sce-icon-inverted')})""")
    check("the invert button turns the icon into an inverted badge", inverted["on"] and inverted["badge"],
          json.dumps(inverted))
    page.locator("#sce-editor .sce-icon-invert").click()
    page.locator("#sce-editor .sce-icon-color-clear").click()
    cleared = page.evaluate("() => ko.dataFor(document.querySelector('#sce-editor-icon')).iconColor()")
    check("the no-color button clears the icon color", cleared == "", "color=%r" % cleared)

    page.locator("#sce-editor .modal-footer .btn:has-text('Cancel')").click()
    wait_hidden("#sce-editor")

    # a new device's identifier follows its name: lowercase, with spaces and other characters turned into _
    page.get_by_role("button", name="Add control").click()
    wait_visible("#sce-device-editor")
    page.wait_for_timeout(400)
    over = page.evaluate("""() => { const b = document.querySelector('#sce-device-editor .modal-body');
        return b.scrollWidth - b.clientWidth; }""")
    check("the device editor has no horizontal scroll", over <= 0, "overflow=%spx" % over)
    check("no editor shows an identifier field",
          page.locator("#sce-device-editor label:has-text('Identifier'), #sce-editor label:has-text('Identifier')").count() == 0)
    got = {}
    for text in ("Chamber Light #2", "Wi-Fi  (5 GHz)", "Café plug", "Disk"):
        page.fill("#sce-device-name", text)
        got[text] = page.evaluate("() => ko.dataFor(document.querySelector('#sce-device-name')).key()")
    check("a new control's hidden key is built from its name, and a taken one gets _2",
          got == {"Chamber Light #2": "chamber_light_2", "Wi-Fi  (5 GHz)": "wi_fi_5_ghz", "Café plug": "cafe_plug",
                  "Disk": "disk_2"}, json.dumps(got))
    page.locator("#sce-device-editor .modal-footer .btn:has-text('Cancel')").click()
    wait_hidden("#sce-device-editor")

    # the hidden key follows a rename: an unchanged name keeps an existing key, even an old hand-typed one
    keys = page.evaluate("""() => {
        const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
        const out = {};
        vm.editor.show({action: 'Old.Key', name: 'Webcam on', command: 'echo on'});
        out.kept = vm.editor.key();
        vm.editor.name('Webcam power on');
        out.renamed = vm.editor.key();
        vm.deviceEditor.show({id: 'cam', type: 'switch', name: 'Camera'});
        out.controlKept = vm.deviceEditor.key();
        vm.deviceEditor.name('Front camera');
        out.controlRenamed = vm.deviceEditor.key();
        return out;
    }""")
    check("a rename makes a new hidden key and an unchanged name keeps the old one",
          keys == {"kept": "Old.Key", "renamed": "webcam_power_on", "controlKept": "cam", "controlRenamed": "front_camera"},
          json.dumps(keys))
    for modal in ("#sce-device-editor", "#sce-editor"):
        page.locator(modal + " .modal-footer .btn:has-text('Cancel')").click()
        wait_hidden(modal)


BUSY_PICKS = """() => [...document.querySelectorAll('#settings_plugin_systemcommandeditor .sce-busy-icon .sce-icon-picks button i')]
    .map(i => i.className.replace(' fa-fw', '').trim())"""


def busy_icon_checks():
    allowed = page.evaluate("() => window.SceModel.BUSY_ICONS.slice()")
    shown = page.evaluate(BUSY_PICKS)
    check("the busy-icon picker shows exactly the allowed icons", sorted(shown) == sorted(allowed),
          "shown=%s" % shown)
    page.click('#settings_plugin_systemcommandeditor .sce-busy-icon button[title="gear"]')
    preview = page.locator("#settings_plugin_systemcommandeditor .sce-busy-preview i").get_attribute("class") or ""
    check("the busy-icon preview spins the picked icon", "fa-gear" in preview and "fa-spin" in preview,
          "preview=%r" % preview)
    saved = save_settings()
    value = (((saved or {}).get("plugins") or {}).get("systemcommandeditor") or {}).get("busy_icon")
    check("picking an icon and saving stores it as busy_icon", value == "fa-solid fa-gear", "busy_icon=%r" % value)
    open_settings()  # the save closed the dialog; the phases after this work in it


LIST_VM = "(() => ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor')))()"


def set_list(entries, devices):
    """Replaces the custom list and controls in the open pane; the save path is not touched."""
    page.evaluate("""([entries, devices]) => {
        const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
        vm.devices(devices);
        vm.entries(entries);
    }""", [entries, devices])


def heading_row(name):
    """The custom list's heading row with this name; the core list's headings are not in the custom list."""
    return page.locator("#settings_plugin_systemcommandeditor .sce-row.sce-section").filter(
        has=page.locator(".sce-section-label", has_text=re.compile(r"^\s*%s\s*$" % re.escape(name)))).first


def control_row(member_action):
    """The custom list's control row that holds this member button."""
    return page.locator("#settings_plugin_systemcommandeditor .sce-row.sce-control").filter(
        has=page.locator("button[data-action='%s']" % member_action)).first


def list_names():
    """Each list entry as 'Name' for a command, '#Name' for a heading, in list order."""
    return page.evaluate("""() => {
        const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
        return vm.entries().map(e => e.action === 'divider' ? '#' + (e.name || '') : (e.name || e.action));
    }""")


def list_state():
    return page.evaluate("""() => {
        const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
        return {entries: ko.toJS(vm.entries()), devices: ko.toJS(vm.devices())};
    }""")


def list_ops_checks():
    """Section moves and drags, section and control duplicates, run duplicates, unlinking, the maintenance place, and
    the run text. Works on a fixture list set through the open pane; never saves over the rig."""
    open_settings()
    ctl_devices = [{"id": "ctl", "type": "action", "name": "Ctl", "icon": "fa-solid fa-play"}]
    set_list([
        {"action": "divider", "name": "S"},
        {"action": "s_cmd", "name": "Plain S", "command": "echo s"},
        {"action": "ctl_on", "name": "Ctl on", "group": "ctl", "role": "run", "command": "echo on"},
        {"action": "ctl_off", "name": "Ctl off", "group": "ctl", "role": "run", "command": "echo off"},
        {"action": "divider", "name": "T"},
        {"action": "t_cmd", "name": "Plain T", "command": "echo t"},
    ], ctl_devices)
    page.wait_for_timeout(200)

    # Up on the heading below S moves its whole block above S
    heading_row("T").locator("button[title='Move up']").click()
    names = list_names()
    check("Up on a heading moves its whole block above the heading before it",
          names == ["#T", "Plain T", "#S", "Plain S", "Ctl on", "Ctl off"], "names=%s" % names)

    # dragging the heading S onto the heading T moves S's block above T
    heading_row("S").drag_to(heading_row("T"))
    names = list_names()
    check("dragging a heading moves its block to the drop place",
          names == ["#S", "Plain S", "Ctl on", "Ctl off", "#T", "Plain T"], "names=%s" % names)

    # Duplicate on the heading S: "Copy of S" right after S with copies of its items, the copied control joined
    heading_row("S").locator("button[title='Duplicate']").click()
    names = list_names()
    check("Duplicate on a heading adds Copy of S right after S with copies of its items",
          names == ["#S", "Plain S", "Ctl on", "Ctl off", "#Copy of S", "Copy of Plain S", "Ctl on", "Ctl off",
                    "#T", "Plain T"], "names=%s" % names)
    state_now = list_state()
    copied = [d for d in state_now["devices"] if d["name"] == "Copy 2 of Ctl" or d["name"] == "Copy of Ctl"]
    joined = [e for e in state_now["entries"] if copied and e.get("group") == copied[-1]["id"]]
    check("the section copy's control is joined to its copied members", len(copied) == 1 and len(joined) == 2,
          "devices=%s" % [d["name"] for d in state_now["devices"]])

    # the control row's copy button adds a Copy of control with its custom members right after the original unit
    control_row("ctl_on").locator("button[title='Duplicate']").click()
    state_now = list_state()
    ctl_copies = [d for d in state_now["devices"] if d["name"].startswith("Copy") and d["name"].endswith("of Ctl")]
    names = list_names()
    check("the control row's copy button adds a Copy of control after the original unit",
          len(ctl_copies) == 2 and names[2:5] == ["Ctl on", "Ctl off", "Ctl on"], "names=%s" % names)

    # a run command's Duplicate keeps its control and lands right after it
    custom_button("Ctl on").click()
    wait_visible("#sce-editor")
    page.locator("#sce-editor .modal-footer .btn:has-text('Duplicate')").click()
    wait_hidden("#sce-editor")
    state_now = list_state()
    ctl_on = [e for e in state_now["entries"] if e.get("name") == "Ctl on"][0]
    names = list_names()
    after = [e for e in state_now["entries"] if e.get("name") == "Copy of Ctl on"]
    check("a run command's Duplicate keeps its control and lands right after it",
          len(after) == 1 and after[0].get("group") == ctl_on.get("group") and
          names.index("Copy of Ctl on") == names.index("Ctl on") + 1, "names=%s" % names)

    # renaming a preset-made command drops the marker from every record of that preset
    set_list([
        {"action": "pz_run", "name": "Preset run", "group": "pz", "role": "run", "command": "echo p", "preset": "pset"},
        {"action": "pz_two", "name": "Preset two", "group": "pz", "role": "run", "command": "echo q", "preset": "pset"},
    ], [{"id": "pz", "type": "action", "name": "Preset ctl", "icon": "fa-solid fa-play", "preset": "pset"}])
    page.wait_for_timeout(200)
    custom_button("Preset run").click()
    wait_visible("#sce-editor")
    page.fill("#sce-editor-name", "Renamed run")
    modal_done("#sce-editor")
    state_now = list_state()
    marked = [x for x in state_now["entries"] + state_now["devices"] if x.get("preset") == "pset"]
    check("renaming a preset-made command drops the marker from every record of its preset", marked == [],
          "marked=%s" % [x.get("name") for x in marked])

    # renaming the host switch keeps its marker
    set_list([], [{"id": "host", "type": "switch", "name": "Host", "icon": "fa-solid fa-server", "preset": "host"}])
    page.wait_for_timeout(200)
    page.evaluate("() => { const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor')); vm.editDevice(vm.devices()[0]); }")
    wait_visible("#sce-device-editor")
    page.fill("#sce-device-name", "Host renamed")
    modal_done("#sce-device-editor")
    state_now = list_state()
    check("renaming the host switch keeps its preset marker",
          state_now["devices"][0].get("preset") == "host" and state_now["devices"][0]["name"] == "Host renamed",
          "devices=%s" % state_now["devices"])

    # detaching one preset command drops only its marker
    set_list([
        {"action": "pd_a", "name": "Detach a", "group": "pd", "role": "run", "command": "echo a", "preset": "pdset"},
        {"action": "pd_b", "name": "Keep b", "group": "pd", "role": "run", "command": "echo b", "preset": "pdset"},
    ], [{"id": "pd", "type": "action", "name": "Detach ctl", "icon": "fa-solid fa-play", "preset": "pdset"}])
    page.wait_for_timeout(200)
    custom_button("Detach a").click()
    wait_visible("#sce-editor")
    page.select_option("#sce-editor-device", label="None")
    modal_done("#sce-editor")
    state_now = list_state()
    kept = {x.get("name"): x.get("preset") for x in state_now["entries"] + state_now["devices"]}
    check("detaching one preset command drops only its marker",
          kept.get("Detach a") is None and kept.get("Keep b") == "pdset" and kept.get("Detach ctl") == "pdset",
          "markers=%s" % kept)

    # ticking a maintenance preset when Maintenance is not last places it at the end of that section
    set_list([
        {"action": "divider", "name": "Maintenance"},
        {"action": "maint_x", "name": "Maint X", "command": "echo x"},
        {"action": "divider", "name": "Other"},
        {"action": "other_cmd", "name": "Other cmd", "command": "echo o"},
    ], [])
    page.wait_for_timeout(200)
    page.evaluate("""() => { const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
        vm.presets.open(); }""")
    page.wait_for_function("""() => { const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
        return !vm.presets.loading() && vm.presets.maintenance().length > 0; }""", timeout=8000)
    page.evaluate("""() => { const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
        vm.presets.maintenance().find(r => r.item.action === 'backup_now').checked(true);
        vm.presets.apply(); }""")
    page.wait_for_timeout(200)
    names = list_names()
    check("a ticked maintenance preset lands at the end of the Maintenance section",
          names == ["#Maintenance", "Maint X", "Back up OctoPrint now", "#Other", "Other cmd"], "names=%s" % names)

    # the confirmation preview and the row code column show the run text, G-code from its lines
    set_list([{"action": "gc", "name": "Send macro", "run": {"gcode": ["M117 hi", "G28"]}, "role": ""}], [])
    page.wait_for_timeout(200)
    code = page.locator("#settings_plugin_systemcommandeditor .sce-row", has_text="Send macro").locator(".sce-cmd").first.text_content() or ""
    check("the row code column shows the G-code run text", code.startswith("G-code: ") and "M117 hi" in code, "code=%r" % code)
    edit_command("Send macro")
    page.check("#sce-editor label.checkbox:has-text('Ask for confirmation') input")
    wait_visible("#sce-editor .sce-preview-command")
    preview = page.locator("#sce-editor .sce-preview-command").first.text_content() or ""
    check("the confirmation preview shows the G-code run text", preview.startswith("G-code: ") and "G28" in preview,
          "preview=%r" % preview)
    page.locator("#sce-editor .modal-footer .btn:has-text('Cancel')").click()
    wait_hidden("#sce-editor")

    # renaming a preset-made control unlinks it: every control and entry of that preset loses its marker
    set_list([
        {"action": "pc_a", "name": "Preset a", "group": "pc", "role": "run", "command": "echo a", "preset": "pcset"},
        {"action": "pc_b", "name": "Preset b", "group": "pc", "role": "run", "command": "echo b", "preset": "pcset"},
    ], [{"id": "pc", "type": "action", "name": "Preset ctl", "icon": "fa-solid fa-play", "preset": "pcset"}])
    page.wait_for_timeout(200)
    page.evaluate("() => { const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor')); vm.editDevice(vm.devices()[0]); }")
    wait_visible("#sce-device-editor")
    page.fill("#sce-device-name", "Preset ctl renamed")
    modal_done("#sce-device-editor")
    state_now = list_state()
    still = [x.get("name") for x in state_now["entries"] + state_now["devices"] if x.get("preset") == "pcset"]
    check("renaming a preset-made control drops the marker from every record of its preset", still == [],
          "still marked=%s" % still)

    # the confirmation preview shows the G-code lines as typed in the box now, not the saved run
    set_list([{"action": "gcx", "name": "Macro typed", "run": {"gcode": ["M117 saved"]}}], [])
    page.wait_for_timeout(200)
    edit_command("Macro typed")
    page.check("#sce-editor label.checkbox:has-text('Ask for confirmation') input")
    page.fill("#sce-editor-gcode", "M117 typed\nG4 P1")
    page.wait_for_timeout(200)
    typed_preview = page.locator("#sce-editor .sce-preview-command").first.text_content() or ""
    check("the confirmation preview shows the G-code lines typed in the box, not the saved run",
          "M117 typed" in typed_preview and "G4 P1" in typed_preview and "M117 saved" not in typed_preview,
          "preview=%r" % typed_preview)
    page.locator("#sce-editor .modal-footer .btn:has-text('Cancel')").click()
    wait_hidden("#sce-editor")

    # a heading's Move buttons are block moves: the last heading cannot move down, the first cannot move up
    set_list([
        {"action": "divider", "name": "S"},
        {"action": "s_only", "name": "Only S", "command": "echo s"},
        {"action": "divider", "name": "T"},
        {"action": "t_only", "name": "Only T", "command": "echo t"},
    ], [])
    page.wait_for_timeout(200)
    last_down = heading_row("T").locator("button[title='Move down']").is_disabled()
    first_up = heading_row("S").locator("button[title='Move up']").is_disabled()
    first_down = heading_row("S").locator("button[title='Move down']").is_disabled()
    check("the last heading's Move down is disabled, and the first heading's Move up is disabled",
          last_down and first_up and not first_down,
          "last_down=%s first_up=%s first_down=%s" % (last_down, first_up, first_down))

    # duplicating a placed readout control: its new placement is keyed by the copy's id, as placementKey gives it
    set_list([{"action": "rdo", "name": "Readout one", "device": "rdo"}],
             [{"id": "rdo", "type": "readout", "name": "Readout one", "icon": "fa-solid fa-hard-drive", "status": "echo r"}])
    page.wait_for_timeout(200)
    page.evaluate("() => { const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor')); vm.editDevice(vm.devices()[0]); }")
    wait_visible("#sce-device-editor")
    page.locator("#sce-device-editor .modal-footer button:has-text('Duplicate')").click()
    wait_hidden("#sce-device-editor")
    state_now = list_state()
    copy_dev = [d for d in state_now["devices"] if d.get("name") == "Copy of Readout one"]
    placements = [e for e in state_now["entries"] if copy_dev and e.get("device") == copy_dev[0]["id"]]
    check("a duplicated readout's placement is keyed by the copy's id",
          len(placements) == 1 and placements[0].get("action") == copy_dev[0]["id"],
          "device=%s placements=%s" % (copy_dev, placements))

    # a placed readout's row in Custom commands has a Duplicate button; clicking it and saving adds one readout device with
    # the original's status under a new id, and one placement for it right after the original's placement
    set_list([{"action": "rdo", "name": "Readout one", "device": "rdo"}],
             [{"id": "rdo", "type": "readout", "name": "Readout one", "icon": "fa-solid fa-hard-drive", "status": "echo r"}])
    page.wait_for_timeout(200)
    # the Custom commands list: the sce-list that follows its heading; the Controls and Built-in lists are other containers
    custom_list = page.locator("#settings_plugin_systemcommandeditor").locator(
        "xpath=.//h4[contains(@class,'sce-group-title')][normalize-space()='Custom commands']"
        "/following-sibling::div[contains(@class,'sce-list')][1]")
    placed_row = custom_list.locator(".sce-row").filter(
        has=page.locator(".sce-name", has_text=re.compile(r"^\s*Readout one\s*$"))).first
    dup_buttons = placed_row.locator("button[title='Duplicate']")
    check("a placed readout's row has a Duplicate button", dup_buttons.count() == 1, "count=%d" % dup_buttons.count())
    dup_buttons.click()
    body = save_settings() or {}
    saved_devices = ((body.get("plugins") or {}).get("systemcommandeditor") or {}).get("devices") or []
    saved_actions = list((body.get("system") or {}).get("actions") or [])
    originals = [d for d in saved_devices if d.get("id") == "rdo"]
    copies = [d for d in saved_devices if d.get("name") == "Copy of Readout one"]
    copy_id = copies[0].get("id") if len(copies) == 1 else None
    check("saving after Duplicate on a placed readout adds one readout with the original's status under a new id",
          len(originals) == 1 and len(copies) == 1 and copy_id != "rdo" and copies[0].get("type") == "readout"
          and copies[0].get("status") == "echo r" and originals[0].get("status") == "echo r",
          json.dumps({"originals": originals, "copies": copies}))
    rdo_at = [i for i, a in enumerate(saved_actions) if a.get("device") == "rdo"]
    copy_at = [i for i, a in enumerate(saved_actions) if copy_id and a.get("device") == copy_id]
    check("the copy's placement is one entry named by the copy's id, right after the original's placement",
          len(rdo_at) == 1 and len(copy_at) == 1 and copy_at[0] == rdo_at[0] + 1
          and saved_actions[copy_at[0]].get("action") == copy_id,
          json.dumps({"rdo_at": rdo_at, "copy_at": copy_at, "actions": saved_actions}))



def format_checks():
    """A readout's Format field: shown for readouts, saved as format, reloaded on reopen, hidden for a switch."""
    open_settings()
    page.get_by_role("button", name="Add control").click()
    wait_visible("#sce-device-editor")
    page.select_option("#sce-device-type", value="readout")
    page.fill("#sce-device-name", "Load")
    page.fill("#sce-device-status", "echo 38")
    page.wait_for_timeout(200)
    link = page.locator("#sce-device-editor a:has-text('Format reference')")
    check("a readout's dialog shows a Format input", page.locator("#sce-device-format").count() == 1)
    check("the Format link opens the Python docs in a new tab with a noopener rel",
          link.count() == 1 and link.get_attribute("href") == "https://docs.python.org/3/library/string.html#formatspec"
          and link.get_attribute("target") == "_blank" and "noopener" in (link.get_attribute("rel") or ""),
          "href=%r" % link.get_attribute("href"))
    page.fill("#sce-device-format", "{value:.1f}%")
    modal_done("#sce-device-editor")
    body = save_settings() or {}
    load = next((d for d in ((body.get("plugins") or {}).get("systemcommandeditor") or {}).get("devices") or []
                 if d.get("name") == "Load"), None)
    check("saving the readout stores format on that device",
          load is not None and load.get("format") == "{value:.1f}%", json.dumps(load))
    open_settings()
    # show() returns a jQuery Deferred, a thenable that settles only when the dialog closes, so return nothing
    page.evaluate("(d) => { ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor')).deviceEditor.show(d); }",
                  load or {})
    wait_visible("#sce-device-editor")
    check("reopening the readout shows its saved format",
          page.input_value("#sce-device-format") == "{value:.1f}%", "value=%r" % page.input_value("#sce-device-format"))
    page.locator("#sce-device-editor .modal-footer .btn:has-text('Cancel')").click()
    wait_hidden("#sce-device-editor")

    page.get_by_role("button", name="Add control").click()
    wait_visible("#sce-device-editor")
    check("a switch's dialog shows no Format input (default type)", page.locator("#sce-device-format").count() == 0)
    page.locator("#sce-device-editor .modal-footer .btn:has-text('Cancel')").click()
    wait_hidden("#sce-device-editor")
    open_settings()


def show_editor(device):
    # show() returns a jQuery Deferred that settles only when the dialog closes, so return nothing
    page.evaluate("(d) => { ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor')).deviceEditor.show(d); }",
                  device)
    wait_visible("#sce-device-editor")


def cancel_editor():
    page.locator("#sce-device-editor .modal-footer .btn:has-text('Cancel')").click()
    wait_hidden("#sce-device-editor")


def values_checks():
    """A printer values control's Format: its names are listed, a click inserts one at the caret, the preview shows
    the Format now in the box (also when reopened unchanged, and not after a late answer), and a refused Format says
    so. The placeholder names only what the control accepts. Another readout keeps its plain Format."""
    open_settings()
    job = {"id": "job", "type": "readout", "name": "Job", "read": {"printer": "values"}, "format": "{progress:.0f}%"}
    show_editor(job)
    page.wait_for_timeout(500)
    rows = page.locator("#sce-device-editor .sce-value-row")
    preview = page.locator("#sce-device-editor .sce-format-preview")
    check("a printer values control lists its names under the Format box",
          rows.count() == len(VALUE_ROWS) and bool(values_calls), "rows=%d calls=%d" % (rows.count(), len(values_calls)))
    check("a name row shows the name in braces and its reading now",
          "{progress}" in rows.nth(1).inner_text() and "41.2" in rows.nth(1).inner_text(), rows.nth(1).inner_text())
    help_text = page.locator("#sce-device-format").evaluate("e => e.parentElement.querySelector('.help-block').innerText")
    check("the Format help of a values control names a format the control accepts",
          "{progress:.0f}" in help_text and "{value" not in help_text, help_text)
    head = page.locator("#sce-device-editor .sce-values-head").inner_text()
    check("the name list is headed by what a click does and what the second column is",
          "CLICK A NAME TO ADD IT" in head.upper() and "READS NOW" in head.upper(), head)
    check("the preview is labelled and the label is not part of the preview text",
          page.locator("#sce-device-editor .sce-format-shows-label").inner_text().upper() == "SHOWS AS")
    order = page.evaluate("""() => {
        const top = (q) => document.querySelector('#sce-device-editor ' + q).getBoundingClientRect().top;
        return [top('#sce-device-format'), top('.sce-format-shows'), top('.sce-values'), top('.sce-values ~ .help-block')];
    }""")
    check("the Format block reads box, shows as, names, then the help", order == sorted(order), json.dumps(order))
    # the readings refresh while the editor stays open, in the same rows
    page.evaluate("() => { window._sceRow = document.querySelectorAll('#sce-device-editor .sce-value-row')[1]; }")
    calls, kept = len(values_calls), VALUE_ROWS[1]["now"]
    VALUE_ROWS[1]["now"] = "57.123456"
    page.wait_for_timeout(3600)
    same = page.evaluate("() => window._sceRow === document.querySelectorAll('#sce-device-editor .sce-value-row')[1]")
    check("an open editor reads the values again, cuts a long number, and keeps the same row",
          len(values_calls) > calls and "57.12" in rows.nth(1).inner_text()
          and "57.123" not in rows.nth(1).inner_text() and same,
          "calls=%d row=%r same=%s" % (len(values_calls) - calls, rows.nth(1).inner_text(), same))
    VALUE_ROWS[1]["now"] = kept
    page.wait_for_timeout(3200)
    check("the Format placeholder of a values control names only a name it accepts",
          page.get_attribute("#sce-device-format", "placeholder") == "e.g. {progress:.0f}%",
          "placeholder=%r" % page.get_attribute("#sce-device-format", "placeholder"))
    check("the preview shows the Format's text", preview.inner_text() == "41%", "preview=%r" % preview.inner_text())
    layout = page.evaluate("""() => {
        const dialog = document.querySelector('#sce-device-editor');
        const shown = dialog.querySelector('.sce-format-preview');
        const list = dialog.querySelector('.sce-values');
        const box = dialog.getBoundingClientRect();
        return {before: !!(shown.compareDocumentPosition(list) & Node.DOCUMENT_POSITION_FOLLOWING),
                top: Math.round(box.top), bottom: Math.round(box.bottom), height: window.innerHeight};
    }""")
    check("the preview sits above the name list, so it stays in view while the list scrolls", layout["before"],
          json.dumps(layout))
    check("the control editor stays inside the window after its names arrive",
          layout["top"] >= 0 and layout["bottom"] <= layout["height"], json.dumps(layout))

    cancel_editor()
    show_editor(job)
    page.wait_for_timeout(500)
    check("reopening the same control with its Format unchanged shows the preview again",
          page.locator("#sce-device-editor .sce-format-preview").inner_text() == "41%",
          "preview=%r" % page.locator("#sce-device-editor .sce-format-preview").inner_text())

    # the held answer is for {temp_bed:.0f}; the box then takes the Format the preview shows, and the late answer is dropped
    page.fill("#sce-device-format", "{temp_bed:.0f}")
    page.wait_for_timeout(400)
    page.fill("#sce-device-format", "{progress:.0f}%")
    page.wait_for_timeout(500)
    for held_route, answer in held_previews:
        held_route.fulfill(status=200, content_type="application/json", body=answer)
    page.wait_for_timeout(400)
    check("a late preview answer does not overwrite the answer for the Format now in the box",
          preview.inner_text() == "41%", "preview=%r" % preview.inner_text())

    # a held answer for the control closed, released while another values control is open, must not show on it
    before = len(held_previews)
    page.fill("#sce-device-format", "{temp_bed:.0f}")
    page.wait_for_timeout(400)
    cancel_editor()
    show_editor({"id": "other", "type": "readout", "name": "Other", "read": {"printer": "values"},
                 "format": "{progress:.0f}%"})
    page.wait_for_timeout(500)
    check("another values control's preview shows while the earlier control's answer is held",
          preview.inner_text() == "41%", "preview=%r" % preview.inner_text())
    for held_route, answer in held_previews[before:]:
        held_route.fulfill(status=200, content_type="application/json", body=answer)
    page.wait_for_timeout(400)
    check("releasing the earlier control's held answer leaves the newer control's preview standing",
          preview.inner_text() == "41%", "preview=%r" % preview.inner_text())

    page.evaluate("() => { const box = document.getElementById('sce-device-format'); box.focus(); box.setSelectionRange(14, 14); }")
    rows.nth(0).click()
    page.wait_for_timeout(100)
    check("a click inserts the name at the caret, not at the end of the Format",
          page.input_value("#sce-device-format") == "{progress:.0f}{state}%", "value=%r" % page.input_value("#sce-device-format"))
    check("the Format box keeps the focus after a name is inserted",
          page.evaluate("document.activeElement && document.activeElement.id") == "sce-device-format")

    page.fill("#sce-device-format", "{state:.0f}")
    page.wait_for_timeout(500)
    check("a refused Format says Cannot use with the field as written",
          preview.inner_text() == "Cannot use {state:.0f}" and page.locator(
              "#sce-device-editor .sce-format-preview.sce-format-error").count() == 1, "preview=%r" % preview.inner_text())
    cancel_editor()

    show_editor({"id": "load", "type": "readout", "name": "Load", "status": "echo 38", "format": "{value:.1f}"})
    page.wait_for_timeout(400)
    check("another readout shows no name list and no preview",
          page.locator("#sce-device-editor .sce-value-row").count() == 0
          and page.locator("#sce-device-editor .sce-format-preview").count() == 0)
    check("another readout's placeholder still names {value}",
          page.get_attribute("#sce-device-format", "placeholder") == "e.g. {value:.1f}%",
          "placeholder=%r" % page.get_attribute("#sce-device-format", "placeholder"))
    cancel_editor()
    values_more_checks()
    open_settings()


def values_more_checks():
    """The values editor's reads and timer (an open read, a text row, a refresh that renames and re-answers, the close,
    a control that is not printer values, a Duplicate), the Shows as word and block, and its layout. Each fixture this
    changes is restored in the finally."""
    saved_rows = copy.deepcopy(VALUE_ROWS)
    saved_answers = copy.deepcopy(PREVIEW_ANSWERS)
    job = {"id": "job", "type": "readout", "name": "Job", "read": {"printer": "values"}, "format": "{progress:.0f}%"}
    load = {"id": "load", "type": "readout", "name": "Load", "status": "echo 38", "format": "{value:.1f}"}
    try:
        # the reading is cut to two decimals when the editor opens, not only on a refresh
        VALUE_ROWS[1]["now"] = "57.123456"
        show_editor(job)
        page.wait_for_timeout(500)
        rows = page.locator("#sce-device-editor .sce-value-row")
        check("an editor that opens on printer values cuts a long number at once",
              "57.12" in rows.nth(1).inner_text() and "57.123" not in rows.nth(1).inner_text(), rows.nth(1).inner_text())
        cancel_editor()
        VALUE_ROWS[1]["now"] = saved_rows[1]["now"]

        # only a number reading is cut: a text row that looks like a long number shows as it is
        VALUE_ROWS[0]["now"] = "1.23456"
        show_editor(job)
        page.wait_for_timeout(500)
        check("a text reading that looks like a long number shows as it is",
              "1.23456" in rows.nth(0).inner_text(), rows.nth(0).inner_text())
        cancel_editor()
        VALUE_ROWS[0]["now"] = saved_rows[0]["now"]

        # a changed name, with the count of names unchanged, shows at the next refresh; the same refresh redraws the
        # preview, and only the timer reaches it here, since the Format is not edited
        show_editor(job)
        page.wait_for_timeout(500)
        VALUE_ROWS[0]["name"] = "stage"
        PREVIEW_ANSWERS["{progress:.0f}%"] = {"text": "42%", "error": None}
        page.wait_for_timeout(3500)
        check("a changed name shows in its row at the next refresh, the count unchanged",
              rows.count() == len(VALUE_ROWS) and "{stage}" in rows.nth(0).inner_text()
              and "{state}" not in rows.nth(0).inner_text(), rows.nth(0).inner_text())
        check("the refresh also redraws the preview: a changed answer shows with the Format unchanged",
              page.locator("#sce-device-editor .sce-format-preview").inner_text() == "42%",
              "preview=%r" % page.locator("#sce-device-editor .sce-format-preview").inner_text())
        cancel_editor()
        VALUE_ROWS[0]["name"] = saved_rows[0]["name"]
        PREVIEW_ANSWERS["{progress:.0f}%"] = saved_answers["{progress:.0f}%"]

        # after the editor closes no values call is made. onHidden stops the timer and the timer stops itself when the
        # dialog is hidden: the two hold this together, so the check goes red only when both are cut
        show_editor(job)
        page.wait_for_timeout(300)
        cancel_editor()
        seen = len(values_calls)
        page.wait_for_timeout(3800)
        check("after the editor closes, no further values call is made", len(values_calls) == seen,
              "calls after close=%d" % (len(values_calls) - seen))

        # an open editor on a control that is not printer values makes no values call and no preview call on the timer
        show_editor(load)
        vseen, pseen = len(values_calls), len(preview_calls)
        page.wait_for_timeout(3200)
        check("an open editor on a control that is not printer values makes no values or preview call",
              len(values_calls) == vseen and len(preview_calls) == pseen,
              "values=%d preview=%d" % (len(values_calls) - vseen, len(preview_calls) - pseen))
        # typing in such a control's Format starts the 300 ms preview wait, which must send nothing for it
        pseen = len(preview_calls)
        page.fill("#sce-device-format", "{value:.2f}")
        page.wait_for_timeout(700)
        check("typing in the Format of a control that is not printer values sends no preview call",
              len(preview_calls) == pseen, "preview=%d" % (len(preview_calls) - pseen))
        cancel_editor()

        # Duplicate hides this editor and opens the copy: the copy's editor makes one values call per refresh. The
        # stop in onHidden and the stop at the head of startValues hold this together: an editor opened again inside
        # one refresh would keep the old timer, so the check goes red only when both are cut
        show_editor(job)
        page.wait_for_timeout(300)
        page.locator("#sce-device-editor .modal-footer .btn:has-text('Duplicate')").click()
        wait_hidden("#sce-device-editor")
        page.evaluate("""() => {
            const owner = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
            const devices = owner.devices();
            owner.deviceEditor.show(devices[devices.length - 1]);
        }""")
        wait_visible("#sce-device-editor")
        page.wait_for_timeout(300)
        before = len(values_calls)
        page.wait_for_timeout(3300)
        ticks = len(values_calls) - before
        check("a duplicated values control's editor makes one values call per refresh", ticks == 1,
              "values calls in one refresh window=%d" % ticks)
        cancel_editor()

        # the word nothing shows while the open's preview has not answered yet: the server always answers a usable
        # Format with text (an empty box previews as {state}), so the wait is the one time the preview is empty. The
        # open's preview is held here and released after the check; the answer's text then hides the word
        before_held = len(held_previews)
        show_editor({"id": "held", "type": "readout", "name": "Held", "read": {"printer": "values"},
                     "format": "{temp_bed:.0f}"})
        page.wait_for_timeout(500)
        empty = page.locator("#sce-device-editor .sce-format-empty")
        word = page.evaluate("""() => { const e = document.querySelector('#sce-device-editor .sce-format-empty');
            return e && e.offsetParent !== null ? e.textContent.trim() : null; }""")
        check("the Shows as block says nothing while its preview has not answered",
              len(held_previews) > before_held and word is not None and word.lower() == "nothing", repr(word))
        for held_route, answer in held_previews[before_held:]:
            held_route.fulfill(status=200, content_type="application/json", body=answer)
        page.wait_for_timeout(400)
        check("a preview with text hides the word nothing",
              not empty.is_visible() and page.locator("#sce-device-editor .sce-format-preview").inner_text() == "HELD")
        cancel_editor()
        show_editor(job)
        page.wait_for_timeout(300)

        # a refused Format marks the whole Shows as block; a usable one leaves it unmarked
        block = "#sce-device-editor .sce-format-shows"
        page.fill("#sce-device-format", "{state:.0f}")
        page.wait_for_timeout(500)
        check("a refused Format marks the whole Shows as block", page.locator(block + ".sce-format-error").count() == 1)
        page.fill("#sce-device-format", "{progress:.0f}%")
        page.wait_for_timeout(500)
        check("a usable Format leaves the Shows as block unmarked", page.locator(block + ".sce-format-error").count() == 0)
        cancel_editor()

        # layout, read from the page: twelve names, the first with a long reading
        VALUE_ROWS[:] = [{"name": "n%d" % i, "kind": "text", "now": "%d" % i, "insert": "{n%d}" % i} for i in range(12)]
        VALUE_ROWS[0]["now"] = "a long reading that would wrap in a narrow row " * 2
        show_editor(job)
        page.wait_for_timeout(500)
        geo = page.evaluate("""() => {
            const d = document.querySelector('#sce-device-editor');
            const rows = d.querySelector('.sce-values-rows');
            const head = d.querySelector('.sce-values-head');
            const headBefore = Math.round(head.getBoundingClientRect().top);
            rows.scrollTop = 60;
            return {height: Math.round(rows.getBoundingClientRect().height),
                    overflow: getComputedStyle(rows).overflowY,
                    scrollable: rows.scrollHeight > rows.clientHeight, scrolled: rows.scrollTop,
                    headBefore: headBefore, headAfter: Math.round(head.getBoundingClientRect().top)};
        }""")
        check("the names scroll in a bounded list under a heading that stays put",
              geo["height"] <= 160 and geo["overflow"] in ("auto", "scroll") and geo["scrollable"]
              and geo["scrolled"] > 0 and geo["headBefore"] == geo["headAfter"], json.dumps(geo))
        line = page.evaluate("""() => {
            const d = document.querySelector('#sce-device-editor');
            const label = d.querySelector('.sce-format-shows-label').getBoundingClientRect();
            const text = d.querySelector('.sce-format-preview');
            const t = text.getBoundingClientRect();
            const range = document.createRange();
            range.selectNodeContents(text);
            const lines = new Set(Array.from(range.getClientRects()).map((r) => Math.round(r.top))).size;
            return {sameRow: label.top < t.bottom && t.top < label.bottom, lines: lines, text: text.innerText};
        }""")
        check("the Shows as label and its text sit on one line",
              line["sameRow"] and line["lines"] == 1 and line["text"] == "41%", json.dumps(line))
        page.fill("#sce-device-format", "{state:.0f}")
        page.wait_for_timeout(500)
        color = page.evaluate("() => getComputedStyle(document.querySelector('#sce-device-editor .sce-format-preview')).color")
        check("a refused Format's text is red", color == "rgb(200, 0, 0)", "color=%s" % color)
        edge = page.evaluate(
            "() => getComputedStyle(document.querySelector('#sce-device-editor .sce-format-shows')).borderLeftColor")
        check("a refused Format's Shows as block has a red edge", edge == "rgb(200, 0, 0)", "edge=%s" % edge)
        one = page.evaluate("""() => {
            const row = document.querySelector('#sce-device-editor .sce-value-row');
            const now = row.querySelector('.sce-value-now');
            const range = document.createRange();
            range.selectNodeContents(now);
            const lines = new Set(Array.from(range.getClientRects()).map((r) => Math.round(r.top))).size;
            return {lines: lines, inRow: now.getBoundingClientRect().right <= row.getBoundingClientRect().right + 1};
        }""")
        check("a long reading stays on one line in its row", one["lines"] == 1 and one["inRow"], json.dumps(one))
        cancel_editor()
    finally:
        VALUE_ROWS[:] = saved_rows
        PREVIEW_ANSWERS.clear()
        PREVIEW_ANSWERS.update(saved_answers)
        if visible("#sce-device-editor"):
            cancel_editor()


def source_options():
    return page.evaluate("() => Array.from(document.querySelectorAll('#sce-device-source option')).map(o => o.textContent.trim())")


def source_pick():
    return page.eval_on_selector("#sce-device-source", "e => e.value")


def new_control(name, kind, source=None):
    """Opens Add control, names it, sets its Type and, when given, its Source; the editor stays open."""
    page.get_by_role("button", name="Add control").click()
    wait_visible("#sce-device-editor")
    page.fill("#sce-device-name", name)
    page.select_option("#sce-device-type", kind)
    page.wait_for_timeout(300)
    if source is not None:
        page.select_option("#sce-device-source", source)
        page.wait_for_timeout(200)


def saved_device(body, name):
    plugin = ((body or {}).get("plugins") or {}).get("systemcommandeditor") or {}
    return next((d for d in plugin.get("devices") or [] if d.get("name") == name), None)


def source_checks():
    """The Source pick of a control: what it lists per type and offers, the read each pick saves, the live tick, the
    JSON field, Printer values with its {state} default, and a type change that takes a values pick back to status."""
    open_settings()
    OFFERS["mqtt"] = True
    new_control("Source probe", "switch")
    page.wait_for_timeout(400)
    switch_opts = source_options()
    check("a new switch lists Shell status command and MQTT topic, not Printer values",
          switch_opts == ["Shell status command", "MQTT topic"], json.dumps(switch_opts))
    page.select_option("#sce-device-type", "readout")
    page.wait_for_timeout(300)
    readout_opts = source_options()
    check("a new readout lists Shell status command, MQTT topic and Printer values",
          readout_opts == ["Shell status command", "MQTT topic", "Printer values"], json.dumps(readout_opts))
    check("a new control opens on Shell status command, with the live tick on the status box, not shown",
          source_pick() == "status" and not page.is_visible("#sce-device-live")
          and page.is_visible("#sce-device-status"), source_pick())
    cancel_editor()

    OFFERS["mqtt"] = False
    new_control("Source probe", "readout")
    page.wait_for_timeout(400)
    check("with MQTT not offered, a new readout does not list MQTT topic",
          source_options() == ["Shell status command", "Printer values"], json.dumps(source_options()))
    cancel_editor()

    show_editor({"id": "source_saved", "type": "switch", "name": "Source saved", "read": {"mqtt": "home/saved/state"}})
    page.wait_for_timeout(400)
    check("with MQTT not offered, a saved MQTT control still lists MQTT topic, selected",
          "MQTT topic" in source_options() and source_pick() == "mqtt", json.dumps(source_options()))
    check("an MQTT pick hides the status box and shows the State topic and JSON field",
          not page.is_visible("#sce-device-status") and page.is_visible("#sce-device-mqtt-state")
          and page.is_visible("#sce-device-mqtt-field"))
    cancel_editor()

    OFFERS["mqtt"] = True
    show_editor({"id": "source_plugin", "type": "readout", "name": "Source plugin",
                 "read": {"plugin": "probe", "helper": "probe_read"}, "format": "{value}"})
    page.wait_for_timeout(400)
    plugin_opts = source_options()
    check("a readout on a plugin read lists it as a fourth, selected pick",
          len(plugin_opts) == 4 and source_pick() == "other", json.dumps(plugin_opts) + " " + source_pick())
    cancel_editor()

    OFFERS["mqtt"] = True
    new_control("Source mqtt", "readout", "mqtt")
    check("picking MQTT topic on a new readout shows the State topic and JSON field and hides the status box",
          page.is_visible("#sce-device-mqtt-state") and page.is_visible("#sce-device-mqtt-field")
          and not page.is_visible("#sce-device-status"))
    page.fill("#sce-device-mqtt-state", "home/probe/state")
    page.fill("#sce-device-mqtt-field", "temp")
    check("a readout on MQTT topic with a topic and no status command can be saved",
          page.is_enabled("#sce-device-editor .modal-footer .btn-primary"))
    modal_done("#sce-device-editor")

    new_control("Source cleared", "readout", "mqtt")
    page.fill("#sce-device-mqtt-state", "home/probe/cleared")
    page.fill("#sce-device-mqtt-field", "temp")
    page.fill("#sce-device-mqtt-field", "")
    modal_done("#sce-device-editor")

    new_control("Source unticked", "readout", "mqtt")
    page.fill("#sce-device-mqtt-state", "home/probe/live")
    page.uncheck("#sce-device-live")
    modal_done("#sce-device-editor")

    new_control("Source ticked", "readout", "mqtt")
    page.fill("#sce-device-mqtt-state", "home/probe/ticked")
    page.uncheck("#sce-device-live")
    page.check("#sce-device-live")
    modal_done("#sce-device-editor")

    new_control("Source values", "readout", "values")
    page.wait_for_timeout(1500)
    check("picking Printer values on a new readout lists its names",
          page.locator("#sce-device-editor .sce-value-row").count() == len(VALUE_ROWS),
          "rows=%d" % page.locator("#sce-device-editor .sce-value-row").count())
    modal_done("#sce-device-editor")

    new_control("Source type", "readout", "values")
    page.select_option("#sce-device-type", "switch")
    page.wait_for_timeout(300)
    check("changing a values control's Type to Switch sets Source back to Shell status command",
          source_pick() == "status" and page.is_visible("#sce-device-status"), source_pick())
    cancel_editor()

    body = save_settings() or {}
    mqtt_device = saved_device(body, "Source mqtt") or {}
    check("picking MQTT topic, a topic and a field saves read mqtt and field, and no status",
          mqtt_device.get("read") == {"mqtt": "home/probe/state", "field": "temp"} and "status" not in mqtt_device,
          json.dumps(mqtt_device))
    check("clearing the JSON field saves no field",
          (saved_device(body, "Source cleared") or {}).get("read") == {"mqtt": "home/probe/cleared"},
          json.dumps(saved_device(body, "Source cleared")))
    check("unticking live saves live false in the read",
          (saved_device(body, "Source unticked") or {}).get("read") == {"mqtt": "home/probe/live", "live": False},
          json.dumps(saved_device(body, "Source unticked")))
    check("ticking live again removes live from the read",
          (saved_device(body, "Source ticked") or {}).get("read") == {"mqtt": "home/probe/ticked"},
          json.dumps(saved_device(body, "Source ticked")))
    values_device = saved_device(body, "Source values") or {}
    check("Printer values on a readout with an empty Format saves format {state}",
          values_device.get("read") == {"printer": "values"} and values_device.get("format") == "{state}",
          json.dumps(values_device))
    OFFERS["mqtt"] = False


def open_saved(device):
    """Opens the editor on a saved control and keeps the Deferred's answer in window._sceSaved for Done."""
    page.evaluate("""(d) => { window._sceSaved = undefined;
        ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor')).deviceEditor.show(d)
            .then((r) => { window._sceSaved = r; }); }""", device)
    wait_visible("#sce-device-editor")
    page.wait_for_timeout(400)


def done_saved():
    # the editor's promise answers through jQuery's Deferred, whose then runs a tick after Done: wait for it
    modal_done("#sce-device-editor")
    page.wait_for_function("() => window._sceSaved !== undefined", timeout=3000)
    return page.evaluate("() => window._sceSaved")


def open_counts(device):
    """Opens the editor on a control and returns the values calls it made and the Formats of its preview calls."""
    values_before, previews_before = len(values_calls), len(preview_calls)
    show_editor(device)
    page.wait_for_timeout(1200)
    return len(values_calls) - values_before, [c.get("format") for c in preview_calls[previews_before:]]


def open_checks():
    """Opening a control loads the whole control once: one values and one preview call for a printer values control,
    the preview carrying that control's own Format; none for another control. A change made afterwards still loads at
    once. Saved reads survive Done, the fourth pick's label is its read's text, and the status and read are not both
    saved."""
    open_settings()
    OFFERS["mqtt"] = False
    values_n, formats = open_counts({"id": "fmt_a", "type": "readout", "name": "Fmt A",
                                     "read": {"printer": "values"}, "format": "{progress:.0f}%"})
    check("opening a printer values control makes one values call and one preview call with its own Format",
          values_n == 1 and formats == ["{progress:.0f}%"], "values=%d previews=%s" % (values_n, formats))
    cancel_editor()
    values_n, formats = open_counts({"id": "fmt_b", "type": "readout", "name": "Fmt B",
                                     "read": {"printer": "values"}, "format": "{state}"})
    check("opening a second values control sends no preview with the first control's Format",
          values_n == 1 and formats == ["{state}"], "values=%d previews=%s" % (values_n, formats))
    cancel_editor()
    values_n, formats = open_counts({"id": "plain_status", "type": "readout", "name": "Plain status",
                                     "status": "echo ok"})
    check("opening a control that is not printer values makes no values and no preview call",
          values_n == 0 and formats == [], "values=%d previews=%s" % (values_n, formats))
    before = len(values_calls)
    page.select_option("#sce-device-source", "values")
    page.wait_for_timeout(400)
    check("picking Printer values on an open control sends its values call at once and lists its names",
          len(values_calls) - before == 1 and page.locator("#sce-device-editor .sce-value-row").count() == len(VALUE_ROWS),
          "values=%d rows=%d" % (len(values_calls) - before, page.locator("#sce-device-editor .sce-value-row").count()))
    cancel_editor()

    values_before, previews_before = len(values_calls), len(preview_calls)
    show_editor({"id": "sw_vals", "type": "switch", "name": "Switch values", "read": {"printer": "values"}})
    page.wait_for_timeout(400)
    check("opening a saved switch on a printer values read makes no values and no preview call: a switch has no Format",
          len(values_calls) == values_before and len(preview_calls) == previews_before,
          "values=%d previews=%d" % (len(values_calls) - values_before, len(preview_calls) - previews_before))
    check("a saved switch on a printer values read opens with Printer values listed and selected",
          source_pick() == "values" and "Printer values" in source_options(), json.dumps(source_options()))
    values_before, previews_before = len(values_calls), len(preview_calls)
    page.select_option("#sce-device-type", "readout")
    page.wait_for_timeout(400)
    check("changing that control's Type to Readout lists its names at once, with one values call",
          page.locator("#sce-device-editor .sce-value-row").count() == len(VALUE_ROWS)
          and len(values_calls) - values_before == 1, "values=%d" % (len(values_calls) - values_before))
    cancel_editor()
    show_editor({"id": "type_status", "type": "readout", "name": "Type status", "status": "echo ok"})
    page.wait_for_timeout(400)
    values_before, previews_before = len(values_calls), len(preview_calls)
    page.select_option("#sce-device-type", "switch")
    page.wait_for_timeout(1200)
    check("a Type change on a Shell status control makes no values and no preview call",
          len(values_calls) == values_before and len(preview_calls) == previews_before,
          "values=%d previews=%d" % (len(values_calls) - values_before, len(preview_calls) - previews_before))
    cancel_editor()

    # the control open before carries its state into the next show(): each order below must still load the new one once
    show_editor({"id": "before_status", "type": "readout", "name": "Before status", "status": "echo ok"})
    cancel_editor()
    values_n, formats = open_counts({"id": "after_status", "type": "readout", "name": "After status",
                                     "read": {"printer": "values"}, "format": "{progress:.0f}%"})
    check("a values readout opened right after a Shell status readout makes one values call and one preview with its own Format",
          values_n == 1 and formats == ["{progress:.0f}%"], "values=%d previews=%s" % (values_n, formats))
    cancel_editor()

    show_editor({"id": "before_mqtt", "type": "readout", "name": "Before MQTT", "read": {"mqtt": "home/b/state"}})
    cancel_editor()
    values_n, formats = open_counts({"id": "after_mqtt", "type": "readout", "name": "After MQTT",
                                     "read": {"printer": "values"}, "format": "{state}"})
    check("a values readout opened right after an MQTT control makes one values call and one preview with its own Format",
          values_n == 1 and formats == ["{state}"], "values=%d previews=%s" % (values_n, formats))
    cancel_editor()

    show_editor({"id": "before_switch", "type": "switch", "name": "Before switch", "read": {"printer": "values"}})
    cancel_editor()
    values_n, formats = open_counts({"id": "after_switch", "type": "readout", "name": "After switch",
                                     "read": {"printer": "values"}, "format": "{progress:.0f}%"})
    check("a values readout opened right after a values switch makes one values call and one preview with its own Format",
          values_n == 1 and formats == ["{progress:.0f}%"], "values=%d previews=%s" % (values_n, formats))
    cancel_editor()

    # finding 2: a Format typed and closed inside the 300 ms preview wait must not send a preview after the next open
    show_editor({"id": "timer_a", "type": "readout", "name": "Timer A", "read": {"printer": "values"}, "format": "{progress:.0f}%"})
    page.wait_for_timeout(400)
    before = len(preview_calls)
    page.fill("#sce-device-format", "{state}")
    page.evaluate("""(d) => { const e = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor')).deviceEditor;
        e.cancel(); e.show(d); }""", {"id": "timer_c", "type": "readout", "name": "Timer C",
                                      "read": {"printer": "values"}, "format": "{progress:.0f}%"})
    wait_visible("#sce-device-editor")
    page.wait_for_timeout(1000)
    formats = [c.get("format") for c in preview_calls[before:]]
    check("a Format typed and closed at once does not send a second preview after another values control opens",
          formats == ["{progress:.0f}%"], "previews=%s" % formats)
    cancel_editor()

    # finding 3: a late answer for a closed control lands while a Shell status control is open; a values pick on that
    # control must not show it. Without the open's sequence step the late answer is kept and shows.
    a0 = len(held_previews)
    show_editor({"id": "late_a", "type": "readout", "name": "Late A", "read": {"printer": "values"}, "format": "{temp_bed:.0f}"})
    page.wait_for_timeout(300)
    cancel_editor()
    show_editor({"id": "late_status", "type": "readout", "name": "Late status", "status": "echo ok"})
    page.wait_for_timeout(300)
    page.fill("#sce-device-format", "{temp_bed:.0f}")
    page.wait_for_timeout(300)
    for held_route, answer in held_previews[a0:]:
        held_route.fulfill(status=200, content_type="application/json", body=answer)
    del held_previews[a0:]
    page.wait_for_timeout(300)
    page.select_option("#sce-device-source", "values")
    page.wait_for_timeout(400)
    shown = page.locator("#sce-device-editor .sce-format-preview").inner_text()
    check("a late answer for a closed control does not show on a values pick made on a control opened after it",
          shown == "", "shown=%r" % shown)
    for held_route, answer in held_previews[a0:]:
        held_route.fulfill(status=200, content_type="application/json", body=answer)
    del held_previews[a0:]
    page.wait_for_timeout(300)
    cancel_editor()

    OFFERS["mqtt"] = True
    open_saved({"id": "field_saved", "type": "switch", "name": "Field saved",
                "read": {"mqtt": "home/f/state", "field": "temp"}})
    check("a saved MQTT control shows its field in the JSON field box",
          page.input_value("#sce-device-mqtt-field") == "temp", page.input_value("#sce-device-mqtt-field"))
    check("Done with nothing changed saves the same MQTT read",
          (done_saved() or {}).get("read") == {"mqtt": "home/f/state", "field": "temp"})

    open_saved({"id": "live_off", "type": "readout", "name": "Live off",
                "read": {"mqtt": "home/l/state", "live": False}})
    check("a control whose read has live false opens with the tick off", not page.is_checked("#sce-device-live"))
    check("Done with nothing changed keeps live false in the read",
          (done_saved() or {}).get("read") == {"mqtt": "home/l/state", "live": False})

    open_saved({"id": "mq_extra", "type": "switch", "name": "Extra key", "read": {"mqtt": "home/e/state", "qos": 1}})
    page.fill("#sce-device-mqtt-state", "home/e/new")
    check("an MQTT read's unknown key survives an edit of its topic",
          (done_saved() or {}).get("read") == {"mqtt": "home/e/new", "qos": 1})

    open_saved({"id": "plug_whole", "type": "readout", "name": "Plugin whole",
                "read": {"plugin": "probe", "helper": "probe_read", "n": 2}, "format": "{value}"})
    page.uncheck("#sce-device-live")
    check("a plugin read saved whole, with unticking live adding only live false",
          (done_saved() or {}).get("read") == {"plugin": "probe", "helper": "probe_read", "n": 2, "live": False})

    open_saved({"id": "plug_label", "type": "readout", "name": "Plugin label",
                "read": {"plugin": "probe", "helper": "probe_read"}})
    labels = page.evaluate("""() => { const opts = document.querySelectorAll('#sce-device-source option');
        const line = document.querySelector('#sce-device-editor .sce-read-line');
        return {last: opts[opts.length - 1].textContent.trim(), line: line ? line.textContent.trim() : null,
                shown: !!line && line.offsetParent !== null}; }""")
    check("the fourth pick is labelled with the read's text, and the Reads line shows it",
          labels["last"] == labels["line"] and labels["shown"] and labels["last"] != "", json.dumps(labels))
    cancel_editor()
    open_saved({"id": "mq_nread", "type": "switch", "name": "MQTT no read line", "read": {"mqtt": "home/n/state"}})
    check("the Reads line is not shown for MQTT topic", not page.is_visible("#sce-device-editor .sce-read-line"))
    cancel_editor()
    open_saved({"id": "vals_nread", "type": "readout", "name": "Values no read line", "read": {"printer": "values"}})
    check("the Reads line is not shown for Printer values", not page.is_visible("#sce-device-editor .sce-read-line"))
    cancel_editor()

    OFFERS["mqtt"] = False
    open_saved({"id": "mq_kept", "type": "switch", "name": "MQTT kept", "read": {"mqtt": "home/k/state"}})
    page.select_option("#sce-device-source", "status")
    page.wait_for_timeout(300)
    listed = source_options()
    check("with MQTT not offered, picking Shell status command keeps MQTT topic in the list",
          "MQTT topic" in listed, json.dumps(listed))
    cancel_editor()

    OFFERS["mqtt"] = True
    new_control("Both", "readout")
    page.fill("#sce-device-status", "echo hi")
    page.select_option("#sce-device-source", "mqtt")
    page.fill("#sce-device-mqtt-state", "home/probe/both")
    modal_done("#sce-device-editor")
    both = saved_device(save_settings() or {}, "Both") or {}
    check("a control saves a read and no status when it is switched from a status command to MQTT topic",
          both.get("read") == {"mqtt": "home/probe/both"} and "status" not in both, json.dumps(both))
    OFFERS["mqtt"] = False


def empty_format_checks():
    """What "Shows as" shows is what the menu shows for the control as saved: a printer values control with an empty
    Format previews as {state}, a typed Format previews as typed, and clearing the box goes back to {state}."""
    open_settings()
    OFFERS["mqtt"] = False
    before = len(preview_calls)
    show_editor({"id": "empty_fmt", "type": "readout", "name": "Empty format", "read": {"printer": "values"}})
    page.wait_for_timeout(1200)
    formats = [c.get("format") for c in preview_calls[before:]]
    shown = page.locator("#sce-device-editor .sce-format-preview").inner_text()
    check("a printer values readout opened with no Format previews as {state}, and Shows as shows that answer",
          formats == ["{state}"] and shown == "Printing", "previews=%s shown=%r" % (formats, shown))

    before = len(preview_calls)
    page.fill("#sce-device-format", "{progress:.0f}%")
    page.wait_for_timeout(1000)
    formats = [c.get("format") for c in preview_calls[before:]]
    shown = page.locator("#sce-device-editor .sce-format-preview").inner_text()
    check("a typed Format is the one previewed, and Shows as shows its answer",
          formats == ["{progress:.0f}%"] and shown == "41%", "previews=%s shown=%r" % (formats, shown))

    before = len(preview_calls)
    page.fill("#sce-device-format", "")
    page.wait_for_timeout(1000)
    formats = [c.get("format") for c in preview_calls[before:]]
    shown = page.locator("#sce-device-editor .sce-format-preview").inner_text()
    # a refresh tick may fall in this window and send the same request again, so the calls are judged by content
    check("clearing the Format box previews as {state} again",
          formats != [] and set(formats) == {"{state}"} and shown == "Printing", "previews=%s shown=%r" % (formats, shown))
    cancel_editor()

    before = len(preview_calls)
    new_control("Picked empty", "readout", "values")
    page.wait_for_timeout(1000)
    formats = [c.get("format") for c in preview_calls[before:]]
    check("a Printer values control picked with an empty Format previews as {state}",
          formats == ["{state}"], "previews=%s" % formats)
    cancel_editor()


def kind_options():
    return page.evaluate("() => Array.from(document.querySelectorAll('#sce-editor-kind option'))"
                         ".map(o => [o.value, o.textContent.trim()])")


def offers_applied(opener):
    """Runs opener, which opens an editor, then waits for the offers answer that open asks for to reach the page.
    The offers observable holds a new object for each answer, so a new identity means the answer is applied. Returns
    False when no answer arrives: the check that reads the Kind list then fails on its own assertion."""
    page.evaluate("() => { window.__offersPrev = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'))"
                  ".offers(); }")
    opener()
    try:
        page.wait_for_function("() => ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'))"
                               ".offers() !== window.__offersPrev", timeout=8000)
        return True
    except Exception:
        return False


def add_command():
    offers_applied(lambda: page.get_by_role("button", name="Add command").click())
    wait_visible("#sce-editor")


def show_entry(entry):
    """Opens the command editor on an entry through show(), and keeps the entry Done resolves with in __kindDone."""
    offers_applied(lambda: page.evaluate("""(e) => { const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
        window.__kindDone = undefined; vm.editor.show(e).done((v) => { window.__kindDone = v; }); }""", entry))
    wait_visible("#sce-editor")


def entry_named(name):
    return page.evaluate("""(n) => { const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
        const e = vm.entries().find(x => x.name === n); return e ? ko.toJS(e) : null; }""", name)


def kind_preview():
    return page.locator("#sce-editor pre.sce-preview-command").inner_text().strip()


def cancel_editor_dialog():
    page.locator("#sce-editor .modal-footer .btn:has-text('Cancel')").click()
    wait_hidden("#sce-editor")


def wait_preview(part):
    """Waits up to 5 s for the confirmation preview to show part. Returns at once either way: the caller asserts it."""
    try:
        page.wait_for_function("(s) => (document.querySelector('#sce-editor pre.sce-preview-command') || "
                               "{textContent: ''}).textContent.includes(s)", arg=part, timeout=5000)
    except Exception:
        pass


def done_disabled_wait():
    """Waits up to 8 s for the editor's Done button to be disabled. Returns at once either way: the caller asserts it."""
    try:
        page.wait_for_function("() => document.querySelector('#sce-editor .modal-footer .btn-primary').disabled",
                               timeout=8000)
    except Exception:
        pass


def kind_checks():
    """The Kind pick of a custom command: what it lists, what each kind saves, the preview and the blank-box errors. A
    run another plugin owns is opened with show() and its save is read from the entry Done resolves with."""
    open_settings()
    results_before = len(results)

    def step(name, fn):
        try:
            fn()
        except Exception as err:
            # Playwright's call log is kept: it names the locator a timeout waited for
            detail = " ".join(line.strip() for line in str(err).splitlines() if line.strip())
            check(name, False, "threw: " + detail[:400])
            try:
                page.evaluate("() => { $('#sce-editor, #sce-device-editor').modal('hide'); }")
                page.wait_for_timeout(400)
            except Exception:
                pass

    def lists_new():
        OFFERS["mqtt"] = False
        add_command()
        without = kind_options()
        cancel_editor_dialog()
        OFFERS["mqtt"] = True
        add_command()
        with_mqtt = kind_options()
        cancel_editor_dialog()
        OFFERS["mqtt"] = False
        check("a new command lists Shell command, Link and G-code, and MQTT publish only when offers answers mqtt true",
              without == [["shell", "Shell command"], ["link", "Link"], ["gcode", "G-code"]] and
              with_mqtt == [["shell", "Shell command"], ["link", "Link"], ["gcode", "G-code"], ["mqtt", "MQTT publish"]],
              "without=%s with=%s" % (without, with_mqtt))

    def saved_mqtt_offers_off():
        OFFERS["mqtt"] = False
        show_entry({"action": "kind_saved_mqtt", "name": "Kind saved MQTT",
                    "run": {"plugin": "mqtt", "helper": "mqtt_publish", "args": {"topic": "home/s/set", "payload": "ON"}}})
        kind = page.locator("#sce-editor-kind").input_value()
        options = [value for value, _label in kind_options()]
        cancel_editor_dialog()
        check("a saved MQTT publish command opened with offers mqtt false still lists and selects MQTT publish",
              kind == "mqtt" and "mqtt" in options, "kind=%r options=%s" % (kind, options))

    def plugin_run_no_pick():
        OFFERS["mqtt"] = True
        show_entry({"action": "kind_plugin", "name": "Kind plugin",
                    "run": {"plugin": "psucontrol", "api": "turn_psu_on"}})
        no_pick = page.locator("#sce-editor-kind").count() == 0
        run_line = page.locator("#sce-editor .sce-run-line").inner_text().strip()
        no_error = "A command is required." not in page.locator("#sce-editor").inner_text()
        done_on = not page.locator("#sce-editor .modal-footer .btn-primary").is_disabled()
        if done_on:
            modal_done("#sce-editor")
        else:
            cancel_editor_dialog()
        saved = page.evaluate("() => window.__kindDone")
        check("a plugin helper run other than MQTT publish shows no Kind pick and saves its run unchanged",
              no_pick and run_line == "psucontrol: turn_psu_on" and no_error and done_on and saved is not None and
              saved.get("run") == {"plugin": "psucontrol", "api": "turn_psu_on"} and
              "command" not in saved and "url" not in saved,
              "no_pick=%s line=%r no_error=%s done_on=%s saved=%s" % (
                  no_pick, run_line, no_error, done_on, json.dumps(saved)))
        OFFERS["mqtt"] = False

    def gcode_new():
        OFFERS["mqtt"] = False
        add_command()
        page.fill("#sce-editor-name", "Kind gcode")
        page.select_option("#sce-editor-kind", value="gcode")
        page.fill("#sce-editor-gcode", "G28\n\n  M117 hi  \n")
        modal_done("#sce-editor")
        saved = entry_named("Kind gcode")
        check("picking G-code on a new command saves exactly run gcode with the non-blank lines, and no command or url",
              saved is not None and saved.get("run") == {"gcode": ["G28", "M117 hi"]} and
              "command" not in saved and "url" not in saved, json.dumps(saved))

    def mqtt_new():
        OFFERS["mqtt"] = True
        add_command()
        page.fill("#sce-editor-name", "Kind mqtt")
        page.select_option("#sce-editor-kind", value="mqtt")
        page.fill("#sce-editor-mqtt-topic", "  home/kind/set  ")
        page.fill("#sce-editor-mqtt-payload", "ON")
        modal_done("#sce-editor")
        saved = entry_named("Kind mqtt")
        expected = {"plugin": "mqtt", "helper": "mqtt_publish",
                    "args": {"topic": "home/kind/set", "payload": "ON", "retained": False}}
        check("picking MQTT publish saves the MQTT run with the topic trimmed, retained false, and no command or url",
              saved is not None and saved.get("run") == expected and "command" not in saved and "url" not in saved,
              json.dumps(saved))
        OFFERS["mqtt"] = False

    def shell_to_link_and_gcode_to_shell():
        OFFERS["mqtt"] = False
        add_command()
        page.fill("#sce-editor-name", "Kind shell")
        page.fill("#sce-editor-command", "echo one")
        modal_done("#sce-editor")
        edit_command("Kind shell")
        page.select_option("#sce-editor-kind", value="link")
        page.fill("#sce-editor-url", "http://printer.local/k")
        modal_done("#sce-editor")
        saved = entry_named("Kind shell")
        check("a saved shell command changed to Link saves url and no command",
              saved is not None and saved.get("url") == "http://printer.local/k" and
              "command" not in saved and "run" not in saved, json.dumps(saved))
        edit_command("Kind gcode")
        page.select_option("#sce-editor-kind", value="shell")
        page.fill("#sce-editor-command", "echo two")
        modal_done("#sce-editor")
        saved = entry_named("Kind gcode")
        check("a saved G-code command changed to Shell command saves command and no run",
              saved is not None and saved.get("command") == "echo two" and "run" not in saved and
              "url" not in saved, json.dumps(saved))

    def kept_run_key():
        OFFERS["mqtt"] = True
        show_entry({"action": "kind_keep", "name": "Kind keep", "run": {"gcode": ["G28"], "timeout": 5}})
        page.fill("#sce-editor-gcode", "G4 P2")
        modal_done("#sce-editor")
        gcode_saved = page.evaluate("() => window.__kindDone")
        show_entry({"action": "kind_keep", "name": "Kind keep", "run": {"gcode": ["G28"], "timeout": 5}})
        page.select_option("#sce-editor-kind", value="mqtt")
        page.fill("#sce-editor-mqtt-topic", "t/keep")
        page.fill("#sce-editor-mqtt-payload", "p")
        modal_done("#sce-editor")
        mqtt_saved = page.evaluate("() => window.__kindDone")
        OFFERS["mqtt"] = False
        check("a saved G-code run's other key survives a G-code save and is dropped by a change to MQTT publish",
              gcode_saved is not None and gcode_saved.get("run") == {"gcode": ["G4 P2"], "timeout": 5} and
              mqtt_saved is not None and mqtt_saved.get("run") == {
                  "plugin": "mqtt", "helper": "mqtt_publish", "args": {"topic": "t/keep", "payload": "p", "retained": False}},
              "gcode=%s mqtt=%s" % (json.dumps(gcode_saved), json.dumps(mqtt_saved)))

    def blank_blocked():
        OFFERS["mqtt"] = True
        add_command()
        page.fill("#sce-editor-name", "Kind blank")
        page.select_option("#sce-editor-kind", value="gcode")
        page.fill("#sce-editor-gcode", "  \n ")
        done_disabled_wait()
        gcode_error = "Enter at least one G-code line." in page.locator("#sce-editor").inner_text()
        gcode_disabled = page.locator("#sce-editor .modal-footer .btn-primary").is_disabled()
        page.select_option("#sce-editor-kind", value="mqtt")
        page.fill("#sce-editor-mqtt-topic", "   ")
        done_disabled_wait()
        topic_error = "Enter a topic." in page.locator("#sce-editor").inner_text()
        topic_disabled = page.locator("#sce-editor .modal-footer .btn-primary").is_disabled()
        cancel_editor_dialog()
        OFFERS["mqtt"] = False
        check("G-code with only blank lines, and MQTT publish with an empty topic, cannot be saved",
              gcode_error and gcode_disabled and topic_error and topic_disabled,
              "gcode=%s/%s topic=%s/%s" % (gcode_error, gcode_disabled, topic_error, topic_disabled))

    def preview_follows_kind():
        OFFERS["mqtt"] = True
        add_command()
        page.fill("#sce-editor-name", "Kind preview")
        page.check("#sce-editor label:has-text('Ask for confirmation before running') input")
        page.fill("#sce-editor-command", "echo p")
        shell_text = kind_preview()
        page.select_option("#sce-editor-kind", value="gcode")
        page.fill("#sce-editor-gcode", "G28")
        wait_preview("G28")
        gcode_text = kind_preview()
        page.select_option("#sce-editor-kind", value="mqtt")
        page.fill("#sce-editor-mqtt-topic", "home/p/set")
        wait_preview("home/p/set")
        mqtt_text = kind_preview()
        cancel_editor_dialog()
        OFFERS["mqtt"] = False
        check("the confirmation preview follows the kind picked, before saving",
              shell_text == "echo p" and gcode_text == "G-code: G28" and "home/p/set" in mqtt_text,
              "shell=%r gcode=%r mqtt=%r" % (shell_text, gcode_text, mqtt_text))

    def boxes_kept():
        OFFERS["mqtt"] = False
        add_command()
        page.fill("#sce-editor-command", "echo keep")
        page.select_option("#sce-editor-kind", value="gcode")
        page.fill("#sce-editor-gcode", "G28")
        page.select_option("#sce-editor-kind", value="shell")
        command_kept = page.locator("#sce-editor-command").input_value()
        page.select_option("#sce-editor-kind", value="gcode")
        gcode_kept = page.locator("#sce-editor-gcode").input_value()
        cancel_editor_dialog()
        check("a change of Kind keeps what was typed in the other kinds' boxes while the dialog is open",
              command_kept == "echo keep" and gcode_kept == "G28", "command=%r gcode=%r" % (command_kept, gcode_kept))

    def link_back_to_shell():
        OFFERS["mqtt"] = False
        edit_command("Kind shell")
        page.select_option("#sce-editor-kind", value="shell")
        page.fill("#sce-editor-command", "echo back")
        modal_done("#sce-editor")
        saved = entry_named("Kind shell")
        edit_command("Kind shell")
        reopened = page.locator("#sce-editor-kind").input_value()
        cancel_editor_dialog()
        check("a saved Link changed to Shell command saves no url, and reopens as Shell command",
              saved is not None and saved.get("command") == "echo back" and "url" not in saved and
              reopened == "shell", "saved=%s reopened=%r" % (json.dumps(saved), reopened))

    def device_offers():
        def open_add_control():
            page.get_by_role("button", name="Add control").click()
            wait_visible("#sce-device-editor")

        def close_device():
            page.evaluate("() => { $('#sce-device-editor').modal('hide'); }")
            wait_hidden("#sce-device-editor")

        OFFERS["mqtt"] = False
        offers_applied(open_add_control)
        without = source_options()
        close_device()
        OFFERS["mqtt"] = True
        offers_applied(open_add_control)
        with_mqtt = source_options()
        close_device()
        OFFERS["mqtt"] = False
        check("a control's Source pick lists MQTT topic only when the offers answer says so, on each open",
              "MQTT topic" in with_mqtt and "MQTT topic" not in without, "without=%s with=%s" % (without, with_mqtt))

    def command_box_absent():
        OFFERS["mqtt"] = True
        add_command()
        page.select_option("#sce-editor-kind", value="gcode")
        gcode_no_box = page.locator("#sce-editor #sce-editor-command").count() == 0
        page.select_option("#sce-editor-kind", value="mqtt")
        mqtt_no_box = page.locator("#sce-editor #sce-editor-command").count() == 0
        page.select_option("#sce-editor-kind", value="shell")
        shell_box = page.locator("#sce-editor #sce-editor-command").count() == 1
        cancel_editor_dialog()
        OFFERS["mqtt"] = False
        check("the Command box is absent for the G-code and MQTT publish kinds, and shown for Shell command",
              gcode_no_box and mqtt_no_box and shell_box,
              "gcode=%s mqtt=%s shell=%s" % (gcode_no_box, mqtt_no_box, shell_box))

    def link_preview():
        OFFERS["mqtt"] = False
        add_command()
        page.fill("#sce-editor-name", "Kind link preview")
        page.check("#sce-editor label:has-text('Ask for confirmation before running') input")
        page.select_option("#sce-editor-kind", value="link")
        page.fill("#sce-editor-url", "http://printer.local/lp")
        text = kind_preview()
        done_on = not page.locator("#sce-editor .modal-footer .btn-primary").is_disabled()
        cancel_editor_dialog()
        check("a Link command's confirmation preview shows Link: <url> before saving, and Done is enabled",
              text == "Link: http://printer.local/lp" and done_on, "preview=%r done_on=%s" % (text, done_on))

    def plugin_run_preview():
        show_entry({"action": "kind_plugin_preview", "name": "Kind plugin preview",
                    "run": {"plugin": "psucontrol", "api": "turn_psu_on"}})
        page.check("#sce-editor label:has-text('Ask for confirmation before running') input")
        text = kind_preview()
        cancel_editor_dialog()
        check("a plugin run's confirmation preview shows its plugin call",
              text == "psucontrol: turn_psu_on", "preview=%r" % text)

    for name, fn in (
            ("a new command lists Shell command, Link and G-code, and MQTT publish only when offers answers mqtt true", lists_new),
            ("a saved MQTT publish command opened with offers mqtt false still lists and selects MQTT publish", saved_mqtt_offers_off),
            ("a plugin helper run other than MQTT publish shows no Kind pick and saves its run unchanged", plugin_run_no_pick),
            ("picking G-code on a new command saves exactly run gcode with the non-blank lines, and no command or url", gcode_new),
            ("picking MQTT publish saves the MQTT run with the topic trimmed, retained false, and no command or url", mqtt_new),
            ("a saved shell command changed to Link saves url and no command", shell_to_link_and_gcode_to_shell),
            ("a saved Link changed to Shell command saves no url, and reopens as Shell command", link_back_to_shell),
            ("the Command box is absent for the G-code and MQTT publish kinds, and shown for Shell command",
             command_box_absent),
            ("a Link command's confirmation preview shows Link: <url> before saving", link_preview),
            ("a plugin run's confirmation preview shows its plugin call", plugin_run_preview),
            ("a control's Source pick lists MQTT topic only when the offers answer says so, on each open", device_offers),
            ("a saved G-code run's other key survives a G-code save and is dropped by a change to MQTT publish", kept_run_key),
            ("G-code with only blank lines, and MQTT publish with an empty topic, cannot be saved", blank_blocked),
            ("the confirmation preview follows the kind picked, before saving", preview_follows_kind),
            ("a change of Kind keeps what was typed in the other kinds' boxes while the dialog is open", boxes_kept)):
        step(name, fn)
    print("kind checks ran: %d" % (len(results) - results_before), flush=True)


LIVE_INTERVAL_BOX = "#settings_plugin_systemcommandeditor input[data-bind*='live_interval']"
STATUS_TIMEOUT_BOX = "#settings_plugin_systemcommandeditor input[data-bind*='status_timeout']"


def set_live_interval(seconds):
    # the value binding takes a typed number on change, so fill is followed by the change event
    page.fill(LIVE_INTERVAL_BOX, seconds)
    page.locator(LIVE_INTERVAL_BOX).dispatch_event("change")


def gaps_of(times):
    return [round(later - earlier, 2) for earlier, later in zip(times, times[1:])]


# saved live_interval -> the delay in milliseconds the editor's refresh must use (same table as the menu probe)
LIVE_INTERVAL_ROWS = [(2, 2000), ("2", 2000), (0, 5000), ("", 5000), (None, 5000), ("abc", 5000),
                      (-3, 1000), (0.2, 1000), (3600, 3600000), (99999, 3600000)]

# sets each typed value on the observable itself (no number box), then reads the editor's refresh period for it
REFRESH_MS_ROWS = """(rows) => {
    const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
    const setting = vm.settingsViewModel.settings.plugins.systemcommandeditor.live_interval;
    return rows.map((value) => { setting(value); return vm.refreshMs(); });
}"""


def live_interval_checks():
    """The status timeout box shows 10 and the cut line shows under Reads now. Then one live interval of 2 seconds
    sets how often a live plugin read and the printer values are read again: about every 2 seconds, not every 3.
    The interval is put back to 3, the value the timing checks expect, when this group ends."""
    open_settings()
    timeout_count = page.locator(STATUS_TIMEOUT_BOX).count()
    timeout_value = page.input_value(STATUS_TIMEOUT_BOX) if timeout_count else None
    check("the options row has a status timeout box that shows 10", timeout_count == 1 and timeout_value == "10",
          "count=%d value=%r" % (timeout_count, timeout_value))
    timeout_max = page.get_attribute(STATUS_TIMEOUT_BOX, "max") if timeout_count else None
    timeout_help = page.locator(STATUS_TIMEOUT_BOX).locator(
        "xpath=ancestor::div[contains(@class, 'sce-option')][1]").locator(".help-block").inner_text() \
        if timeout_count else ""
    check("the status timeout box stops at 3600 and its help says 1 to 3600 seconds",
          timeout_max == "3600" and "1 to 3600 seconds" in timeout_help, "max=%r help=%r" % (timeout_max, timeout_help))
    show_editor({"id": "live_cut", "type": "readout", "name": "Reads plugin",
                 "read": {"plugin": "probe", "helper": "probe_read", "live": False}})
    page.wait_for_timeout(400)
    cut = page.locator("#sce-device-editor .sce-reads-now .help-block", has_text="200 characters").count()
    check("Reads now says only the first 200 characters of the output are kept", cut == 1, "count=%d" % cut)
    cancel_editor()
    updates_box = "#settings_plugin_systemcommandeditor input[data-bind*='checked: settingsViewModel.settings.plugins.systemcommandeditor.live_updates']"
    was_on = page.is_checked(updates_box)
    if was_on:
        page.uncheck(updates_box)
    interval_enabled = page.is_enabled(LIVE_INTERVAL_BOX)
    if was_on:
        page.check(updates_box)
    check("the live interval box stays editable with live updates off, since it also paces the editor's refresh",
          interval_enabled, "enabled=%r" % interval_enabled)
    interval_max = page.get_attribute(LIVE_INTERVAL_BOX, "max")
    interval_help = page.locator(LIVE_INTERVAL_BOX).locator(
        "xpath=ancestor::div[contains(@class, 'sce-option')][1]").locator(".help-block").inner_text()
    check("the live interval box stops at 3600 and its help says 1 to 3600 seconds",
          interval_max == "3600" and "1 to 3600 seconds" in interval_help,
          "max=%r help=%r" % (interval_max, interval_help))
    try:
        read = page.evaluate(REFRESH_MS_ROWS, [value for value, _ in LIVE_INTERVAL_ROWS])
    finally:
        set_live_interval("3")
    wrong = [(value, want, got) for (value, want), got in zip(LIVE_INTERVAL_ROWS, read) if got != want]
    check("the editor's refresh time stays between 1 second and 1 hour for any typed interval", not wrong,
          "wrong (value, wanted ms, got ms)=%s" % wrong)
    try:
        set_live_interval("2")
        show_editor({"id": "live_two", "type": "readout", "name": "Reads plugin",
                     "read": {"plugin": "probe", "helper": "probe_read", "live": False}})
        page.wait_for_timeout(400)
        mark = len(reading_times)
        page.check("#sce-device-live")
        page.wait_for_timeout(7500)
        times = reading_times[mark:]
        cancel_editor()
        ticks = gaps_of(times[1:])
        check("with live updates every 2 seconds, a live plugin read is read again about every 2 seconds",
              len(times) >= 3 and all(1.6 <= gap <= 2.6 for gap in ticks),
              "gaps=%s" % ticks)
        show_editor({"id": "live_values", "type": "readout", "name": "Job", "read": {"printer": "values"},
                     "format": "{progress:.0f}%"})
        page.wait_for_timeout(400)
        mark = len(values_times)
        page.wait_for_timeout(7500)
        times = values_times[mark:]
        cancel_editor()
        gaps = gaps_of(times)
        check("the printer values refresh follows the same 2 second interval",
              len(times) >= 3 and all(1.6 <= gap <= 2.6 for gap in gaps), "gaps=%s" % gaps)
    finally:
        if page.locator("#sce-device-editor").is_visible():
            cancel_editor()
        set_live_interval("3")


def run_probe():
    global page
    started = time.time()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_context().new_page()
        page.on("pageerror", lambda error: print("page error: %s" % error, flush=True))
        page.on("console", lambda msg: print("console %s: %s" % (msg.type, msg.text), flush=True)
                if msg.type == "error" else None)
        page.route(SETTINGS_URL, handle_settings)
        page.route(COMMANDS_URL, handle_commands)
        page.route(PLUGIN_URL, handle_presets)
        page.route("**/api/system/commands/**", handle_execute)
        # OctoPrint asks for a fresh login before it posts system.actions and opens a password dialog. The probe has
        # no password, so the client is told there are no reauthentication requirements. The POST is still answered
        # by the probe, never forwarded, so the server enforces nothing here and no setting changes.
        page.route(REAUTH_URL, lambda route, request: route.fulfill(
            status=200, content_type="application/json", body=json.dumps({"requirements": {}})))
        if os.environ.get("SCE_DEBUG"):
            page.on("request", lambda req: print("request %s %s" % (req.method, req.url), flush=True)
                    if "/api/" in req.url else None)

        page.goto(BASE + "/", wait_until="domcontentloaded")
        page.wait_for_function("typeof ko !== 'undefined' && document.querySelector('#navbar_show_settings') !== null",
                               timeout=20000)
        open_settings()

        # 5a. fresh install: the fixture carries no condition anywhere
        base = state["base"] or {}
        plugin_base = (base.get("plugins") or {}).get("systemcommandeditor") or {}
        with_when = [a.get("action") for a in (base.get("system") or {}).get("actions") or []
                     if isinstance(a, dict) and a.get("when")]
        with_when += ["core." + k for k, v in (plugin_base.get("core") or {}).items()
                      if isinstance(v, dict) and v.get("when")]
        with_when += ["device." + d.get("id", "") for d in plugin_base.get("devices") or [] if d.get("when")]
        check("fresh fixture carries no condition", not with_when, json.dumps(with_when))

        keys = page.evaluate("""() => ko.toJS(ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor')).entries())
            .filter((e) => e.action !== 'divider').map((e) => [e.name, e.action])""")
        check("a doubled key in the saved list is renamed on load: the first keeps it, the later one takes _2",
              ["Laser off", "laser_off_cmd"] in keys and ["Spare twin", "laser_off_cmd_2"] in keys, json.dumps(keys))
        icon_picker_checks()
        busy_icon_checks()

        # Phase A: a switch device with two custom commands, a live consent preview, one condition
        add_switch_device("Laser")
        check("switch device added to the device list",
              page.locator("#settings_plugin_systemcommandeditor .sce-device-row", has_text="Laser").count() == 1)

        edit_command("Laser on", device="Laser", role="on")
        modal_done("#sce-editor")
        edit_command("Laser off", device="Laser", role="off")
        modal_done("#sce-editor")
        laser_control = page.locator("#settings_plugin_systemcommandeditor .sce-control", has_text="Laser")
        check("the Laser control draws one row with a button per command, and the commands have no rows of their own",
              laser_control.count() == 1 and
              laser_control.locator("button[data-action='laser_on_cmd'][title='Edit On']").count() == 1 and
              laser_control.locator("button[data-action='laser_off_cmd'][title='Edit Off']").count() == 1 and
              command_row("Laser on").count() == 0 and command_row("Laser off").count() == 0)
        # clear the fixture icons so both commands have none of their own
        for name in ("Laser on", "Laser off"):
            edit_command(name)
            page.fill("#sce-editor-icon", "")
            modal_done("#sce-editor")
        check("with no icon of its own, a switch's On button draws the power icon in green and Off in red",
              laser_control.locator("button[data-action='laser_on_cmd'] i.fa-power-off").count() == 1 and
              laser_control.locator("button[data-action='laser_off_cmd'] i.fa-power-off").count() == 1 and
              laser_control.locator("button[data-action='laser_on_cmd'] i.fa-power-off").evaluate(
                  "e => getComputedStyle(e).color") == "rgb(0, 200, 0)" and
              laser_control.locator("button[data-action='laser_off_cmd'] i.fa-power-off").evaluate(
                  "e => getComputedStyle(e).color") == "rgb(200, 0, 0)")

        # a second On on the same switch is blocked, and Done re-enables once it is Off
        edit_command("Laser off", role="on")
        page.wait_for_timeout(200)
        block_text = page.locator("#sce-editor .help-block:visible", has_text="already has that role").count()
        done_disabled = page.locator("#sce-editor .modal-footer .btn-primary").is_disabled()
        check("a second On on the same switch is blocked", block_text == 1 and done_disabled,
              "message=%s done_disabled=%s" % (block_text, done_disabled))
        page.select_option("#sce-editor .sce-role", value="off")
        page.wait_for_timeout(200)
        check("Done enables again once the role is Off",
              not page.locator("#sce-editor .modal-footer .btn-primary").is_disabled())
        modal_done("#sce-editor")

        # 4. live consent preview: the pre follows the command text
        edit_command("Laser off")
        page.check("#sce-editor label:has-text('Ask for confirmation') input")
        wait_visible("#sce-editor .sce-preview-command")
        pre = page.locator("#sce-editor .sce-preview-command").inner_text().strip()
        intro = page.locator("#sce-editor .sce-preview").inner_text()
        check("consent preview shows the command in a pre",
              pre == "echo off" and "The confirmation will show your message and this command:" in intro,
              "pre=%r" % pre)
        page.fill("#sce-editor-command", "echo one")
        page.wait_for_timeout(200)
        live = page.locator("#sce-editor .sce-preview-command").inner_text().strip()
        check("consent preview follows a changed command live", live == "echo one", "pre=%r" % live)
        page.locator("#sce-editor .modal-footer .btn:has-text('Cancel')").click()
        wait_hidden("#sce-editor")

        edit_command("Laser on")
        page.check("#sce-editor label:has-text('Limit to printer states') input")
        page.select_option("#sce-editor .sce-condition select >> nth=0", value="never")
        page.check("#sce-editor .sce-state-picks " + STATE_PICK.format("Printing"))
        page.select_option("#sce-editor .sce-condition select >> nth=1", value="disable")
        summary = page.locator("#sce-editor .sce-condition-summary").text_content().strip()
        check("condition summary reads the picked condition in words",
              summary == "Grayed out while the printer is Printing.", "summary=%r" % summary)
        modal_done("#sce-editor")

        # moving the Laser control's row moves both its commands together, above the Webcam divider
        laser_control.locator('button[title="Move up"]').click()
        page.wait_for_timeout(200)

        # 5b. the first save carries a condition on the one command this probe set, and none on core entries
        body = save_settings()
        if body is None:
            check("first save posts the settings", False, "no POST captured")
        else:
            plugin = (body.get("plugins") or {}).get("systemcommandeditor") or {}
            devices = plugin.get("devices")
            actions = first_actions(body)
            on_entry, off_entry = actions.get("laser_on_cmd", {}), actions.get("laser_off_cmd", {})
            laser = [d for d in devices or [] if d.get("id") == "laser"]
            check("POST carries the switch device in plugins.systemcommandeditor.devices",
                  isinstance(devices, list) and len(devices) == 3 and len(laser) == 1 and
                  laser[0].get("type") == "switch", json.dumps(devices))
            check("POST gives both commands group and role",
                  on_entry.get("group") == "laser" and on_entry.get("role") == "on" and
                  off_entry.get("group") == "laser" and off_entry.get("role") == "off",
                  json.dumps({"on": on_entry, "off": off_entry}))
            check("POST gives the condition to the one command only",
                  on_entry.get("when") == {"mode": "never", "states": ["printing"], "effect": "disable"} and
                  "when" not in off_entry and not [k for k, a in actions.items() if a.get("when")
                                                   and k != "laser_on_cmd"],
                  json.dumps({"on": on_entry.get("when"), "off": off_entry.get("when")}))
            core = plugin.get("core") or {}
            check("first save carries no condition on any core entry",
                  not [k for k, v in core.items() if isinstance(v, dict) and v.get("when")], json.dumps(core))
            order = [a.get("action") for a in (body.get("system") or {}).get("actions") or []]
            check("moving the Laser control moves both its commands together, above the Webcam divider",
                  order[:3] == ["laser_on_cmd", "laser_off_cmd", "divider"], json.dumps(order))

        # the On command's own icon and color replace the toggle icon on its button, once saved. The first save
        # closed the settings dialog, so reopen it before the list and the save below
        open_settings()
        edit_command("Laser on")
        page.fill("#sce-editor-icon", "fa-solid fa-bolt")
        page.locator("#sce-editor .sce-icon-color input[type=color]").fill("#ff0000")
        modal_done("#sce-editor")
        save_settings()
        open_settings()
        laser_on_button = page.locator("#settings_plugin_systemcommandeditor button[data-action='laser_on_cmd']").first
        on_drawn = laser_on_button.locator("i.fa-bolt").evaluate("el => getComputedStyle(el).color") \
            if laser_on_button.locator("i.fa-bolt").count() == 1 else None
        check("a switch's On button draws its command's own icon and color once saved",
              on_drawn == "rgb(255, 0, 0)" and laser_on_button.get_attribute("title") == "Edit On",
              "color=%r" % on_drawn)

        # Phase B: a device holding built-in commands; core editor for reboot and shutdown; a link and a readout
        open_settings()
        add_switch_device("Power")
        core_ok = core_edit("reboot", "Power", "restart", condition=True)
        core_ok = core_edit("shutdown", "Power", "off") and core_ok
        check("core editor opened for reboot and shutdown", core_ok)
        power = page.locator("#settings_plugin_systemcommandeditor .sce-core-list .sce-control", has_text="Power")
        check("Built-in commands draws one Power row with one button per member and no member rows",
              power.count() == 1 and power.locator("button[data-core-action='reboot']").count() == 1 and
              power.locator("button[data-core-action='shutdown']").count() == 1 and
              page.locator("#settings_plugin_systemcommandeditor .sce-core-list .sce-command",
                           has_text="Reboot system").count() == 0 and
              page.locator("#settings_plugin_systemcommandeditor .sce-core-list .sce-command",
                           has_text="Shutdown system").count() == 0)
        check("a built-in restart button with no icon of its own draws the restart icon",
              power.locator("button[data-core-action='reboot'] i.fa-rotate-right").count() == 1)
        core_row("shutdown").click()
        wait_visible("#sce-editor")
        page.fill("#sce-editor-icon", "fa-solid fa-bolt")
        modal_done("#sce-editor")
        check("a built-in command on a control draws its core icon when set",
              power.locator("button[data-core-action='shutdown'] i.fa-bolt").count() == 1)

        # 2. kind conflict: a device holding built-in commands cannot take a custom command
        edit_command("Laser off", device="Power")
        conflict = page.locator("#sce-editor .help-block:visible", has_text="custom command cannot use it").count()
        conflict_disabled = page.locator("#sce-editor .modal-footer .btn-primary").is_disabled()
        check("a built-in device blocks a custom command with a message",
              conflict == 1 and conflict_disabled, "message=%s done_disabled=%s" % (conflict, conflict_disabled))
        page.locator("#sce-editor .modal-footer .btn:has-text('Cancel')").click()
        wait_hidden("#sce-editor")

        # 3. the control editor no longer offers Link; a readout with no condition still goes in
        page.get_by_role("button", name="Add control").click()
        wait_visible("#sce-device-editor")
        check("the control editor no longer offers Link",
              page.locator("#sce-device-type option[value='link']").count() == 0)
        page.select_option("#sce-device-type", value="readout")
        page.fill("#sce-device-name", "Load")
        page.fill("#sce-device-status", "uptime")
        modal_done("#sce-device-editor")

        body = save_settings()
        if body is None:
            check("second save posts the settings", False, "no POST captured")
        else:
            plugin = (body.get("plugins") or {}).get("systemcommandeditor") or {}
            # OctoPrint posts only what changed, so a key the rig already holds is absent from the POST; judge the
            # settings as they stand after the save (the rig's values merged with the POST)
            core = ((state["current"].get("plugins") or {}).get("systemcommandeditor") or {}).get("core") or {}
            devices = {d.get("id"): d for d in plugin.get("devices") or []}
            reboot, shutdown = core.get("reboot") or {}, core.get("shutdown") or {}
            check("core reboot carries group, role and the condition",
                  reboot.get("group") == "power" and reboot.get("role") == "restart" and
                  reboot.get("when") == {"mode": "never", "states": ["printing"], "effect": "disable"},
                  json.dumps(reboot))
            check("core shutdown carries group and role and no condition",
                  shutdown.get("group") == "power" and shutdown.get("role") == "off" and not shutdown.get("when"),
                  json.dumps(shutdown))
            load = devices.get("load", {})
            check("readout device added without a condition carries no when",
                  load.get("type") == "readout" and "when" not in load, json.dumps(load))
            check("no device of type link is written",
                  not [d for d in plugin.get("devices") or [] if d.get("type") == "link"])

        # Phase C: delete the switch device; its two custom commands leave the list, the ungrouped twin stays
        open_settings()
        page.locator("#settings_plugin_systemcommandeditor .sce-device-row", has_text="Laser").locator(
            'button[title="Delete"]').click()
        proceed = page.locator("a:visible, button:visible").filter(has_text="Proceed").first
        proceed.wait_for(state="visible", timeout=8000)
        dialog_text = page.evaluate("() => document.body.innerText")
        check("the delete confirmation names the control and its 2 custom commands",
              'removes the control "Laser" and its 2 custom commands' in dialog_text, dialog_text[:200])
        proceed.click()
        page.wait_for_timeout(300)
        body = save_settings()
        if body is None:
            check("save after delete posts the settings", False, "no POST captured")
        else:
            actions = first_actions(body)
            twin = [a for a in actions.values() if a.get("name") == "Spare twin"]
            devices = ((body.get("plugins") or {}).get("systemcommandeditor") or {}).get("devices") or []
            check("delete removes both custom commands of the control and keeps the ungrouped command",
                  "laser_on_cmd" not in actions and "laser_off_cmd" not in actions and len(twin) == 1
                  and "group" not in twin[0] and "laser" not in [d.get("id") for d in devices],
                  json.dumps({"devices": [d.get("id") for d in devices], "actions": actions}))

        # Phase C2: delete the Power control, which groups the built-in reboot and shutdown and has no custom commands;
        # the built-in commands are kept and detached, and the confirmation keeps today's wording
        open_settings()
        page.locator("#settings_plugin_systemcommandeditor .sce-device-row", has_text="Power").locator(
            'button[title="Delete"]').click()
        proceed = page.locator("a:visible, button:visible").filter(has_text="Proceed").first
        proceed.wait_for(state="visible", timeout=8000)
        power_text = page.evaluate("() => document.body.innerText")
        check("deleting a control with no custom commands keeps today's confirmation wording",
              'removes the control "Power" and its role on each command.' in power_text,
              power_text[:200])
        proceed.click()
        page.wait_for_timeout(300)
        save_settings()
        after = ((state["current"].get("plugins") or {}).get("systemcommandeditor") or {})
        after_core = after.get("core") or {}
        check("deleting the Power control keeps reboot and shutdown and clears their group and role",
              "reboot" in after_core and "shutdown" in after_core
              and not (after_core.get("reboot") or {}).get("group") and not (after_core.get("reboot") or {}).get("role")
              and not (after_core.get("shutdown") or {}).get("group") and not (after_core.get("shutdown") or {}).get("role")
              and "power" not in [d.get("id") for d in after.get("devices") or []],
              json.dumps({"devices": [d.get("id") for d in after.get("devices") or []], "core": after_core}))

        # Phase D: add from presets; cpu is ticked, throttle is unavailable, disk is already a device
        open_settings()
        # earlier phases put reboot and shutdown on a control; free them so the host switch must set both roles itself
        page.evaluate("""() => {
            const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
            const settings = Object.assign({}, vm.coreSettings());
            ['reboot', 'shutdown'].forEach((a) => { settings[a] = Object.assign({}, settings[a], {group: '', role: ''}); });
            vm.coreSettings(settings);
            vm._coreDirty = true;
        }""")
        page.get_by_role("button", name="Add from presets").click()
        wait_visible("#sce-presets .sce-preset-row")
        rows = page.locator("#sce-presets .sce-preset-row[data-group=readouts]")
        # the popup opens with the filter on: what this system lacks is left out, and counted beside the filter
        all_rows = page.locator("#sce-presets .sce-preset-row")
        fits = page.evaluate("""() => { const b = document.querySelector('#sce-presets').getBoundingClientRect();
            return {top: Math.round(b.top), bottom: Math.round(b.bottom), height: window.innerHeight}; }""")
        check("the presets popup stays inside the window after its list arrives",
              fits["top"] >= 0 and fits["bottom"] <= fits["height"], json.dumps(fits))
        hidden_note = page.locator("#sce-presets .sce-hidden-count")
        check("the presets popup opens showing only what this system has",
              page.locator("#sce-presets .sce-filter input").is_checked() and rows.count() == 2
              and all_rows.filter(has_text="Not detected on this system").count() == 0
              and all_rows.filter(has_text="Throttling").count() == 0 and all_rows.filter(has_text="Sync the clock").count() == 0,
              "readouts=%d" % rows.count())
        check("the popup says how many presets the filter left out",
              hidden_note.is_visible() and "not available here" in hidden_note.inner_text(),
              "text=%r" % hidden_note.inner_text())
        headings = [h.strip().split("\n")[0].split(" ")[0].lower() for h in page.locator("#sce-presets h4").all_inner_texts()]
        check("the popup groups presets by kind in the editor's type order, with no plugin headings",
              headings == ["switches", "actions", "readouts", "commands"] and page.locator("#sce-presets h5").count() == 0,
              "headings=%s" % headings)
        desc = all_rows.filter(has_text="Disk free").locator(".sce-desc").inner_text()
        check("a preset's description names where it comes from", desc.startswith("This system"), "desc=%r" % desc)
        show_all_presets()
        check("with the filter off the popup counts nothing as left out", not hidden_note.is_visible())
        page.wait_for_timeout(200)
        fits_all = page.evaluate("""() => { const b = document.querySelector('#sce-presets').getBoundingClientRect();
            return {top: Math.round(b.top), bottom: Math.round(b.bottom), height: window.innerHeight}; }""")
        check("the presets popup stays inside the window when the filter makes its list longer",
              fits_all["top"] >= 0 and fits_all["bottom"] <= fits_all["height"], json.dumps(fits_all))
        check("presets modal lists three readout rows", rows.count() == 3, "rows=%d" % rows.count())
        cpu = rows.filter(has_text="CPU temperature")
        throttle = rows.filter(has_text="Throttling")
        # a ticked preset stays listed when the filter comes back on; unticked, it leaves again
        throttle.locator("input").check()
        page.locator("#sce-presets .sce-filter input").check()
        kept = rows.filter(has_text="Throttling").count()
        # a plain click: the row leaves the list the moment it is unticked, so there is no box left to read back
        rows.filter(has_text="Throttling").locator("input").click()
        gone = rows.filter(has_text="Throttling").count()
        check("a ticked preset this system lacks stays listed with the filter on, and leaves when unticked",
              kept == 1 and gone == 0, "kept=%d gone=%d" % (kept, gone))
        show_all_presets()
        check("the filter sits in the popup's header, outside the scrolling list",
              page.locator("#sce-presets .modal-header .sce-filter").count() == 1
              and page.locator("#sce-presets .modal-body .sce-filter").count() == 0)
        disk_row = rows.filter(has_text="Disk free")
        check("an undetected readout stays pickable and shows Not detected on this system",
              throttle.locator("input").is_enabled() and not throttle.locator("input").is_checked() and
              throttle.filter(has_text="Not detected on this system").count() == 1)
        check("disk is enabled and ticked because a control carries its marker",
              disk_row.locator("input").is_enabled() and disk_row.locator("input").is_checked())
        check("cpu readout starts unticked", cpu.locator("input").is_enabled() and not cpu.locator("input").is_checked())
        cpu.locator("input").check()
        srows = page.locator("#sce-presets .sce-preset-row[data-group=switches]")
        check("presets modal lists the host and OctoPrint switches, unticked while absent",
              srows.count() == 2 and srows.filter(has_text="probe-host").count() == 1
              and not srows.nth(0).locator("input").is_checked() and not srows.nth(1).locator("input").is_checked(),
              "rows=%d" % srows.count())
        # each kind lists what is already added first, then by name
        readout_names = [t.strip() for t in rows.locator(".sce-name").all_inner_texts()]
        check("a kind lists the added preset first, then the rest by name",
              readout_names == ["Disk free", "CPU temperature", "Throttling"], "names=%s" % readout_names)
        srows.filter(has_text="probe-host").locator("input").check()
        mrows = page.locator("#sce-presets .sce-preset-row[data-group=maintenance]")
        check("presets modal lists three maintenance rows", mrows.count() == 3, "rows=%d" % mrows.count())
        backup = mrows.filter(has_text="Back up OctoPrint now")
        wifi = mrows.filter(has_text="Turn Wi-Fi power saving off")
        clock = mrows.filter(has_text="Sync the clock")
        check("backup is enabled and unticked until picked",
              backup.locator("input").is_enabled() and not backup.locator("input").is_checked())
        backup.locator("input").check()
        check("Wi-Fi power saving shows the sudo note, stays enabled and unticked",
              wifi.filter(has_text="Needs passwordless sudo").count() == 1 and wifi.locator("input").is_enabled()
              and not wifi.locator("input").is_checked())
        check("clock stays enabled and shows its note or Not detected on this system",
              clock.locator("input").is_enabled() and
              clock.filter(has_text="Not detected on this system").count() + clock.filter(has_text="Needs passwordless sudo").count() >= 1)
        disk_row.locator("input").uncheck()
        page.locator("#sce-presets .modal-footer .btn-primary").click()
        wait_hidden("#sce-presets")
        body = save_settings()
        if body is None:
            check("save after presets posts the settings", False, "no POST captured")
        else:
            devices = ((body.get("plugins") or {}).get("systemcommandeditor") or {}).get("devices") or []
            cpu_entry = [d for d in devices if d.get("id") == "cpu"]
            check("POST carries cpu from presets with its marker and no section",
                  len(cpu_entry) == 1 and set(cpu_entry[0]) == {"id", "type", "name", "icon", "status", "preset"}
                  and cpu_entry[0].get("preset") == "cpu"
                  and cpu_entry[0].get("type") == "readout", json.dumps(cpu_entry))
            saved_actions = list((body.get("system") or {}).get("actions") or [])
            status_at = [i for i, a in enumerate(saved_actions) if a == {"action": "divider", "name": "Status"}]
            cpu_place = [i for i, a in enumerate(saved_actions) if a.get("device") == "cpu"]
            check("POST places cpu under the Status divider, as its own entry with no command",
                  len(status_at) == 1 and len(cpu_place) == 1 and cpu_place[0] > status_at[0]
                  and saved_actions[cpu_place[0]] == {"action": "cpu", "name": "CPU temperature", "device": "cpu", "preset": "cpu"},
                  json.dumps(saved_actions))
            host = [d for d in devices if d.get("id") == "host"]
            # OctoPrint posts only changed keys, so the roles are judged from the settings as they stand after the save
            core = ((state["current"].get("plugins") or {}).get("systemcommandeditor") or {}).get("core") or {}
            check("ticking the host switch adds it first and joins reboot and shutdown to it by role",
                  devices[:1] == [{"id": "host", "type": "switch", "name": "probe-host", "icon": "fa-solid fa-server", "preset": "host"}]
                  and (core.get("reboot") or {}).get("group") == "host" and (core.get("reboot") or {}).get("role") == "restart"
                  and (core.get("shutdown") or {}).get("group") == "host" and (core.get("shutdown") or {}).get("role") == "off",
                  json.dumps({"host": host, "core": core}))
            check("a hand-made readout with a preset's id but no marker is left alone",
                  len([d for d in devices if d.get("id") == "throttle" and not d.get("preset")]) == 1,
                  json.dumps([d.get("id") for d in devices]))
            check("unticking an added readout and applying removes it from the POST",
                  len([d for d in devices if d.get("id") == "disk"]) == 0, json.dumps([d.get("id") for d in devices]))
            saved = list((body.get("system") or {}).get("actions") or [])
            check("POST system.actions ends with the Maintenance divider and the ticked backup command",
                  len(saved) >= 2 and saved[-2] == {"action": "divider", "name": "Maintenance"}
                  and saved[-1].get("action") == "backup_now" and saved[-1].get("async") is True
                  and not [a for a in saved if a.get("action") == "wifi_powersave_off"],
                  json.dumps(saved[-2:]))

        # Phase D2: the host switch is now present, so it starts ticked; unticking it removes it and frees its members
        open_settings()
        page.get_by_role("button", name="Add from presets").click()
        wait_visible("#sce-presets .sce-preset-row[data-group=switches]")
        host_row = page.locator("#sce-presets .sce-preset-row[data-group=switches]").filter(has_text="probe-host")
        check("a present switch starts ticked", host_row.locator("input").is_checked())
        host_row.locator("input").uncheck()
        page.locator("#sce-presets .modal-footer .btn-primary").click()
        wait_hidden("#sce-presets")
        save_settings()
        after = ((state["current"].get("plugins") or {}).get("systemcommandeditor") or {})
        after_core = after.get("core") or {}
        check("unticking the host switch removes it and detaches reboot and shutdown",
              not [d for d in after.get("devices") or [] if d.get("id") == "host"]
              and not (after_core.get("reboot") or {}).get("group") and not (after_core.get("shutdown") or {}).get("group"),
              json.dumps({"devices": [d.get("id") for d in after.get("devices") or []], "core": after_core}))

        # Phase D3: plugin presets. PSU Control is a switch reading get_psu_state, with On and Off run commands
        open_settings()
        page.get_by_role("button", name="Add from presets").click()
        wait_visible("#sce-presets .sce-plugin-row")
        plugin_rows = page.locator("#sce-presets .sce-plugin-row")
        psu_row = plugin_rows.filter(has_text="PSU Control")
        grbl_row = plugin_rows.filter(has_text="Grbl")
        check("with the filter on the popup leaves out the plugin preset this system lacks",
              plugin_rows.count() == 4 and plugin_rows.filter(has_text="Webcam (ustreamer)").count() == 0,
              "rows=%d" % plugin_rows.count())
        show_all_presets()
        grbl_desc = grbl_row.locator(".sce-desc").inner_text()
        check("the presets picker lists all five plugin presets unticked, under kinds, with no plugin heading",
              page.locator("#sce-presets h4", has_text="Plugin devices").count() == 0
              and page.locator("#sce-presets h5").count() == 0 and plugin_rows.count() == 5
              and not psu_row.locator("input").is_checked() and not grbl_row.locator("input").is_checked(),
              "rows=%d" % plugin_rows.count())
        check("a plugin preset's description names its plugin", grbl_desc == "Better Grbl Support", "desc=%r" % grbl_desc)
        psu_row.locator("input").check()
        page.locator("#sce-presets .modal-footer .btn-primary").click()
        wait_hidden("#sce-presets")
        body = save_settings()
        if body is None:
            check("save after plugin pick posts the settings", False, "no POST captured")
        else:
            plugin = (body.get("plugins") or {}).get("systemcommandeditor") or {}
            devices = plugin.get("devices") or []
            psu = [d for d in devices if d.get("id") == "psu_control"]
            saved = list((body.get("system") or {}).get("actions") or [])
            check("POST carries the PSU control with its marker, its read and a key from its name",
                  len(psu) == 1 and psu[0].get("preset") == "psucontrol:psu" and psu[0].get("type") == "switch"
                  and psu[0].get("read") == {"plugin": "psucontrol", "api": "get_psu_state"}, json.dumps(psu))
            div_at = [i for i, a in enumerate(saved) if a == {"action": "divider", "name": "Plugin devices"}]
            on_entry = next((a for a in saved if a.get("action") == "psu_control_on"), {})
            off_entry = next((a for a in saved if a.get("action") == "psu_control_off"), {})
            check("POST places On and Off under a Plugin devices divider, each with run, role, group and marker",
                  len(div_at) == 1 and on_entry.get("run") == {"plugin": "psucontrol", "api": "turn_psu_on"}
                  and on_entry.get("role") == "on" and on_entry.get("group") == "psu_control"
                  and on_entry.get("preset") == "psucontrol:psu" and div_at and
                  saved.index(on_entry) > div_at[0] and
                  off_entry.get("run") == {"plugin": "psucontrol", "api": "turn_psu_off"}
                  and off_entry.get("role") == "off" and off_entry.get("group") == "psu_control"
                  and off_entry.get("preset") == "psucontrol:psu",
                  json.dumps({"on": on_entry, "off": off_entry, "dividers": div_at}))
        open_settings()  # the save closed the settings pane
        edit_command("On")
        run_line = page.locator("#sce-editor .sce-run-line").inner_text().strip()
        no_command_box = page.locator("#sce-editor #sce-editor-command").count() == 0
        done_on = not page.locator("#sce-editor .modal-footer .btn-primary").is_disabled()
        check("the PSU On command editor shows its plugin call with no Command textarea and Done enabled",
              run_line == "psucontrol: turn_psu_on" and no_command_box and done_on,
              "run=%r no_box=%s done=%s" % (run_line, no_command_box, done_on))
        page.locator("#sce-editor .modal-footer .btn:has-text('Cancel')").click()
        wait_hidden("#sce-editor")
        page.locator("#settings_plugin_systemcommandeditor .sce-device-row", has_text="PSU Control").locator(
            'button[title="Edit"]').click()
        wait_visible("#sce-device-editor")
        read_line = page.locator("#sce-device-editor .sce-read-line").inner_text().strip()
        no_status_box = page.locator("#sce-device-status").count() == 0
        check("the PSU control editor shows its read call with no Status command textarea",
              read_line == "psucontrol: get_psu_state" and no_status_box,
              "read=%r no_status_box=%s" % (read_line, no_status_box))
        page.locator("#sce-device-editor .modal-footer .btn:has-text('Cancel')").click()
        wait_hidden("#sce-device-editor")

        # Run now on the saved PSU On command (saved and unchanged, so it can run): the plugin's run is posted and
        # OctoPrint's own execute is not; then an error answer shows its text literally in the toast
        open_settings()
        edit_command("On")
        run_now = page.locator("#sce-editor .modal-footer button:has-text('Run now')")
        page.wait_for_timeout(300)
        runnable = run_now.is_enabled()
        runs_before, executes_before = len(runs), len(executes)
        run_now.click()
        end = time.time() + 8
        while len(runs) == runs_before and time.time() < end:
            page.wait_for_timeout(100)
        page.wait_for_timeout(300)
        check("Run now is enabled on the saved PSU On command", runnable)
        check("Run now posts the plugin's run command with the action, never OctoPrint's own execute",
              len(runs) == runs_before + 1 and runs[-1] == {"command": "run", "action": "psu_control_on"}
              and len(executes) == executes_before,
              "runs=%s executes=%s" % (runs[runs_before:], executes[executes_before:]))

        RUN_ANSWER.clear()
        RUN_ANSWER.update({"ok": False, "error": "<b>bad</b>"})
        runs_before = len(runs)
        run_now.click()
        end = time.time() + 8
        while len(runs) == runs_before and time.time() < end:
            page.wait_for_timeout(100)
        # the earlier success toast may still be showing, so look for the error toast by its text
        end = time.time() + 8
        toast_text = ""
        while time.time() < end and "bad" not in toast_text:
            toast_text = " | ".join(page.locator(".ui-pnotify-text").all_inner_texts())
            page.wait_for_timeout(100)
        toast_bold = page.locator(".ui-pnotify .ui-pnotify-text b").count()
        check("a failed Run now shows its error as literal text, with no bold element in the toast",
              "<b>bad</b>" in toast_text and toast_bold == 0,
              "text=%r bold=%d" % (toast_text, toast_bold))
        page.locator("#sce-editor .modal-footer .btn:has-text('Cancel')").click()
        wait_hidden("#sce-editor")
        RUN_ANSWER.clear()
        RUN_ANSWER.update({"ok": True, "output": "done"})

        # saving the PSU control through its editor keeps its plugin read and adds no status command
        page.locator("#settings_plugin_systemcommandeditor .sce-device-row", has_text="PSU Control").locator(
            'button[title="Edit"]').click()
        wait_visible("#sce-device-editor")
        modal_done("#sce-device-editor")
        psu = page.evaluate("""() => ko.toJS(ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'))
            .devices()).find((d) => d.preset === 'psucontrol:psu')""")
        check("saving a plugin control through its editor keeps its read and adds no status",
              psu is not None and psu.get("read") == {"plugin": "psucontrol", "api": "get_psu_state"}
              and not psu.get("status"), json.dumps(psu))

        open_settings()
        page.get_by_role("button", name="Add from presets").click()
        wait_visible("#sce-presets .sce-plugin-row")
        check("a present plugin preset starts ticked",
              plugin_rows.filter(has_text="PSU Control").locator("input").is_checked())
        plugin_rows.filter(has_text="PSU Control").locator("input").uncheck()
        page.locator("#sce-presets .modal-footer .btn-primary").click()
        wait_hidden("#sce-presets")
        body = save_settings() or {}
        plugin = (body.get("plugins") or {}).get("systemcommandeditor") or {}
        left_devices = [d.get("id") for d in plugin.get("devices") or []]
        left_actions = list((body.get("system") or {}).get("actions") or [])
        check("unticking the PSU preset removes its control, both commands and the empty Plugin devices divider",
              "psu_control" not in left_devices
              and not [a for a in left_actions if a.get("preset") == "psucontrol:psu" or a.get("group") == "psu_control"]
              and not [a for a in left_actions if a == {"action": "divider", "name": "Plugin devices"}],
              json.dumps({"devices": left_devices, "actions": left_actions[-3:]}))

        # Phase D4: the OctoPrint group. Webcam snapshot is a command-only link; G-code macros is an action control
        open_settings()
        page.get_by_role("button", name="Add from presets").click()
        wait_visible("#sce-presets .sce-plugin-row")
        snap_row = page.locator("#sce-presets .sce-plugin-row", has_text="Webcam snapshot")
        send_row = page.locator("#sce-presets .sce-plugin-row", has_text="G-code macros")
        check("the picker's OctoPrint group offers Webcam snapshot, unticked",
              snap_row.count() == 1 and not snap_row.locator("input").is_checked())
        check("the G-code preset row reads G-code macros", send_row.count() == 1)
        snap_row.locator("input").check()
        send_row.locator("input").check()
        page.locator("#sce-presets .modal-footer .btn-primary").click()
        wait_hidden("#sce-presets")
        # in memory, before any save: a command-only preset's command carries no group and no role
        in_memory = page.evaluate("""() => {
            const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
            const e = vm.entries().find(x => x.preset === 'octoprint:snapshot');
            return e ? {hasGroup: 'group' in e, hasRole: 'role' in e} : null;
        }""")
        check("the picked command-only preset's command carries no group and no role",
              in_memory == {"hasGroup": False, "hasRole": False}, json.dumps(in_memory))
        body = save_settings()
        if body is None:
            check("save after OctoPrint pick posts the settings", False, "no POST captured")
        else:
            devices = ((body.get("plugins") or {}).get("systemcommandeditor") or {}).get("devices") or []
            system_actions = (body.get("system") or {}).get("actions") or []
            snap_device = [d for d in devices if d.get("preset") == "octoprint:snapshot"]
            snap = [a for a in system_actions if a.get("preset") == "octoprint:snapshot"]
            check("ticking Webcam snapshot and saving adds a standalone link with its marker and no control",
                  not snap_device and len(snap) == 1 and snap[0].get("url") == SNAPSHOT_URL and
                  "group" not in snap[0] and "role" not in snap[0] and "command" not in snap[0],
                  json.dumps({"devices": snap_device, "actions": snap}))

        # the Show a message macro opens with its G-code lines in a textarea; replacing them saves the new lines
        open_settings()
        edit_command("Show a message")
        gcode_before = page.locator("#sce-editor-gcode").input_value()
        check("a G-code macro opens with a G-code textarea holding its lines",
              gcode_before == "M117 Hello from System Commands", "gcode=%r" % gcode_before)
        page.fill("#sce-editor-gcode", "G28\nM117 done\n\n")
        modal_done("#sce-editor")
        body = save_settings()
        if body is None:
            check("save after G-code edit posts the settings", False, "no POST captured")
        else:
            saved_send = next((a for a in (body.get("system") or {}).get("actions") or []
                               if a.get("preset") == "octoprint:gcode"), {})
            check("replacing the lines and saving posts run gcode with the trimmed non-blank lines",
                  saved_send.get("run") == {"gcode": ["G28", "M117 done"]}, json.dumps(saved_send))

        # clearing every G-code line shows the error and disables Done
        open_settings()
        edit_command("Show a message")
        page.fill("#sce-editor-gcode", "  \n\n")
        page.wait_for_timeout(200)
        error_text = page.locator("#sce-editor").inner_text()
        done_disabled = page.locator("#sce-editor .modal-footer .btn-primary").is_disabled()
        check("clearing every G-code line shows the error and disables Done",
              "Enter at least one G-code line." in error_text and done_disabled,
              "done_disabled=%s" % done_disabled)
        page.locator("#sce-editor .modal-footer .btn:has-text('Cancel')").click()
        wait_hidden("#sce-editor")

        # Phase D6: a new command of kind Link saves its url and no command; an empty URL shows the error and
        # disables Done; its row shows the link as its run text
        open_settings()
        page.get_by_role("button", name="Add command").click()
        wait_visible("#sce-editor")
        page.fill("#sce-editor-name", "Open printer page")
        page.select_option("#sce-editor-kind", value="link")
        page.fill("#sce-editor-url", "")
        page.wait_for_timeout(200)
        error_text = page.locator("#sce-editor").inner_text()
        done_disabled = page.locator("#sce-editor .modal-footer .btn-primary").is_disabled()
        check("an empty URL shows the error and disables Done",
              "A URL is required for a link." in error_text and done_disabled, "done_disabled=%s" % done_disabled)
        page.fill("#sce-editor-url", "http://printer.local/page")
        # a link joins only an action control, as its run button
        offered = page.evaluate("""() => {
            const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
            const ids = Array.from(document.querySelectorAll('#sce-editor-device option')).map(o => o.value).filter(v => v);
            return ids.map(id => (vm.devices().find(d => d.id === id) || {}).type);
        }""")
        check("a Link command's Control list offers only action controls",
              len(offered) > 0 and all(t == "action" for t in offered), "types=%s" % offered)
        page.select_option("#sce-editor-device", index=1)
        page.wait_for_timeout(200)
        roles = page.locator("#sce-editor .sce-role option").evaluate_all("os => os.map(o => o.value)")
        check("a Link command in a control offers only the run role", roles == ["", "run"], "roles=%s" % roles)
        page.select_option("#sce-editor-device", value="")
        modal_done("#sce-editor")
        code = command_row("Open printer page").locator("code.sce-cmd").text_content().strip()
        check("the Custom commands row shows the link as Link: <url>",
              code == "Link: http://printer.local/page", "code=%r" % code)
        body = save_settings()
        if body is None:
            check("save after the Link command posts the settings", False, "no POST captured")
        else:
            saved = next((a for a in (body.get("system") or {}).get("actions") or []
                          if a.get("name") == "Open printer page"), {})
            check("a new Link command saves its url and no command or run",
                  saved.get("url") == "http://printer.local/page" and "command" not in saved and "run" not in saved,
                  json.dumps(saved))

        # Phase D7: reopening the saved link shows kind Link with its URL; with a confirmation on, the preview shows
        # its link text; unticking it again leaves the saved link as it was
        open_settings()
        edit_command("Open printer page")
        kind_value = page.locator("#sce-editor-kind").input_value()
        url_value = page.locator("#sce-editor-url").input_value()
        check("reopening a saved link command shows kind Link with its URL",
              kind_value == "link" and url_value == "http://printer.local/page",
              "kind=%r url=%r" % (kind_value, url_value))
        page.check("#sce-editor label:has-text('Ask for confirmation before running') input")
        preview = page.locator("#sce-editor pre.sce-preview-command").inner_text().strip()
        check("with a confirmation on, the preview shows Link: <url> as the link is typed",
              preview == "Link: http://printer.local/page", "preview=%r" % preview)
        page.uncheck("#sce-editor label:has-text('Ask for confirmation before running') input")
        modal_done("#sce-editor")
        saved_link = page.evaluate("""() => {
            const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
            const e = vm.entries().find(x => x.name === 'Open printer page');
            return e ? {url: e.url, hasCommand: 'command' in e, hasRun: 'run' in e} : null;
        }""")
        check("saving the link unchanged keeps its url and no command or run",
              saved_link == {"url": "http://printer.local/page", "hasCommand": False, "hasRun": False},
              json.dumps(saved_link))

        # Phase D5: an undetected webcam preset shows its label and stays tickable; PSU and Grbl (no available key)
        # show no label; ticking Grbl and the webcam preset posts Grbl's icon-bearing command and the webcam switch
        open_settings()
        page.get_by_role("button", name="Add from presets").click()
        wait_visible("#sce-presets .sce-plugin-row")
        show_all_presets()
        webcam_row = page.locator("#sce-presets .sce-plugin-row", has_text="Webcam (ustreamer)")
        psu_row = page.locator("#sce-presets .sce-plugin-row", has_text="PSU Control")
        grbl_row = page.locator("#sce-presets .sce-plugin-row", has_text="Grbl")
        webcam_text = webcam_row.inner_text()
        check("an undetected webcam preset shows Not detected on this system and stays tickable",
              "Not detected on this system" in webcam_text and webcam_row.locator("input").is_enabled(),
              "text=%r" % webcam_text)
        check("the PSU Control and Grbl rows show no label",
              "Not detected" not in psu_row.inner_text() and "Not detected" not in grbl_row.inner_text())
        grbl_row.locator("input").check()
        webcam_row.locator("input").check()
        page.locator("#sce-presets .modal-footer .btn-primary").click()
        wait_hidden("#sce-presets")
        body = save_settings()
        if body is None:
            check("save after Grbl and webcam picks posts the settings", False, "no POST captured")
        else:
            plugin = (body.get("plugins") or {}).get("systemcommandeditor") or {}
            devices = plugin.get("devices") or []
            saved = list((body.get("system") or {}).get("actions") or [])
            home = next((a for a in saved if a.get("action") == "grbl_home"), {})
            check("ticking Grbl and saving posts its Home run with the icon the fixture gives it",
                  home.get("run") == {"plugin": "bettergrblsupport", "api": "home"}
                  and home.get("icon") == "fa-solid fa-house", json.dumps(home))
            reset = next((a for a in saved if a.get("action") == "grbl_reset"), {})
            check("ticking Grbl carries each command's control and printer conditions into the saved entries",
                  home.get("when_control") == {"mode": "only", "states": ["Idle", "Alarm"], "effect": "disable"}
                  and reset.get("when") == {"mode": "never", "states": ["printing"], "effect": "disable"},
                  json.dumps([home, reset]))
            web = [d for d in devices if d.get("preset") == "webcam:ustreamer"]
            check("ticking the webcam preset posts a switch with its status and marker",
                  len(web) == 1 and web[0].get("type") == "switch"
                  and web[0].get("status") == "systemctl is-active ustreamer.service", json.dumps(web))
            web_cmds = [a for a in saved if a.get("preset") == "webcam:ustreamer"]
            check("the webcam preset's three entries carry command, role and icon, and no run",
                  len(web_cmds) == 3 and all("run" not in a and a.get("command") and a.get("role")
                                             and a.get("icon") for a in web_cmds)
                  and [a.get("role") for a in web_cmds] == ["on", "off", "restart"],
                  json.dumps(web_cmds))
        # put the picker back as it was: untick both and save
        open_settings()
        page.get_by_role("button", name="Add from presets").click()
        wait_visible("#sce-presets .sce-plugin-row")
        added_webcam = page.locator("#sce-presets .sce-plugin-row", has_text="Webcam (ustreamer)")
        check("an added preset this system lacks stays listed with the filter on, so it can be removed",
              page.locator("#sce-presets .sce-filter input").is_checked() and added_webcam.count() == 1
              and added_webcam.locator("input").is_checked(), "rows=%d" % added_webcam.count())
        page.locator("#sce-presets .sce-plugin-row", has_text="Grbl").locator("input").uncheck()
        page.locator("#sce-presets .sce-plugin-row", has_text="Webcam (ustreamer)").locator("input").uncheck()
        page.locator("#sce-presets .modal-footer .btn-primary").click()
        wait_hidden("#sce-presets")
        save_settings()

        # Phase E: an action control; its command takes the Run role, and the role list is just Run
        open_settings()   # the settings pane closes on each successful save
        page.get_by_role("button", name="Add control").click()
        wait_visible("#sce-device-editor")
        page.select_option("#sce-device-type", value="action")
        page.fill("#sce-device-name", "Upkeep")
        modal_done("#sce-device-editor")
        action_type = page.evaluate("""() => {
            const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
            const d = ko.toJS(vm.devices()).find(x => x.id === 'upkeep');
            return d ? d.type : null;
        }""")
        check("an action control is added with type action", action_type == "action", "type=%r" % action_type)

        edit_command("Back up OctoPrint now", device="Upkeep")
        roles = page.evaluate("() => [...document.querySelectorAll('#sce-editor .sce-role option')].map(o => o.value)")
        check("an action's role list is just Run", roles == ["", "run"], "roles=%s" % roles)
        page.select_option("#sce-editor .sce-role", value="run")
        page.wait_for_timeout(200)
        check("Done enables once the command has the Run role",
              not page.locator("#sce-editor .modal-footer .btn-primary").is_disabled())
        modal_done("#sce-editor")
        upkeep = page.locator("#settings_plugin_systemcommandeditor .sce-control", has_text="Upkeep")
        check("the Upkeep control's row holds the command's run button, and the command has no row of its own",
              upkeep.locator("button[data-action='backup_now'][title='Back up OctoPrint now']").count() == 1 and
              command_row("Back up OctoPrint now").count() == 0,
              "control buttons=%s" % upkeep.locator("button[data-action]").count())

        # Phase F: Duplicate copies the saved command or control under the first free "Copy of" name
        state_js = """() => {
            const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
            return {entries: ko.toJS(vm.entries()), devices: ko.toJS(vm.devices())};
        }"""
        edit_command("Back up OctoPrint now")
        page.locator("#sce-editor .modal-footer button:has-text('Duplicate')").click()
        wait_hidden("#sce-editor")
        edit_command("Back up OctoPrint now")
        page.locator("#sce-editor .modal-footer button:has-text('Duplicate')").click()
        wait_hidden("#sce-editor")
        st = page.evaluate(state_js)
        names = [e.get("name") for e in st["entries"]]
        at = names.index("Back up OctoPrint now") if "Back up OctoPrint now" in names else -1
        copies = [e for e in st["entries"] if (e.get("name") or "").startswith("Copy")]
        # the command is a run member of Upkeep, so its copies keep the control and the run role, and drop the preset
        check("a run command's copy is named Copy of, then Copy 2 of, sits after the original, keeps its control and role, and drops the preset",
              at >= 0 and names[at + 1:at + 3] == ["Copy 2 of Back up OctoPrint now", "Copy of Back up OctoPrint now"]
              and sorted(e.get("action") for e in copies) == ["copy_2_of_back_up_octoprint_now", "copy_of_back_up_octoprint_now"]
              and all(e.get("group") == "upkeep" and e.get("role") == "run" and not e.get("preset") for e in copies),
              json.dumps({"after": names[at + 1:at + 3], "copies": copies}))
        # a plain command has no control: its copy drops group, role and value, the other half of the rule
        plain = page.evaluate("""() => { const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
            const e = vm.entries().find(x => x.action !== 'divider' && !x.group && !x.device && x.command); return e ? e.name : null; }""")
        if plain is not None:
            edit_command(plain)
            page.locator("#sce-editor .modal-footer button:has-text('Duplicate')").click()
            wait_hidden("#sce-editor")
            st = page.evaluate(state_js)
            plain_copies = [e for e in st["entries"] if (e.get("name") or "").startswith("Copy") and (e.get("name") or "").endswith(" of " + plain)]
            check("a plain command's copy drops group, role and value",
                  len(plain_copies) == 1 and not any(plain_copies[0].get(k) for k in ("group", "role", "value", "preset")),
                  json.dumps(plain_copies))
        else:
            check("a plain command is listed for the copy check", False, "no plain command in the list")
        open_cpu = """() => {
            const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
            vm.editDevice(vm.devices().find((d) => d.id === 'cpu'));
        }"""
        page.evaluate(open_cpu)
        wait_visible("#sce-device-editor")
        modal_done("#sce-device-editor")
        st = page.evaluate(state_js)
        check("editing a preset's control keeps its marker",
              [d.get("preset") for d in st["devices"] if d.get("id") == "cpu"] == ["cpu"], json.dumps(st["devices"]))
        page.evaluate(open_cpu)
        wait_visible("#sce-device-editor")
        page.locator("#sce-device-editor .modal-footer button:has-text('Duplicate')").click()
        wait_hidden("#sce-device-editor")
        st = page.evaluate(state_js)
        copy = [d for d in st["devices"] if d.get("name") == "Copy of CPU temperature"]
        acts = [e.get("device") for e in st["entries"]]
        disk_at = acts.index("cpu") if "cpu" in acts else -1
        check("a control copy is the control alone, named Copy of, keyed from its name, with no marker; a readout copy is placed after the original",
              len(copy) == 1 and copy[0].get("id") == "copy_of_cpu_temperature" and not copy[0].get("preset")
              and copy[0].get("type") == "readout" and disk_at >= 0 and acts[disk_at + 1] == "copy_of_cpu_temperature",
              json.dumps({"copy": copy, "placements": acts}))
        page.get_by_role("button", name="Add command").click()
        wait_visible("#sce-editor")
        check("a new command offers no Duplicate", page.locator("#sce-editor .modal-footer button:has-text('Duplicate')").count() == 0)
        page.locator("#sce-editor .modal-footer .btn:has-text('Cancel')").click()
        wait_hidden("#sce-editor")

        # Phase S: a command's control condition. A control with a plugin read lists its words as checkboxes, a control
        # with a shell status gets a text box, both save when_control, Done waits for a picked state, and a new control
        # clears the condition.
        plugin_saved = state["current"].setdefault("plugins", {}).setdefault("systemcommandeditor", {})
        plugin_saved.setdefault("devices", []).append(dict(GRBL_DEVICE, read=dict(GRBL_DEVICE["read"])))
        plugin_saved["devices"].append(dict(SPINDLE_DEVICE, read=dict(SPINDLE_DEVICE["read"])))
        page.reload(wait_until="domcontentloaded")
        page.wait_for_function("typeof ko !== 'undefined' && document.querySelector('#navbar_show_settings') !== null",
                               timeout=20000)
        open_settings()
        page.get_by_role("button", name="Add control").click()
        wait_visible("#sce-device-editor")
        page.select_option("#sce-device-type", label="Action")
        page.fill("#sce-device-name", "Heater")
        page.fill("#sce-device-status", "echo heat")
        modal_done("#sce-device-editor")

        page.get_by_role("button", name="Add command").click()
        wait_visible("#sce-editor")
        page.fill("#sce-editor-name", "Grbl unlock")
        page.fill("#sce-editor-command", "echo unlock")
        page.select_option("#sce-editor-device", label="Grbl")
        page.select_option("#sce-editor .sce-role", value="run")
        page.check("#sce-editor label:has-text('Limit to Grbl states') input")
        wait_visible("#sce-editor .sce-state-picks")
        boxes = page.locator("#sce-editor .sce-state-picks label").count()
        check("a control with a plugin read lists its words as one checkbox each",
              boxes == len(GRBL_WORDS) and page.locator("#sce-editor input[data-bind='textInput: control.typed']").count() == 0,
              "boxes=%s" % boxes)
        page.check("#sce-editor .sce-state-picks label:has-text('Alarm') input")
        modal_done("#sce-editor")
        body = save_settings() or {}
        unlock = [a for a in ((body.get("system") or {}).get("actions") or [])
                  if isinstance(a, dict) and a.get("name") == "Grbl unlock"]
        check("ticking Alarm with Only when saves when_control with only Alarm, disabled",
              len(unlock) == 1 and unlock[0].get("when_control") == {"mode": "only", "states": ["Alarm"], "effect": "disable"},
              json.dumps(unlock))
        check("the states call asked the plugin read for its words",
              any("read" in c and c["read"].get("plugin") == "bettergrblsupport" for c in state_calls),
              json.dumps(state_calls))

        # the save closed the settings dialog; reopen it, as the earlier phases do, before editing the saved command
        open_settings()
        edit_command("Grbl unlock")
        page.select_option("#sce-editor-device", label="Heater")
        page.wait_for_timeout(300)
        cleared = not page.is_checked("#sce-editor label:has-text('Limit to Heater states') input")
        check("changing the control clears the control condition", cleared)
        page.locator("#sce-editor .modal-footer .btn:has-text('Cancel')").click()
        wait_hidden("#sce-editor")

        page.get_by_role("button", name="Add command").click()
        wait_visible("#sce-editor")
        page.fill("#sce-editor-name", "Heat on")
        page.fill("#sce-editor-command", "echo on")
        page.select_option("#sce-editor-device", label="Heater")
        page.select_option("#sce-editor .sce-role", value="run")
        page.check("#sce-editor label:has-text('Limit to Heater states') input")
        wait_visible("#sce-editor input[data-bind='textInput: control.typed']")
        page.wait_for_timeout(200)
        empty_error = page.locator("#sce-editor .help-block:visible", has_text="Pick at least one state.").count() == 1
        empty_disabled = page.locator("#sce-editor .modal-footer .btn-primary").is_disabled()
        check("enabled with nothing picked shows the error and disables Done", empty_error and empty_disabled,
              "error=%s disabled=%s" % (empty_error, empty_disabled))
        page.fill("#sce-editor input[data-bind='textInput: control.typed']", "Idle, Run")
        page.wait_for_timeout(200)
        modal_done("#sce-editor")
        body = save_settings() or {}
        heat = [a for a in ((body.get("system") or {}).get("actions") or [])
                if isinstance(a, dict) and a.get("name") == "Heat on"]
        check("a shell status control takes free words: Idle, Run saves states Idle and Run",
              len(heat) == 1 and heat[0].get("when_control") == {"mode": "only", "states": ["Idle", "Run"], "effect": "disable"},
              json.dumps(heat))
        check("a shell status asks the states call for its status line",
              any("status" in c and c["status"] == "echo heat" for c in state_calls), json.dumps(state_calls))

        # Phase C: a built-in command never offers the control condition, even on a control that has a read; with no
        # block offered there is nothing to tick, so the offer is the whole check
        open_settings()
        button = core_row("reboot")
        check("the built-in reboot command is listed for the check", button is not None, "actions=%s" % core_actions())
        if button is not None:
            button.click()
            wait_visible("#sce-editor")
            page.select_option("#sce-editor-device", label="Spindle")
            page.select_option("#sce-editor .sce-role", value="run")
            page.wait_for_timeout(300)
            offered = page.locator("#sce-editor label:has-text('Limit to Spindle states')").count()
            check("a built-in command offers no control condition block", offered == 0, "offered=%s" % offered)
            modal_done("#sce-editor")

        # Phase E: the MQTT presets. The picker offers the readout and the switch while the mqtt plugin is installed; the
        # switch's state topic is editable on its control, and its On command edits its topic and payload
        MQTT_INSTALLED["on"] = True
        open_settings()
        page.get_by_role("button", name="Add from presets").click()
        wait_visible("#sce-presets .sce-plugin-row")
        mqtt_readout_row = page.locator("#sce-presets .sce-plugin-row", has_text="MQTT readout")
        mqtt_switch_row = page.locator("#sce-presets .sce-plugin-row", has_text="MQTT switch")
        check("the presets picker offers an MQTT group with MQTT readout and MQTT switch",
              mqtt_readout_row.count() == 1 and mqtt_switch_row.count() == 1,
              "readout=%d switch=%d" % (mqtt_readout_row.count(), mqtt_switch_row.count()))
        mqtt_switch_row.locator("input").check()
        mqtt_readout_row.locator("input").check()
        page.locator("#sce-presets .modal-footer .btn-primary").click()
        wait_hidden("#sce-presets")
        MQTT_INSTALLED["on"] = False
        body = save_settings() or {}
        # a readout added from a plugin preset keeps the preset's format and gets one place under Plugin devices
        saved_devices = ((body.get("plugins") or {}).get("systemcommandeditor") or {}).get("devices") or []
        saved_actions = (body.get("system") or {}).get("actions") or []
        readout_device = next((d for d in saved_devices if d.get("preset") == "mqtt:readout"), None)
        check("a readout added from a plugin preset keeps the preset's format",
              readout_device is not None and readout_device.get("format") == "{value:.1f} units",
              json.dumps(readout_device))
        readout_places = [i for i, a in enumerate(saved_actions)
                          if readout_device and a.get("device") == readout_device["id"]]
        heading = next((a.get("name") for a in reversed(saved_actions[:readout_places[0]])
                        if a.get("action") == "divider"), None) if readout_places else None
        check("a readout added from a plugin preset gets one place under Plugin devices",
              len(readout_places) == 1 and heading == "Plugin devices",
              "places=%s heading=%r" % (readout_places, heading))
        mqtt_device = next((d for d in ((body.get("plugins") or {}).get("systemcommandeditor") or {}).get("devices") or []
                            if d.get("preset") == "mqtt:switch"), None)
        check("adding the MQTT switch saves it with its state topic", mqtt_device is not None
              and mqtt_device.get("read") == {"mqtt": "home/switch/state"}, json.dumps(mqtt_device))

        open_settings()
        page.locator("#settings_plugin_systemcommandeditor .sce-device-row", has_text="MQTT switch").locator(
            'button[title="Edit"]').click()
        wait_visible("#sce-device-editor")
        topic_before = page.locator("#sce-device-mqtt-state").input_value()
        topic_editable = page.locator("#sce-device-mqtt-state").is_editable()
        check("the MQTT switch control shows its state topic in an editable input",
              topic_before == "home/switch/state" and topic_editable, "topic=%r editable=%s" % (topic_before, topic_editable))
        read_line_hidden = not visible("#sce-device-editor .sce-read-line")
        check("the MQTT switch control hides the read-only Reads line",
              read_line_hidden, "read line visible=%s" % (not read_line_hidden))
        page.fill("#sce-device-mqtt-state", "home/plug/state")
        modal_done("#sce-device-editor")
        body = save_settings() or {}
        mqtt_device = next((d for d in ((body.get("plugins") or {}).get("systemcommandeditor") or {}).get("devices") or []
                            if d.get("preset") == "mqtt:switch"), None)
        check("saving the MQTT control stores read mqtt with the new state topic",
              mqtt_device is not None and mqtt_device.get("read") == {"mqtt": "home/plug/state"}, json.dumps(mqtt_device))

        open_settings()
        on_action = page.evaluate("""() => { const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
            const e = vm.entries().find(x => x.preset === 'mqtt:switch' && x.role === 'on'); return e ? e.action : null; }""")
        on_button = page.locator("#settings_plugin_systemcommandeditor button[data-action='%s']" % on_action).first
        on_button.click()
        wait_visible("#sce-editor")
        topic_on = page.locator("#sce-editor-mqtt-topic").input_value()
        payload_on = page.locator("#sce-editor-mqtt-payload").input_value()
        check("the MQTT On command shows its topic and payload",
              topic_on == "home/switch/set" and payload_on == "ON", "topic=%r payload=%r" % (topic_on, payload_on))
        run_line_hidden = not visible("#sce-editor .sce-run-line")
        check("the MQTT On command dialog hides the read-only Runs line",
              run_line_hidden, "run line visible=%s" % (not run_line_hidden))
        page.fill("#sce-editor-mqtt-payload", "1")
        modal_done("#sce-editor")
        body = save_settings() or {}
        on_entry = next((a for a in (body.get("system") or {}).get("actions") or []
                         if isinstance(a, dict) and a.get("preset") == "mqtt:switch" and a.get("role") == "on"), {})
        check("saving the MQTT On command stores the new payload and keeps its topic",
              (on_entry.get("run") or {}).get("args") == {"topic": "home/switch/set", "payload": "1", "retained": False},
              json.dumps(on_entry))
        check("a switch added from the picker keeps its preset's green On and red Off icon colors",
              on_entry.get("icon_color") == "#00c800" and next(
                  (a for a in (body.get("system") or {}).get("actions") or []
                   if isinstance(a, dict) and a.get("preset") == "mqtt:switch" and a.get("role") == "off"),
                  {}).get("icon_color") == "#c80000", json.dumps(on_entry))

        list_ops_checks()
        format_checks()
        source_checks()
        open_checks()
        empty_format_checks()
        for group in (values_checks, reading_checks, reading_more_checks, match_checks, kind_checks, live_interval_checks):
            try:
                group()
            except Exception as err:
                # a group that raises is one failing check; the groups after it still run
                check("%s ran to its end" % group.__name__, False, str(err).splitlines()[0][:160])
                # leave the page as the next group expects it: no editor open, the settings tab shown
                try:
                    page.evaluate("() => { $('#sce-device-editor').modal('hide'); }")
                    page.wait_for_timeout(400)
                    open_settings()
                except Exception:
                    pass

        browser.close()
    print("elapsed: %.1f s" % (time.time() - started), flush=True)


def reading_answer(body):
    """The server's answer to a reading call: the output as the control's read says, or as the call gives it, the state
    as its Format shows that text, and the error a control named Reads error gives."""
    device = body.get("device") or {}
    name = device.get("name")
    if "output" in body:
        text, exit_code = body.get("output") or "", body.get("exit")
    else:
        if name == "Reads error":
            return {"state": None, "output": "", "exit": None, "error": "bad read"}
        text, exit_code = READING_TEXT.get(name, ""), READING_EXIT.get(name, 0)
    if "choices" in body:
        # a choice read: the output when it is one of the choices, else unknown
        state = text if text in (body.get("choices") or []) else "unknown"
        return {"state": state, "output": text[:200], "exit": exit_code, "error": None}
    if device.get("type") == "switch":
        # a switch: the On pattern, then the Off pattern, searched in the output; with both empty, exit 0 is on
        on_pattern = (device.get("on_pattern") or "").strip()
        off_pattern = (device.get("off_pattern") or "").strip()
        if not on_pattern and not off_pattern:
            state = "on" if exit_code == 0 else "off"
        elif on_pattern and re.search(on_pattern, text):
            state = "on"
        elif off_pattern and re.search(off_pattern, text):
            state = "off"
        else:
            state = "unknown"
        return {"state": state, "output": text[:200], "exit": exit_code, "error": None}
    fmt = device.get("format") or ""
    state = fmt.replace("{value}", text) if fmt else text
    return {"state": state, "output": text[:200], "exit": exit_code, "error": None}


def release_reading():
    """Answers the oldest held reading call with the answer it was given when it was made."""
    route, answer = held_readings.pop(0)
    route.fulfill(status=200, content_type="application/json", body=answer)


def reads_now():
    return page.locator("#sce-device-editor .sce-reads-now-text").inner_text()


def shows_as():
    return page.locator("#sce-device-editor .sce-format-shows .sce-shows-as-state").inner_text()


def reading_checks():
    """The Reads now block and when the editor reads a control: a shell status command only on Test, a plugin read and
    an MQTT topic on open and on the refresh, an MQTT box on its blur, the answers that are held, and Printer values
    never. Each count is the reading calls made in the window the check names."""
    open_settings()
    OFFERS["mqtt"] = True
    mark = len(reading_calls)
    new_control("Reads status", "readout")
    page.fill("#sce-device-status", "echo 42")
    page.fill("#sce-device-format", "{value} C")
    page.wait_for_timeout(4000)
    check("a shell status control makes no reading call on open, while typing a command and a Format, over 4 seconds",
          len(reading_calls) == mark, "calls=%d" % (len(reading_calls) - mark))
    mark = len(reading_calls)
    page.click("#sce-device-test")
    page.wait_for_timeout(500)
    calls = reading_calls[mark:]
    check("Test on a shell status control makes exactly one reading call, with the device as typed and no output",
          len(calls) == 1 and "output" not in calls[0] and calls[0]["device"].get("status") == "echo 42"
          and calls[0]["device"].get("format") == "{value} C", json.dumps(calls))
    check("Reads now shows the output and Shows as the state", reads_now() == "42" and shows_as() == "42 C",
          "reads=%r shows=%r" % (reads_now(), shows_as()))
    mark = len(reading_calls)
    page.fill("#sce-device-format", "{value} F")
    page.wait_for_timeout(700)
    calls = reading_calls[mark:]
    check("a Format change after an answer makes exactly one reading call, carrying its output and exit",
          len(calls) == 1 and calls[0].get("output") == "42" and calls[0].get("exit") == 0, json.dumps(calls))
    check("Shows as follows the new Format", shows_as() == "42 F", shows_as())
    mark = len(reading_calls)
    page.fill("#sce-device-status", "echo 43")
    page.wait_for_timeout(1500)
    check("a change to the status command shows Not read yet and makes no call",
          reads_now() == "Not read yet" and len(reading_calls) == mark, reads_now())
    cancel_editor()

    new_control("Reads long", "readout")
    page.fill("#sce-device-status", "echo long")
    page.wait_for_timeout(300)
    mark = len(reading_calls)
    page.click("#sce-device-test")
    page.wait_for_timeout(500)
    page.fill("#sce-device-format", "{value}!")
    page.wait_for_timeout(1000)
    check("a kept output of 200 characters is not evaluated again: a Format change shows Not read yet, no call",
          reads_now() == "Not read yet" and len(reading_calls) == mark + 1,
          "calls=%d reads=%r" % (len(reading_calls) - mark, reads_now()))
    page.fill("#sce-device-status", "")
    page.wait_for_timeout(200)
    check("Test is disabled with an empty status command", page.is_disabled("#sce-device-test"))
    cancel_editor()

    # a plugin read: one on open, one after quick changes, one per refresh while the tick is on
    mark = len(reading_calls)
    show_editor({"id": "reads_plugin", "type": "readout", "name": "Reads plugin",
                 "read": {"plugin": "probe", "helper": "probe_read"}})
    page.wait_for_timeout(400)
    check("a plugin read makes exactly one reading call on open", len(reading_calls) - mark == 1,
          "calls=%d" % (len(reading_calls) - mark))
    mark = len(reading_calls)
    page.fill("#sce-device-format", "{value}a")
    page.fill("#sce-device-format", "{value}ab")
    page.select_option("#sce-device-type", "action")
    page.select_option("#sce-device-type", "readout")
    page.click("label[for='sce-device-live']")
    page.click("label[for='sce-device-live']")
    page.wait_for_timeout(800)
    check("a plugin read makes exactly one reading call about 300 ms after several quick changes",
          len(reading_calls) - mark == 1, "calls=%d" % (len(reading_calls) - mark))
    mark = len(reading_calls)
    page.wait_for_timeout(7000)
    delta = len(reading_calls) - mark
    check("with the tick on, a plugin read is read again about every 3 seconds (2 or 3 in 7 seconds)",
          2 <= delta <= 3, "calls=%d" % delta)
    cancel_editor()

    mark = len(reading_calls)
    show_editor({"id": "reads_plugin_off", "type": "readout", "name": "Reads plugin off",
                 "read": {"plugin": "probe", "helper": "probe_read", "live": False}})
    page.wait_for_timeout(400)
    on_open = len(reading_calls) - mark
    mark = len(reading_calls)
    page.fill("#sce-device-format", "{value}x")
    page.wait_for_timeout(600)
    after_change = len(reading_calls) - mark
    mark = len(reading_calls)
    page.wait_for_timeout(4000)
    idle = len(reading_calls) - mark
    check("with the tick off, a plugin read makes one call on open, one after a change, and none over 4 seconds",
          on_open == 1 and after_change == 1 and idle == 0, "open=%d change=%d idle=%d" % (on_open, after_change, idle))
    cancel_editor()

    # an MQTT topic: on open, on the blur of its box, never while typing; an empty answer is read once more a second on
    mark = len(reading_calls)
    show_editor({"id": "reads_mqtt", "type": "readout", "name": "Reads mqtt", "read": {"mqtt": "home/probe/state"}})
    page.wait_for_timeout(400)
    check("an MQTT topic makes exactly one reading call on open", len(reading_calls) - mark == 1,
          "calls=%d" % (len(reading_calls) - mark))
    cancel_editor()

    mark = len(reading_calls)
    show_editor({"id": "reads_mqtt_none", "type": "readout", "name": "Reads mqtt", "read": {"mqtt": ""}})
    page.wait_for_timeout(400)
    check("an MQTT control with an empty topic makes no reading call on open",
          len(reading_calls) == mark, "calls=%d" % (len(reading_calls) - mark))
    mark = len(reading_calls)
    page.type("#sce-device-mqtt-state", "/x/y", delay=40)
    page.wait_for_timeout(4000)
    check("typing a topic, and waiting 4 seconds with focus in the box, makes no reading call",
          len(reading_calls) == mark, "calls=%d" % (len(reading_calls) - mark))
    page.click("#sce-device-name")
    page.wait_for_timeout(500)
    calls = reading_calls[mark:]
    check("the topic box losing focus makes exactly one reading call, carrying the topic as typed",
          len(calls) == 1 and calls[0]["device"].get("read", {}).get("mqtt") == "/x/y", json.dumps(calls))
    cancel_editor()

    mark = len(reading_calls)
    show_editor({"id": "reads_mqtt_blur", "type": "readout", "name": "Reads mqtt", "read": {"mqtt": ""}})
    page.wait_for_timeout(400)
    page.click("#sce-device-mqtt-state")
    page.click("#sce-device-name")
    page.wait_for_timeout(500)
    check("the topic box losing focus while empty makes no reading call", len(reading_calls) == mark,
          "calls=%d" % (len(reading_calls) - mark))
    cancel_editor()

    mark = len(reading_calls)
    show_editor({"id": "reads_mqtt_field", "type": "readout", "name": "Reads mqtt", "read": {"mqtt": "home/probe/state"}})
    page.wait_for_timeout(400)
    mark = len(reading_calls)
    page.fill("#sce-device-mqtt-field", "temp")
    page.wait_for_timeout(300)
    page.click("#sce-device-name")
    page.wait_for_timeout(500)
    calls = reading_calls[mark:]
    check("the JSON field box losing focus makes exactly one reading call, carrying the field as typed",
          len(calls) == 1 and calls[0]["device"].get("read", {}).get("field") == "temp", json.dumps(calls))
    cancel_editor()

    mark = len(reading_calls)
    show_editor({"id": "reads_mqtt_empty", "type": "readout", "name": "Reads mqtt empty",
                 "read": {"mqtt": "home/probe/state", "live": False}})
    page.wait_for_timeout(400)
    first = len(reading_calls) - mark
    page.wait_for_timeout(1500)
    again = len(reading_calls) - mark
    page.wait_for_timeout(1500)
    check("an empty answer is read once more about a second later, and an empty answer to that is not read again",
          first == 1 and again == 2 and len(reading_calls) - mark == 2, "first=%d again=%d end=%d"
          % (first, again, len(reading_calls) - mark))
    cancel_editor()

    show_editor({"id": "reads_mqtt_cancel", "type": "readout", "name": "Reads mqtt empty", "read": {"mqtt": "home/probe/state"}})
    page.wait_for_timeout(400)
    mark = len(reading_calls)
    page.type("#sce-device-mqtt-state", "2", delay=40)
    page.wait_for_timeout(1500)
    check("typing into the topic within the second cancels the reread: no further call", len(reading_calls) == mark,
          "calls=%d" % (len(reading_calls) - mark))
    cancel_editor()

    show_editor({"id": "reads_mqtt_live", "type": "readout", "name": "Reads mqtt", "read": {"mqtt": "home/probe/state"}})
    page.wait_for_timeout(400)
    mark = len(reading_calls)
    page.wait_for_timeout(7000)
    delta = len(reading_calls) - mark
    check("with the tick on, an MQTT topic is read again about every 3 seconds (2 or 3 in 7 seconds)",
          2 <= delta <= 3, "calls=%d" % delta)
    cancel_editor()
    mark = len(reading_calls)
    page.wait_for_timeout(4000)
    check("after the editor closes, no reading call is made over 4 seconds", len(reading_calls) == mark,
          "calls=%d" % (len(reading_calls) - mark))

    # Printer values never reads a control
    mark = len(reading_calls)
    show_editor({"id": "reads_values", "type": "readout", "name": "Reads values", "read": {"printer": "values"},
                 "format": "{state}"})
    page.wait_for_timeout(600)
    page.fill("#sce-device-format", "{state} x")
    page.wait_for_timeout(1000)
    check("a Printer values control makes no reading call", len(reading_calls) == mark,
          "calls=%d" % (len(reading_calls) - mark))
    cancel_editor()

    # held answers: a late one does not overwrite a newer one, and does not show on another control
    READING_HOLD["Reads hold"] = 1
    new_control("Reads hold", "readout")
    page.fill("#sce-device-status", "echo h")
    page.click("#sce-device-test")
    page.wait_for_timeout(300)
    READING_TEXT["Reads hold"] = "new"
    page.click("#sce-device-test")
    page.wait_for_timeout(400)
    release_reading()
    page.wait_for_timeout(300)
    check("a held answer released after a newer answer does not overwrite it", reads_now() == "new", reads_now())
    cancel_editor()

    READING_TEXT["Reads hold"] = "old"
    READING_HOLD["Reads hold"] = 1
    new_control("Reads hold", "readout")
    page.fill("#sce-device-status", "echo h")
    page.click("#sce-device-test")
    page.wait_for_timeout(300)
    cancel_editor()
    show_editor({"id": "reads_plugin_b", "type": "readout", "name": "Reads plugin",
                 "read": {"plugin": "probe", "helper": "probe_read"}})
    page.wait_for_timeout(400)
    release_reading()
    page.wait_for_timeout(300)
    check("a held answer released after the editor opened on another control does not show there",
          reads_now() == "on", reads_now())
    cancel_editor()

    new_control("Reads error", "readout")
    page.fill("#sce-device-status", "echo e")
    page.click("#sce-device-test")
    page.wait_for_timeout(400)
    check("an error answer shows in Reads now, marked as an error",
          reads_now() == "bad read" and page.is_visible("#sce-device-editor .sce-reads-now .sce-format-error"),
          reads_now())
    cancel_editor()

    # the {actual} and {target} help: only a printer temperature with no field
    show_editor({"id": "reads_temp", "type": "readout", "name": "Reads temp",
                 "read": {"printer": "temperature"}, "format": "{actual}"})
    page.wait_for_timeout(300)
    temp_help = "{actual} and {target}" in page.inner_text("#sce-device-editor")
    cancel_editor()
    show_editor({"id": "reads_temp_field", "type": "readout", "name": "Reads temp",
                 "read": {"printer": "temperature", "field": "actual"}, "format": "{value}"})
    page.wait_for_timeout(300)
    field_help = "{actual} and {target}" in page.inner_text("#sce-device-editor")
    cancel_editor()
    show_editor({"id": "reads_plugin_help", "type": "readout", "name": "Reads plugin",
                 "read": {"plugin": "probe", "helper": "probe_read"}, "format": "{value}"})
    page.wait_for_timeout(300)
    plugin_help = "{actual} and {target}" in page.inner_text("#sce-device-editor")
    cancel_editor()
    check("the {actual} and {target} help shows on a printer temperature with no field, and on no other control",
          temp_help and not field_help and not plugin_help, "temp=%s field=%s plugin=%s" % (temp_help, field_help, plugin_help))


WRAP_INTERVALS = """(() => { if (window.__sceTicks) return; window.__sceTicks = {};
    const si = window.setInterval, ci = window.clearInterval;
    window.setInterval = function (fn) { const id = si.apply(this, arguments);
        if (String(fn).indexOf("plan.tick") >= 0) window.__sceTicks[id] = true; return id; };
    window.clearInterval = function (id) { delete window.__sceTicks[id]; return ci.apply(this, arguments); };
})()"""


def reading_more_checks():
    """Each item the reading rework put under a check: a failed call, Shows as before any reading, the Test button,
    Printer values blocks, Source, Type, live and the pattern changes, the wait's timing, a spaces-only topic, and the
    refresh interval the editor leaves behind."""
    open_settings()
    OFFERS["mqtt"] = True
    new_control("Reads fail", "readout")
    page.fill("#sce-device-status", "echo f")
    page.click("#sce-device-test")
    page.wait_for_timeout(500)
    check("a reading call that fails shows its failure in Reads now, marked as an error",
          reads_now() != "Not read yet" and page.is_visible("#sce-device-editor .sce-reads-now .sce-format-error"),
          reads_now())
    cancel_editor()

    show_editor({"id": "reads_nothing", "type": "readout", "name": "Reads nothing", "status": "echo x"})
    page.wait_for_timeout(400)
    check("Shows as says nothing before any reading", shows_as() == "nothing", shows_as())
    cancel_editor()

    show_editor({"id": "reads_plugin_btn", "type": "readout", "name": "Reads plugin",
                 "read": {"plugin": "probe", "helper": "probe_read"}})
    page.wait_for_timeout(300)
    plugin_buttons = page.locator("#sce-device-test").count()
    cancel_editor()
    show_editor({"id": "reads_mqtt_btn", "type": "readout", "name": "Reads mqtt", "read": {"mqtt": "home/probe/state"}})
    page.wait_for_timeout(300)
    mqtt_buttons = page.locator("#sce-device-test").count()
    cancel_editor()
    check("a plugin read and an MQTT topic show no Test button", plugin_buttons == 0 and mqtt_buttons == 0,
          "plugin=%d mqtt=%d" % (plugin_buttons, mqtt_buttons))

    show_editor({"id": "reads_values2", "type": "readout", "name": "Reads values", "read": {"printer": "values"},
                 "format": "{state}"})
    page.wait_for_timeout(500)
    reads_blocks = page.locator("#sce-device-editor .sce-reads-now").count()
    shows_blocks = page.locator("#sce-device-editor .sce-format-shows").count()
    cancel_editor()
    check("a Printer values control shows no Reads now block and one Shows as block",
          reads_blocks == 0 and shows_blocks == 1, "reads=%d shows=%d" % (reads_blocks, shows_blocks))

    mark = len(reading_calls)
    show_editor({"id": "reads_spaces", "type": "readout", "name": "Reads mqtt", "read": {"mqtt": "   "}})
    page.wait_for_timeout(400)
    on_open = len(reading_calls) - mark
    cancel_editor()
    mark = len(reading_calls)
    show_editor({"id": "reads_spaces_blur", "type": "readout", "name": "Reads mqtt", "read": {"mqtt": ""}})
    page.wait_for_timeout(300)
    page.type("#sce-device-mqtt-state", "  ", delay=40)
    page.click("#sce-device-name")
    page.wait_for_timeout(500)
    on_blur = len(reading_calls) - mark
    cancel_editor()
    check("a topic of only spaces makes no reading call on open or on blur", on_open == 0 and on_blur == 0,
          "open=%d blur=%d" % (on_open, on_blur))

    show_editor({"id": "reads_wait", "type": "readout", "name": "Reads plugin",
                 "read": {"plugin": "probe", "helper": "probe_read", "live": False}})
    page.wait_for_timeout(400)
    base = len(reading_calls)
    for i in range(5):
        page.fill("#sce-device-format", "{value}%d" % i)
        if i < 4:
            page.wait_for_timeout(150)
    page.wait_for_timeout(250)
    before_last = len(reading_calls) - base
    page.wait_for_timeout(250)
    after_last = len(reading_calls) - base
    check("several changes 150 ms apart make one read, about 300 ms after the last change, not the first",
          before_last == 0 and after_last == 1, "at last+250=%d at last+500=%d" % (before_last, after_last))
    cancel_editor()

    show_editor({"id": "reads_src", "type": "readout", "name": "Reads plugin",
                 "read": {"plugin": "probe", "helper": "probe_read", "live": False}})
    page.wait_for_timeout(400)
    base = len(reading_calls)
    page.select_option("#sce-device-source", "values")
    page.wait_for_timeout(500)
    at_values = len(reading_calls) - base
    page.select_option("#sce-device-source", "other")
    page.wait_for_timeout(600)
    back = len(reading_calls) - base - at_values
    cancel_editor()
    check("a Source change on a plugin read makes one reading call about 300 ms later",
          at_values == 0 and back == 1, "to values=%d back=%d" % (at_values, back))

    show_editor({"id": "reads_typ", "type": "readout", "name": "Reads plugin",
                 "read": {"plugin": "probe", "helper": "probe_read", "live": False}})
    page.wait_for_timeout(400)
    base = len(reading_calls)
    page.select_option("#sce-device-type", "action")
    page.wait_for_timeout(600)
    typed = len(reading_calls) - base
    cancel_editor()
    check("a Type change on a plugin read makes one reading call about 300 ms later", typed == 1, "calls=%d" % typed)

    show_editor({"id": "reads_live", "type": "readout", "name": "Reads plugin",
                 "read": {"plugin": "probe", "helper": "probe_read", "live": False}})
    page.wait_for_timeout(400)
    base = len(reading_calls)
    page.check("#sce-device-live")
    page.wait_for_timeout(600)
    ticked = len(reading_calls) - base
    cancel_editor()
    check("a live-updates change on a plugin read makes one reading call about 300 ms later", ticked == 1,
          "calls=%d" % ticked)

    show_editor({"id": "reads_plugin_sw", "type": "switch", "name": "Reads plugin switch",
                 "read": {"plugin": "probe", "helper": "probe_read", "live": False},
                 "on_pattern": "^on$", "off_pattern": "^off$"})
    page.wait_for_timeout(400)
    base = len(reading_calls)
    page.fill("#sce-device-on", "^on$x")
    page.wait_for_timeout(600)
    on_calls = len(reading_calls) - base
    base = len(reading_calls)
    page.fill("#sce-device-off", "^off$x")
    page.wait_for_timeout(600)
    off_calls = len(reading_calls) - base
    cancel_editor()
    check("a plugin switch: an On pattern change makes one reading call about 300 ms later", on_calls == 1,
          "calls=%d" % on_calls)
    check("a plugin switch: an Off pattern change makes one reading call about 300 ms later", off_calls == 1,
          "calls=%d" % off_calls)

    new_control("Reads status switch", "switch")
    page.fill("#sce-device-status", "echo 42")
    page.click("#sce-device-test")
    page.wait_for_timeout(500)
    base = len(reading_calls)
    page.fill("#sce-device-on", "42")
    page.wait_for_timeout(600)
    calls = reading_calls[base:]
    check("a tested status switch: an On pattern change makes one call that carries the kept output",
          len(calls) == 1 and calls[0].get("output") == "42" and calls[0].get("exit") == 0, json.dumps(calls))
    base = len(reading_calls)
    page.fill("#sce-device-off", "nope")
    page.wait_for_timeout(600)
    calls = reading_calls[base:]
    check("a tested status switch: an Off pattern change makes one call that carries the kept output",
          len(calls) == 1 and calls[0].get("output") == "42" and calls[0].get("exit") == 0, json.dumps(calls))
    cancel_editor()

    # item 5: a re-read from an empty answer that is still pending when a second empty answer starts its own second
    # must not fire early; the second re-read comes about a second after the second empty answer
    mark = len(reading_calls)
    show_editor({"id": "reads_reread_pair", "type": "readout", "name": "Reads mqtt empty",
                 "read": {"mqtt": "home/probe/state", "live": False}})
    page.wait_for_timeout(500)
    page.fill("#sce-device-format", "{value}x")
    page.wait_for_timeout(1000)
    early = len(reading_calls) - mark
    page.wait_for_timeout(800)
    late = len(reading_calls) - mark
    cancel_editor()
    check("the second empty answer's re-read comes about a second after it, not after the first",
          early == 2 and late == 3, "at about 1.5 s=%d at about 2.3 s=%d" % (early, late))

    page.evaluate(WRAP_INTERVALS)
    show_editor({"id": "reads_tick", "type": "readout", "name": "Reads plugin",
                 "read": {"plugin": "probe", "helper": "probe_read"}})
    page.wait_for_timeout(300)
    live_open = page.evaluate("Object.keys(window.__sceTicks).length")
    cancel_editor()
    page.wait_for_timeout(300)
    live_closed = page.evaluate("Object.keys(window.__sceTicks).length")
    check("after the editor closes, no refresh interval stays live", live_open >= 1 and live_closed == 0,
          "open=%d closed=%d" % (live_open, live_closed))


def match_checks():
    """The Matches line of a switch, the Choice line and Reads now of a choice command, and the read lines' style. Each
    scenario is one step: a step that throws fails its own named check and the steps after it still run."""
    open_settings()
    OFFERS["mqtt"] = True
    probe_read = {"plugin": "probe", "helper": "probe_read", "live": False}
    page_errors = []
    page.on("pageerror", lambda error: page_errors.append(str(error)))
    shared = {}

    def text_of(selector):
        # a missing element reads as "", so a broken line fails its named check instead of raising
        found = page.locator(selector)
        return found.first.inner_text(timeout=2000) if found.count() else ""

    def style_of(selector, nth=0):
        return page.evaluate("""([sel, nth]) => { const el = document.querySelectorAll(sel)[nth];
            if (!el) return null;
            const label = el.querySelector('.sce-format-shows-label'), text = el.querySelector('.sce-shows-as-state');
            const cs = getComputedStyle(el);
            return {border: cs.borderLeftWidth, background: cs.backgroundColor,
                    label: label ? getComputedStyle(label).textTransform : null,
                    weight: text ? getComputedStyle(text).fontWeight : null,
                    color: text ? getComputedStyle(text).color : null}; }""", [selector, nth])

    def text_color(selector):
        return page.evaluate("""(sel) => { const el = document.querySelector(sel);
            return el ? getComputedStyle(el).color : null; }""", selector)

    def left_border(selector):
        return page.evaluate("""(sel) => { const el = document.querySelector(sel);
            return el ? getComputedStyle(el).borderLeftColor : null; }""", selector)

    def matches_text():
        return text_of("#sce-device-editor .sce-matches-text")

    def open_choice(group, value, role="choice"):
        page.evaluate(
            """(e) => { ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor')).editor.show(e); }""",
            {"action": "choice_probe", "name": "Choice cmd", "command": "echo x", "group": group, "role": role,
             "value": value})
        wait_visible("#sce-editor")

    def choice_line():
        return text_of("#sce-editor .sce-choice-match")

    def reads_text():
        return text_of("#sce-editor .sce-choice-reads-text")

    def close_choice():
        page.locator("#sce-editor .modal-footer .btn:has-text('Cancel')").click()
        wait_hidden("#sce-editor")

    def hide_dialogs():
        try:
            page.evaluate("() => { $('#sce-editor, #sce-device-editor').modal('hide'); }")
            page.wait_for_timeout(400)
        except Exception:
            pass

    def step(name, fn):
        try:
            fn()
        except Exception as err:
            check(name, False, "threw: " + str(err).splitlines()[0][:150])
            hide_dialogs()

    def first_call(mark):
        calls = reading_calls[mark:]
        return calls, (calls[0] if calls else {})

    def device_of(call):
        return call.get("device") or {}

    # --- the control editor: a switch's Matches line ---
    def switch_row(name, on_pat, off_pat, want):
        def run():
            show_editor({"id": "match_row", "type": "switch", "name": name, "read": probe_read,
                         "on_pattern": on_pat, "off_pattern": off_pat})
            page.wait_for_timeout(400)
            got = matches_text()
            cancel_editor()
            check("Matches of a switch reads %r for %s, %r and the output" % (want, name, on_pat), got == want,
                  repr(got))
        return run

    step("a switch whose On pattern matches its output shows On", switch_row("Matches sw", "on", "", "On"))
    step("a switch whose Off pattern matches its output shows Off", switch_row("Matches sw", "x", "on", "Off"))
    step("a switch with neither pattern matching shows the Unknown line",
         switch_row("Matches sw", "x", "y", "Neither: the menu shows Unknown"))
    step("a plugin read switch with both patterns empty reads On when it answers",
         switch_row("Matches sw", "", "", "No patterns: a read that answers without an error reads On"))
    step("a plugin read switch whose patterns are only spaces reads the same way",
         switch_row("Matches sw", "  ", " ", "No patterns: a read that answers without an error reads On"))
    step("a plugin read switch with both patterns empty that reads Off says so, with no exit code",
         switch_row("Matches exit", "", "", "No patterns: it reads Off"))

    def style_matches():
        show_editor({"id": "style_readout", "type": "readout", "name": "Reads plugin", "read": probe_read,
                     "format": "{value}"})
        page.wait_for_timeout(400)
        shown_as = style_of("#sce-device-editor .sce-format-shows")
        cancel_editor()
        show_editor({"id": "style_switch", "type": "switch", "name": "Matches sw", "read": probe_read,
                     "on_pattern": "on", "off_pattern": ""})
        page.wait_for_timeout(400)
        matches = style_of("#sce-device-editor .sce-format-shows")
        cancel_editor()
        check("the Matches line is styled like the Shows as strip beside the Format box",
              shown_as is not None and shown_as == matches, "shows_as=%s matches=%s" % (shown_as, matches))
        shared["strip"] = shown_as
    step("the Matches line is styled like the Shows as strip beside the Format box", style_matches)

    def switch_error():
        show_editor({"id": "match_error", "type": "switch", "name": "Reads error", "read": probe_read,
                     "on_pattern": "on", "off_pattern": ""})
        page.wait_for_timeout(400)
        err = page.locator("#sce-device-editor .sce-format-shows.sce-format-error .sce-matches-text")
        shown = text_of("#sce-device-editor .sce-format-shows.sce-format-error .sce-matches-text")
        colour = text_color("#sce-device-editor .sce-format-shows.sce-format-error .sce-shows-as-state")
        border = left_border("#sce-device-editor .sce-format-shows.sce-format-error")
        cancel_editor()
        check("an error answer shows in a switch's Matches, marked as an error, in the error colour with a red left border",
              err.count() == 1 and shown == "bad read" and colour == "rgb(200, 0, 0)" and border == "rgb(200, 0, 0)",
              "shown=%r colour=%s border=%s" % (shown, colour, border))
    step("an error answer shows in a switch's Matches, marked as an error", switch_error)

    def switch_pattern_change():
        show_editor({"id": "match_change", "type": "switch", "name": "Matches sw", "read": probe_read,
                     "on_pattern": "on", "off_pattern": ""})
        page.wait_for_timeout(400)
        base = len(reading_calls)
        page.fill("#sce-device-on", "onx")
        page.wait_for_timeout(250)
        before = len(reading_calls) - base
        page.wait_for_timeout(250)
        after = len(reading_calls) - base
        got = matches_text()
        cancel_editor()
        check("a switch's pattern change makes one reading call about 300 ms later, and Matches follows it",
              before == 0 and after == 1 and got == "Neither: the menu shows Unknown",
              "at +250=%d at +500=%d shows=%r" % (before, after, got))
    step("a switch's pattern change makes one reading call about 300 ms later", switch_pattern_change)

    def status_switch():
        new_control("Matches status sw", "switch")
        page.fill("#sce-device-status", "echo on")
        page.fill("#sce-device-on", "on")
        page.wait_for_timeout(400)
        mark = len(reading_calls)
        before_test = matches_text()
        check("a shell status switch shows Not read yet in Matches before Test, with no reading call",
              before_test == "Not read yet" and len(reading_calls) == mark, repr(before_test))
        page.click("#sce-device-test")
        page.wait_for_timeout(500)
        check("after Test a shell status switch's Matches follows the output", matches_text() == "On",
              matches_text())
        mark = len(reading_calls)
        page.fill("#sce-device-on", "onx")
        page.wait_for_timeout(600)
        calls, call = first_call(mark)
        check("a switch's pattern change after Test makes one call carrying the kept output, and Matches follows it",
              len(calls) == 1 and call.get("output") == "on" and call.get("exit") == 0
              and matches_text() == "Neither: the menu shows Unknown", json.dumps(calls))
        cancel_editor()
    step("a shell status switch shows Not read yet in Matches before Test", status_switch)

    def values_switch():
        show_editor({"id": "match_values", "type": "switch", "name": "Matches values", "read": {"printer": "values"},
                     "on_pattern": "on", "off_pattern": ""})
        page.wait_for_timeout(400)
        no_matches = page.locator("#sce-device-editor .sce-matches").count() + page.locator(
            "#sce-device-editor .sce-format-shows .sce-matches-text").count()
        cancel_editor()
        check("a switch on Printer values shows no Matches line", no_matches == 0, "count=%d" % no_matches)
    step("a switch on Printer values shows no Matches line", values_switch)

    # --- the command editor: the controls join the settings' list unsaved, then choice commands are opened on them ---
    def add_controls():
        page.evaluate(
            """(list) => { const vm = ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor'));
                list.forEach((d) => vm.devices.push(d)); }""",
            [{"id": "choice_plugin", "type": "selector", "name": "Choice plugin", "read": probe_read},
             {"id": "choice_plugin_b", "type": "selector", "name": "Choice plugin b", "read": probe_read},
             {"id": "choice_status", "type": "selector", "name": "Choice status", "status": "echo on"},
             {"id": "choice_error", "type": "selector", "name": "Reads error", "read": probe_read},
             {"id": "choice_status_empty", "type": "selector", "name": "Choice status empty", "status": ""},
             {"id": "choice_values", "type": "selector", "name": "Choice values", "read": {"printer": "values"}},
             {"id": "choice_mqtt", "type": "selector", "name": "Choice mqtt", "read": {"mqtt": ""}},
             {"id": "choice_mqtt_set", "type": "selector", "name": "Choice mqtt set", "read": {"mqtt": "home/x/state"}},
             {"id": "choice_live", "type": "selector", "name": "Choice live",
              "read": {"plugin": "probe", "helper": "probe_read"}},
             {"id": "choice_fail", "type": "selector", "name": "Reads fail", "read": probe_read}])
    step("the choice command editor's controls join the settings list", add_controls)

    def open_and_read():
        mark = len(reading_calls)
        open_choice("choice_plugin", "on")
        page.wait_for_timeout(400)
        calls, call = first_call(mark)
        check("a choice command on a plugin read makes exactly one reading call on open, carrying its value as its choice",
              len(calls) == 1 and call.get("choices") == ["on"] and device_of(call).get("name") == "Choice plugin",
              json.dumps(calls))
        check("Reads now of a choice command shows the reading", reads_text() == "on", repr(reads_text()))
        check("a value equal to the control's reading shows Matches this choice", choice_line() == "Matches this choice",
              choice_line())
        shared["choice_strip"] = style_of("#sce-editor .sce-format-shows", 0)
        shared["choice_line_strip"] = style_of("#sce-editor .sce-format-shows", 1)
        check("Reads now and the choice line are styled like the Shows as strip",
              shared.get("strip") is not None and shared["choice_strip"] == shared["strip"]
              and shared["choice_line_strip"] == shared["strip"],
              "strip=%s reads=%s choice=%s" % (shared.get("strip"), shared["choice_strip"],
                                               shared["choice_line_strip"]))
        mark = len(reading_calls)
        page.fill("#sce-editor-value", "off")
        page.wait_for_timeout(250)
        early = len(reading_calls) - mark
        page.wait_for_timeout(500)
        calls, call = first_call(mark)
        check("typing a value makes exactly one reading call about 300 ms later, carrying the new value as its choice",
              early == 0 and len(calls) == 1 and call.get("choices") == ["off"], "at +250=%d %s"
              % (early, json.dumps(calls)))
        check("a value that is not the control's reading shows Does not match",
              choice_line() == "Does not match: the control reads something else now", choice_line())
        page.fill("#sce-editor-value", "")
        page.wait_for_timeout(700)
        check("an empty value shows Type the value this choice reads as",
              choice_line() == "Type the value this choice reads as", choice_line())
        check("a plugin read choice command shows no Test button", page.locator("#sce-editor-test").count() == 0)
        close_choice()
    step("a choice command on a plugin read makes exactly one reading call on open", open_and_read)

    def live_off_open():
        open_choice("choice_plugin", "on")
        page.wait_for_timeout(400)
        mark = len(reading_calls)
        page.wait_for_timeout(7000)
        check("a choice command on a plugin read with live updates off is not read again while its editor is open",
              len(reading_calls) == mark, "calls=%d" % (len(reading_calls) - mark))
        close_choice()
    step("a choice command on a plugin read with live updates off is not read again while its editor is open",
         live_off_open)

    def status_choice():
        mark = len(reading_calls)
        open_choice("choice_status", "on")
        page.wait_for_timeout(400)
        check("a choice command on a shell status control makes no reading call on open",
              len(reading_calls) == mark, "calls=%d" % (len(reading_calls) - mark))
        check("opening a choice command clears Reads now to Not read yet, before any reading arrives",
              reads_text() == "Not read yet", repr(reads_text()))
        page.type("#sce-editor-value", "x", delay=40)
        page.wait_for_timeout(1200)
        check("a shell status choice command makes no reading call while its value is typed",
              len(reading_calls) == mark, "calls=%d" % (len(reading_calls) - mark))
        check("a shell status choice command shows a Test button, enabled with a status command",
              page.locator("#sce-editor-test").count() == 1 and page.is_enabled("#sce-editor-test"))
        page.fill("#sce-editor-value", "on")
        page.wait_for_timeout(300)
        mark = len(reading_calls)
        page.click("#sce-editor-test")
        page.wait_for_timeout(500)
        calls, call = first_call(mark)
        check("Test on a shell status choice command makes one reading call, carrying its choice and no output",
              len(calls) == 1 and "output" not in call and call.get("choices") == ["on"]
              and device_of(call).get("status") == "echo on", json.dumps(calls))
        check("after Test the choice line shows Matches this choice", choice_line() == "Matches this choice",
              choice_line())
        mark = len(reading_calls)
        page.fill("#sce-editor-value", "off")
        page.wait_for_timeout(700)
        calls, call = first_call(mark)
        check("a value change after Test makes one call carrying the kept output and the new choice",
              len(calls) == 1 and call.get("output") == "on" and call.get("exit") == 0
              and call.get("choices") == ["off"], json.dumps(calls))
        check("the value change after Test shows Does not match",
              choice_line() == "Does not match: the control reads something else now", choice_line())
        close_choice()
    step("a choice command on a shell status control makes no reading call on open", status_choice)

    def device_change():
        open_choice("choice_plugin", "on")
        page.wait_for_timeout(300)
        mark = len(reading_calls)
        page.select_option("#sce-editor-device", label="Choice plugin b")
        page.wait_for_timeout(400)
        calls, call = first_call(mark)
        check("changing the control of a choice command makes exactly one reading call, for the new control",
              len(calls) == 1 and device_of(call).get("name") == "Choice plugin b" and call.get("choices") == ["on"],
              json.dumps(calls))
        close_choice()
    step("changing the control of a choice command makes exactly one reading call, for the new control", device_change)

    def close_then_reopen():
        open_choice("choice_live", "on")
        page.wait_for_timeout(300)
        close_choice()
        mark = len(reading_calls)
        page.wait_for_timeout(4000)
        check("no reading call for a choice command is made over 4 seconds after its editor closes",
              len(reading_calls) == mark, "calls=%d" % (len(reading_calls) - mark))
        mark = len(reading_calls)
        open_choice("choice_live", "on")
        page.wait_for_timeout(400)
        check("reopening the same choice command after its editor closed makes exactly one reading call",
              len(reading_calls) - mark == 1, "calls=%d" % (len(reading_calls) - mark))
        close_choice()
    step("no reading call for a choice command is made over 4 seconds after its editor closes", close_then_reopen)

    def role_away():
        open_choice("choice_live", "on")
        page.wait_for_timeout(300)
        mark = len(reading_calls)
        page.select_option("#sce-editor .sce-role", value="")
        page.wait_for_timeout(4000)
        check("changing the role of a live choice command away from choice makes no reading call, now or over 4 seconds",
              len(reading_calls) == mark, "calls=%d" % (len(reading_calls) - mark))
        close_choice()
    step("changing the role of a live choice command away from choice makes no reading call", role_away)

    def role_to_choice():
        mark = len(reading_calls)
        open_choice("choice_plugin", "on", role="")
        page.wait_for_timeout(400)
        check("a command on a control without the choice role makes no reading call",
              len(reading_calls) == mark, "calls=%d" % (len(reading_calls) - mark))
        mark = len(reading_calls)
        page.select_option("#sce-editor .sce-role", value="choice")
        page.wait_for_timeout(400)
        calls, call = first_call(mark)
        check("choosing the choice role on a plugin read control makes exactly one reading call, carrying its value",
              len(calls) == 1 and call.get("choices") == ["on"], json.dumps(calls))
        close_choice()
    step("a command on a control without the choice role makes no reading call", role_to_choice)

    def values_choice():
        mark = len(reading_calls)
        open_choice("choice_values", "on")
        page.wait_for_timeout(400)
        check("a choice command on a Printer values control makes no reading call",
              len(reading_calls) == mark, "calls=%d" % (len(reading_calls) - mark))
        close_choice()
    step("a choice command on a Printer values control makes no reading call", values_choice)

    def mqtt_choice():
        mark = len(reading_calls)
        open_choice("choice_mqtt", "on")
        page.wait_for_timeout(400)
        check("a choice command on an MQTT control with an empty topic makes no reading call",
              len(reading_calls) == mark, "calls=%d" % (len(reading_calls) - mark))
        close_choice()
        mark = len(reading_calls)
        open_choice("choice_mqtt_set", "on")
        page.wait_for_timeout(400)
        first = len(reading_calls) - mark
        page.wait_for_timeout(1300)
        again = len(reading_calls) - mark
        check("a choice command on an MQTT topic reads it on open, and an empty answer is read once more a second later",
              first == 1 and again == 2, "first=%d again=%d" % (first, again))
        close_choice()
    step("a choice command on an MQTT topic reads it on open", mqtt_choice)

    def failing_choice():
        open_choice("choice_fail", "on")
        page.wait_for_timeout(500)
        shown = text_of("#sce-editor .sce-format-shows.sce-format-error .sce-choice-reads-text")
        check("a reading call that fails shows its failure under Reads now of a choice command, marked as an error",
              shown == "Could not read", repr(shown))
        close_choice()
    step("a reading call that fails shows its failure under Reads now", failing_choice)

    def status_empty():
        open_choice("choice_status_empty", "on")
        page.wait_for_timeout(300)
        btn = page.locator("#sce-editor-test")
        check("a shell status choice command with no status command has a Test button, disabled",
              btn.count() == 1 and btn.is_disabled(), "count=%d" % btn.count())
        close_choice()
    step("a shell status choice command with no status command has a Test button, disabled", status_empty)

    def trimmed_value():
        open_choice("choice_plugin", "on")
        page.wait_for_timeout(400)
        mark = len(reading_calls)
        page.fill("#sce-editor-value", " on ")
        page.wait_for_timeout(700)
        calls, call = first_call(mark)
        check("a value with spaces around it is read as its trimmed text, and matches the reading",
              len(calls) == 1 and call.get("choices") == ["on"] and choice_line() == "Matches this choice",
              json.dumps(calls))
        close_choice()
    step("a value with spaces around it is read as its trimmed text", trimmed_value)

    def live_tick():
        open_choice("choice_live", "on")
        page.wait_for_timeout(300)
        mark = len(reading_calls)
        page.wait_for_timeout(7000)
        delta = len(reading_calls) - mark
        check("with the tick on, a choice command's plugin read is read again about every 3 seconds (2 or 3 in 7 seconds)",
              2 <= delta <= 3, "calls=%d" % delta)
        close_choice()
    step("with the tick on, a choice command's plugin read is read again about every 3 seconds", live_tick)

    def role_less_after_choice():
        # the choice command before this one leaves the role choice, so a command opened with no role must not inherit it
        open_choice("choice_plugin_b", "on")
        page.wait_for_timeout(300)
        close_choice()
        mark = len(reading_calls)
        open_choice("choice_plugin", "on", role="")
        page.wait_for_timeout(400)
        check("a command with no role, opened right after a choice command, makes no reading call",
              len(reading_calls) == mark, "calls=%d" % (len(reading_calls) - mark))
        close_choice()
    step("a command with no role, opened right after a choice command, makes no reading call", role_less_after_choice)

    def no_group():
        mark = len(reading_calls)
        page.evaluate(
            """(e) => { ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor')).editor.show(e); }""",
            {"action": "nocontrol_probe", "name": "No control cmd", "command": "echo n", "role": "choice", "value": "on"})
        wait_visible("#sce-editor")
        page.wait_for_timeout(400)
        check("a choice role on a command not on a control makes no reading call",
              len(reading_calls) == mark, "calls=%d" % (len(reading_calls) - mark))
        close_choice()
    step("a choice role on a command not on a control makes no reading call", no_group)

    def error_choice():
        open_choice("choice_error", "on")
        page.wait_for_timeout(400)
        shown = text_of("#sce-editor .sce-format-shows.sce-format-error .sce-choice-reads-text")
        colour = text_color("#sce-editor .sce-format-shows.sce-format-error .sce-shows-as-state")
        border = left_border("#sce-editor .sce-format-shows.sce-format-error")
        check("an error answer shows under Reads now of a choice command, marked as an error, in the error colour with a red left border",
              shown == "bad read" and colour == "rgb(200, 0, 0)" and border == "rgb(200, 0, 0)",
              "shown=%r colour=%s border=%s" % (shown, colour, border))
        check("the choice line of an error answer is empty", choice_line() == "", repr(choice_line()))
        close_choice()
    step("an error answer shows under Reads now of a choice command, marked as an error", error_choice)

    def typing_key_by_key():
        open_choice("choice_plugin", "on")
        page.wait_for_timeout(300)
        page.fill("#sce-editor-value", "")
        page.wait_for_timeout(500)
        # each key's time in the page, so the gaps are the real ones, not the 80 ms asked for
        page.evaluate("""() => { window.__keyTimes = []; document.getElementById('sce-editor-value')
            .addEventListener('keydown', () => window.__keyTimes.push(Date.now())); }""")
        mark = len(reading_calls)
        for i, ch in enumerate("abcdefgh"):
            page.type("#sce-editor-value", ch, delay=0)
            if i < 7:
                page.wait_for_timeout(80)
        page.wait_for_timeout(500)
        keys = page.evaluate("() => window.__keyTimes")
        last_key = keys[-1] / 1000.0
        # a read is owed for each gap of 300 ms or more that falls before the last key
        owed = sum(1 for a, b in zip(keys[:-1], keys[1:]) if (b - a) >= 300)
        calls = reading_calls[mark:]
        times = reading_times[mark:]
        early = sum(1 for t in times if t < last_key)
        after = sum(1 for t in times if t >= last_key)
        check("typing a choice value key by key, 80 ms apart, makes one read, after the last key",
              len(keys) == 8 and early == owed and after == 1 and calls[-1].get("choices") == ["abcdefgh"],
              "keys=%d before the last key=%d owed=%d after=%d" % (len(keys), early, owed, after))
        close_choice()
    step("typing a choice value key by key, 80 ms apart, makes one read, after the last key", typing_key_by_key)

    def reread_not_early():
        open_choice("choice_mqtt_set", "on")
        page.wait_for_timeout(500)
        mark = len(reading_calls)
        page.fill("#sce-editor-value", "x")
        page.wait_for_timeout(900)
        early = len(reading_calls) - mark
        page.wait_for_timeout(700)
        later = len(reading_calls) - mark
        check("a reread after an empty answer waits 1 s after the latest empty answer, not after an older one",
              early == 1 and later == 2, "at +0.9 s=%d at +1.6 s=%d" % (early, later))
        close_choice()
    step("a reread after an empty answer waits 1 s after the latest empty answer", reread_not_early)

    def no_control_value():
        page.evaluate(
            """(e) => { ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor')).editor.show(e); }""",
            {"action": "nocontrol_value", "name": "No control value", "command": "echo v", "role": "choice",
             "value": ""})
        wait_visible("#sce-editor")
        page.wait_for_timeout(300)
        mark = len(reading_calls)
        errors = len(page_errors)
        # no control is in reach from the page, so the value box's set is made directly: a typed value on this command
        page.evaluate("() => { ko.dataFor(document.querySelector('#settings_plugin_systemcommandeditor')).editor.value('typed'); }")
        page.wait_for_timeout(700)
        check("typing a value on a choice command with no control makes no reading call and no page error",
              len(reading_calls) == mark and len(page_errors) == errors,
              "calls=%d errors=%s" % (len(reading_calls) - mark, page_errors[errors:]))
        close_choice()
    step("typing a value on a choice command with no control makes no reading call and no page error",
         no_control_value)

    hide_dialogs()



def main():
    run_probe()
    failed = results.count(False)
    print("RESULT: %d passed, %d failed, base %s" % (len(results) - failed, failed, BASE), flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
