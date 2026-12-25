# coding=utf-8
from __future__ import absolute_import

__author__ = "Shell M. Shrader, originally Marc Hannappel <salandora@gmail.com>"
__license__ = "GNU Affero General Public License http://www.gnu.org/licenses/agpl.html"

import copy
import io
import json
import math
import os
import socket
import sys
import threading
import time

import flask
import yaml

import octoprint.events
import octoprint.plugin
from octoprint.access.permissions import Permissions

from .adapters import (
    MqttCache,
    carried,
    command_block,
    condition_effect,
    is_builtin_read,
    is_builtin_run,
    is_run_spec,
    printer_values,
    read_builtin,
    read_outcome,
    run_builtin,
    run_call,
    run_with_timeout,
    state_word,
)
from .convert import (
    command_count,
    convert,
    link_devices,
    live_plug_reads,
    place_readouts,
    power_icons,
    printer_values_formats,
    progress_format,
    retained_publish,
    role_icons,
)
from .presets import (
    SYSTEM_SWITCHES,
    action_of,
    add_plugin_preset,
    detect,
    detect_maintenance,
    first_start_presets,
    harvest,
    heater_items,
    key_for,
    mark_presets,
    maintenance_actions,
    octoprint_presets,
    sample_devices,
    state_list,
    system_switches,
    webcam_presets,
)
from .status import DASH, check_devices, format_values, result_of, run_status, temp_token

# the printer values the editor lists first, in order, with the kind it shows each as
PRINTER_VALUE_KINDS = (
    ("state", "text"),
    ("progress", "number"),
    ("time_left", "text"),
    ("time_elapsed", "text"),
    ("file", "text"),
    ("z", "number"),
)

API_ENTRY_KEYS = (
    "name",
    "command",
    "url",
    "confirm",
    "async",
    "fresh_credentials",
    "ignore",
    "icon",
    "icon_color",
    "icon_invert",
    "group",
    "role",
    "value",
    "when",
    "when_control",
    "device",
    "run",
)

# the divider a sample readout's placement goes under on first start
STATUS_SECTION = "Status"

CORE_COMMAND_SETTINGS = {
    "shutdown": "systemShutdownCommand",
    "reboot": "systemRestartCommand",
    "restart": "serverRestartCommand",
    "restart_safe": "serverRestartCommand",
}


# On first start, OctoPrint's own System menu entries are grouped under the host and OctoPrint switches
SYSTEM_GROUPS = {
    action: (switch["id"], role) for switch in SYSTEM_SWITCHES for action, role in switch["members"].items()
}


def _value_row(name, kind, value):
    # one row of the editor's list: the name, its kind, its reading as text, and the insert that gives a format a field
    if kind == "text":
        insert = "{%s}" % name
    else:
        insert = "{%s:%s}" % (name, ".2f" if name == "z" else ".0f")
    return {"name": name, "kind": kind, "now": DASH if value is None else str(value), "insert": insert}


def printer_state(printer):
    # the printer's state as the menu names it; the first of these that holds wins. Paused is asked first:
    # OctoPrint 2.0 reports a paused job as printing too
    if printer.is_paused():
        return "paused"
    if printer.is_printing():
        return "printing"
    if printer.is_error():
        return "error"
    if printer.is_operational():
        return "ready"
    return "offline"


class SystemCommandEditorPlugin(
    octoprint.plugin.SettingsPlugin,
    octoprint.plugin.TemplatePlugin,
    octoprint.plugin.AssetPlugin,
    octoprint.plugin.SimpleApiPlugin,
    octoprint.plugin.StartupPlugin,
):
    # Commands live only in OctoPrint's own system.actions, which the settings dialog saves through the core
    # settings API. The plugin keeps no copy: versions before 2.0 did, and copying it back over system.actions
    # on startup is what made commands vanish.

    def __init__(self):
        # one MQTT cache per plugin instance: each topic is subscribed once for the life of the plugin
        self._mqtt = MqttCache()
        # the last read error of each control, so a menu that polls every few seconds logs a fault once
        self._read_errors = {}

    def get_settings_defaults(self):
        # Icons and headings for OctoPrint's own System menu entries, which its config has no place for. These are
        # decoration only; what the entries run stays in OctoPrint's server.commands.
        return {
            "core": {
                "shutdown": {"icon": "fa-solid fa-power-off", "heading": "System", "icon_color": "", "icon_invert": False, "group": "", "role": "", "value": "", "when": None},
                "reboot": {"icon": "fa-solid fa-rotate-right", "heading": "", "icon_color": "", "icon_invert": False, "group": "", "role": "", "value": "", "when": None},
                "restart": {"icon": "fa-solid fa-arrows-rotate", "heading": "", "icon_color": "", "icon_invert": False, "group": "", "role": "", "value": "", "when": None},
                "restart_safe": {"icon": "fa-solid fa-shield-halved", "heading": "", "icon_color": "", "icon_invert": False, "group": "", "role": "", "value": "", "when": None},
            },
            "devices": [],
            "success_toast": False,
            "live_updates": True,
            "live_interval": 5,
            "status_timeout": 10,
            "busy_icon": "fa-solid fa-spinner",
            "presets_loaded": False,
        }

    def get_settings_version(self):
        return 11

    def get_api_commands(self):
        return {"status": ["ids"], "presets": [], "run": ["action"], "states": [], "values": [], "preview": ["format"], "offers": [], "reading": ["device"]}

    # Log lines name a command or control by its id, with the error or reason the page shows, never what it runs or
    # sends, or a read's text beyond a state word: those can hold a secret. An error another plugin raises is logged as
    # it wrote it. OctoPrint itself logs every 403, 404 and 409 with its path, so a refusal here only adds the reason.

    def on_api_command(self, command, data):
        if not Permissions.SYSTEM.can():
            self._logger.debug("Refused a %s request: the user lacks the System permission", command)
            flask.abort(403)
        self._logger.debug("Answering a %s request", command)
        if command == "status":
            return flask.jsonify(results=self._status(data["ids"], data.get("live") is True))
        if command == "reading":
            # testing a reading runs it, so it needs the Settings permission as well as System
            if not Permissions.SETTINGS.can():
                self._logger.debug("Refused a reading request: the user lacks the Settings permission")
                flask.abort(403)
            return flask.jsonify(**self._reading(data))
        if command == "run":
            return self._run(data["action"])
        if command == "states":
            # a status line names no state list, so it answers free
            return flask.jsonify(state_list(data.get("read"), self._plugin_manager))
        if command == "values":
            return flask.jsonify(values=self._value_rows())
        if command == "offers":
            # the same check harvest makes: the MQTT plugin is installed and enabled
            info = self._plugin_manager.get_plugin_info("mqtt")
            return flask.jsonify(mqtt=info is not None and bool(info.enabled))
        if command == "preview":
            pattern = data.get("format") if isinstance(data.get("format"), str) else ""
            text, error = format_values(pattern, printer_values(self._printer, self._heater_names()))
            return flask.jsonify(text=text, error=error)
        if command == "presets":
            return flask.jsonify(
                presets=detect(),
                maintenance=detect_maintenance(self._maintenance_env()),
                switches=system_switches(socket.gethostname()),
                plugins=self._plugin_presets() + [webcam_presets(), octoprint_presets(self._snapshot_url(), self._heaters())],
            )

    def _status(self, ids, live):
        devices = []
        reads = {}
        skipped = {}
        for device in self._settings.get(["devices"]) or []:
            spec = device.get("read")
            if spec is not None and live and spec.get("live") is False:
                skipped[device.get("id")] = {"state": None, "output": "", "exit": None, "error": None, "skipped": True}
                continue
            devices.append(self._tokened(device, reads))

        results = self._check(devices, reads, [i for i in ids if i not in skipped], self._action_entries() + self._core_entries())
        self._log_reads(devices, results)
        results.update({i: skipped[i] for i in ids if i in skipped})
        return results

    def _log_reads(self, devices, results):
        # one warning when a control's read starts to fail or fails another way, and one line when it works again
        for device in devices:
            device_id = device.get("id")
            if device_id not in results or not device.get("status"):
                continue
            error = results[device_id]["error"]
            self._logger.debug("Read control %r: exit %s, error %s", device_id, results[device_id]["exit"], error)
            if error is None:
                if self._read_errors.pop(device_id, None) is not None:
                    self._logger.info("Control %r reads again", device_id)
            elif self._read_errors.get(device_id) != error:
                self._read_errors[device_id] = error
                self._logger.warning("Could not read control %r: %s", device_id, error)

    def _reading(self, data):
        # one control as the editor would save it, answered as one status result. Given output, nothing runs or reads
        device = data.get("device")
        if not isinstance(device, dict):
            flask.abort(400)
        choices = self._reading_choices(device, data.get("choices"))
        if isinstance(data.get("output"), str):
            return result_of(device, choices, data.get("exit"), data["output"], None)
        reads = {}
        device = self._tokened(device, reads)
        device_id = device.get("id")
        entries = [{"group": device_id, "role": "choice", "value": value} for value in choices]
        result = self._check([device], reads, [device_id], entries)[device_id]
        self._logger.debug("Tested a reading of control %r: exit %s, error %s", device_id, result["exit"], result["error"])
        return result

    def _reading_choices(self, device, given):
        # the choices a selector takes: exactly those given, else the saved choice commands of this control; none without an id
        if isinstance(given, list):
            return given
        device_id = device.get("id")
        if device_id is None:
            return []
        entries = self._action_entries() + self._core_entries()
        return [e.get("value") for e in entries if e.get("group") == device_id and e.get("role") == "choice"]

    def _tokened(self, device, reads):
        # a control with a read becomes a status token its runner resolves. The token is keyed by its device and its own
        # JSON so the runner can tell them apart, and two devices reading the same thing still get a request context each
        spec = device.get("read")
        if spec is None:
            return device
        token = json.dumps({"device": device.get("id"), "read": spec}, sort_keys=True)
        reads[token] = spec
        return {**device, "status": token}

    def _status_timeout(self):
        # the seconds a status command or plugin read may run: 1 to 3600, and 10 when the setting is not a number.
        # The settings page saves a typed number as text ("15"), so text that reads as a number counts. Python's
        # subprocess raises OverflowError on a timeout of a billion seconds or more, so the top is capped
        value = self._settings.get(["status_timeout"])
        if isinstance(value, bool):
            return 10
        try:
            seconds = float(value)
        except (TypeError, ValueError):
            return 10
        if math.isnan(seconds):
            return 10
        return min(3600, max(1, seconds))

    def _check(self, devices, reads, ids, entries):
        # the runner _status and reading share: a token runs its read, any other status string runs as a command
        # made here, on the request's thread: check_devices runs the reads on worker threads that have no request. One
        # copy per read, since one copied context pushed on two threads at once fails
        calls = {command: carried(run_call) for command in reads}

        def runner(command, timeout):
            if command in reads:
                spec = reads[command]
                if is_builtin_read(spec):
                    text, error = read_builtin(spec, self._printer, self._heater_names())
                    return (None if error else 0), text, error
                return read_outcome(spec, self._plugin_manager, timeout, calls[command], self._mqtt)
            return run_status(command, timeout)

        return check_devices(devices, entries, ids, runner=runner, timeout=self._status_timeout())

    def _run(self, action):
        entry = next(
            (item for item in self._settings.global_get(["system", "actions"]) or [] if item.get("action") == action),
            None,
        )
        if entry is None or entry.get("run") is None:
            self._logger.info("Refused to run %r: no saved command with that id runs through this plugin", action)
            flask.abort(404)
        spec = entry["run"]
        if not is_run_spec(spec):
            self._logger.warning("Could not run %r: unsupported run kind", action)
            flask.abort(400, description="unsupported run kind")
        state = printer_state(self._printer)
        if condition_effect(entry.get("when"), state):
            return self._refused(action, "Not available while the printer is {}".format(state))
        if entry.get("group") and entry.get("when_control"):
            name, word = self._control_state(entry["group"])
            block = command_block(entry, state, word, name)
            if block:
                return self._refused(action, block["reason"])
        if is_builtin_run(spec):
            output, error = run_builtin(spec, self._printer, octoprint.events.eventManager())
        else:
            output, error = run_with_timeout(spec, self._plugin_manager, call=carried(run_call))
        if error is None:
            self._logger.info("Ran %r", action)
        else:
            self._logger.warning("Could not run %r: %s", action, error)
        return flask.jsonify(ok=error is None, output=output, error=error)

    def _refused(self, action, reason):
        self._logger.info("Refused to run %r: %s", action, reason)
        response = flask.jsonify(ok=False, error=reason)
        response.status_code = 409
        return response

    def _control_state(self, group):
        # the control's name and its state word from one live read; the word is None when unknown
        name = group
        for device in self._settings.get(["devices"]) or []:
            if device.get("id") == group:
                name = device.get("name") or group
        result = self._status([group], True).get(group) or {}
        if result.get("error") or result.get("skipped"):
            return name, None
        return name, state_word(result.get("output"))

    def _plugin_presets(self):
        return harvest(
            self._plugin_manager,
            lambda plugin, key: self._settings.global_get(["plugins", plugin, key]),
        )

    def _value_rows(self):
        # the names a format can pick, with their readings now: the printer values in their order, then every
        # temperature name in name order. A heater the printer reports nothing for reads as a dash
        values = printer_values(self._printer, self._heater_names())
        temperature_names = sorted(name for name in values if name.startswith("temp_"))
        names = list(PRINTER_VALUE_KINDS) + [(name, "number") for name in temperature_names]
        return [_value_row(name, kind, values.get(name)) for name, kind in names]

    def _heater_names(self):
        # the profile's heaters and the items the printer reports: the one set every temperature name is taken from
        return [item for item, _has_target in self._heaters()]

    def _heaters(self):
        # what the temperature graph draws for the current profile, then anything else the printer reports now
        try:
            profile = self._printer_profile_manager.get_current_or_default()
            temperatures = self._printer.get_current_temperatures()
        except Exception:
            self._logger.exception("Could not list the temperature items")
            return []
        return heater_items(profile, temperatures)

    def _snapshot_url(self):
        # the classic webcam plugin's snapshot first, then OctoPrint's own webcam setting; None when neither is set
        for path in (["plugins", "classicwebcam", "snapshot"], ["webcam", "snapshot"]):
            url = self._settings.global_get(path)
            if isinstance(url, str) and url.strip():
                return url.strip()
        return None

    def on_after_startup(self):
        if self._settings.get_boolean(["presets_loaded"]):
            self._logger.debug("An earlier start added the sample controls")
            return
        self._logger.debug("Adding the sample controls in the background")
        threading.Thread(target=self._first_start, daemon=True).start()

    def _first_start(self):
        try:
            self._load_sample_presets()
        except Exception:
            self._logger.exception("Could not add the sample controls. The next start tries again")

    def _maintenance_env(self):
        import octoprint.settings

        getter = getattr(self._settings, "getBaseFolder", None) or octoprint.settings.settings().getBaseFolder
        return {
            "octoprint": os.path.join(os.path.dirname(sys.executable), "octoprint"),
            "basedir": getter("base"),
            "timelapse": getter("timelapse"),
            "logs": getter("logs"),
        }

    def _skin_system_entries(self, devices):
        # returns the host and OctoPrint devices to put first, or nothing when the operator has already set this up
        core = self._settings.get(["core"], merged=True) or {}
        if any(device.get("id") in ("host", "octoprint") for device in devices):
            return []
        if any((core.get(action) or {}).get("group") for action in SYSTEM_GROUPS):
            return []
        for action, (group, role) in SYSTEM_GROUPS.items():
            self._settings.set(["core", action, "group"], group)
            self._settings.set(["core", action, "role"], role)
        return [
            {**{key: switch[key] for key in ("id", "type", "name", "icon")}, "preset": switch["id"]}
            for switch in system_switches(socket.gethostname())
        ]

    def _load_sample_presets(self, detector=detect, maintenance_detector=None, plugin_groups=None):
        devices = self._settings.get(["devices"]) or []
        fresh = not devices
        skin = self._skin_system_entries(devices)
        if fresh:
            added = sample_devices(detector())
            self._settings.set(["devices"], skin + added)
            self._logger.info("Added sample devices: %s", [device["id"] for device in added])
            if added:
                # a sample readout is shown in the menu only where its placement is, so place each one under Status
                actions = self._settings.global_get(["system", "actions"]) or []
                _, actions, _ = place_readouts([dict(device, section=STATUS_SECTION) for device in added], actions)
                # the placements carry their readouts' markers, which place_readouts does not write
                _, actions, _ = mark_presets(added, actions, [])
                self._settings.global_set(["system", "actions"], actions)
        elif skin:
            self._settings.set(["devices"], skin + devices)
        if maintenance_detector is None:
            def maintenance_detector():
                return detect_maintenance(self._maintenance_env())
        actions = self._settings.global_get(["system", "actions"]) or []
        if not any(item.get("action") != "divider" and "device" not in item for item in actions):
            detected = [preset for preset in maintenance_detector() if preset["sample"] and preset["available"]]
            if detected:
                # each maintenance command is an action control of its own, with its command as the one run member
                devices = self._settings.get(["devices"]) or []
                device_ids = {device.get("id") for device in devices}
                new_devices, samples = [], []
                for preset in detected:
                    device, entry = action_of(preset, device_ids)
                    device_ids.add(device["id"])
                    new_devices.append(device)
                    samples.append(entry)
                self._settings.set(["devices"], devices + new_devices)
                divider = {"action": "divider", "name": "Maintenance"}
                self._settings.global_set(["system", "actions"], actions + [divider] + samples)
                self._logger.info("Added maintenance commands: %s", [entry["action"] for entry in samples])
        if fresh:
            self._add_ready_made(plugin_groups)
        self._settings.set(["presets_loaded"], True)
        self._settings.save()

    def _add_ready_made(self, plugin_groups=None):
        # after maintenance, which is skipped once any custom command exists, and these commands are custom commands
        if plugin_groups is None:
            plugin_groups = self._plugin_presets() + [webcam_presets(), octoprint_presets()]
        devices = self._settings.get(["devices"]) or []
        actions = self._settings.global_get(["system", "actions"]) or []
        added = []
        for preset in first_start_presets(plugin_groups):
            if any(device.get("preset") == preset["preset"] for device in devices):
                continue
            devices, actions = add_plugin_preset(preset, devices, actions)
            # the control is appended, so it is the last device
            added.append(devices[-1]["id"])
        if not added:
            return
        self._settings.set(["devices"], devices)
        self._settings.global_set(["system", "actions"], actions)
        self._logger.info("Added ready-made controls: %s", added)

    def on_api_get(self, request):
        if not Permissions.SYSTEM.can():
            self._logger.debug("Refused the menu's request: the user lacks the System permission")
            flask.abort(403)
        self._logger.debug("Answering the menu's request")
        listed = self._action_entries()
        entries = {entry["action"]: entry for entry in listed}
        return flask.jsonify(
            devices=self._settings.get(["devices"]) or [],
            core=self._settings.get(["core"], merged=True) or {},
            entries=entries,
            order=[entry["action"] for entry in listed],
            core_commands=self._core_commands(),
            success_toast=self._settings.get(["success_toast"]) is True,
            live_updates=self._settings.get(["live_updates"]) is True,
            live_interval=self._settings.get(["live_interval"]) or 5,
            busy_icon=self._settings.get(["busy_icon"]) or "fa-solid fa-spinner",
        )

    def is_api_protected(self):
        return True

    def _action_entries(self):
        entries = []
        for item in self._settings.global_get(["system", "actions"]) or []:
            action = item.get("action")
            if not action or action == "divider":
                continue
            entry = {key: item[key] for key in API_ENTRY_KEYS if key in item}
            entry["action"] = action
            entries.append(entry)
        return entries

    def _core_entries(self):
        core = self._settings.get(["core"], merged=True) or {}
        return [
            {"action": key, "group": "", "role": "", "value": "", **value}
            for key, value in core.items()
        ]

    def _core_commands(self):
        commands = self._settings.global_get(["server", "commands"]) or {}
        return {key: commands[setting] for key, setting in CORE_COMMAND_SETTINGS.items() if commands.get(setting)}

    def on_settings_migrate(self, target, current):
        self._logger.info("Bringing the settings from version %s to %s", "none" if current is None else current, target)
        if current is None or current < 2:
            self._convert_legacy_commands()
        if current is None or current < 3:
            self._place_readouts()
        if current is None or current < 4:
            self._mark_presets()
        if current is None or current < 5:
            self._link_devices()
        if current is None or current < 6:
            self._live_plug_reads()
        if current is None or current < 7:
            self._role_icons()
        if current is None or current < 8:
            self._power_icons()
        if current is None or current < 9:
            self._retained_publish()
        if current is None or current < 10:
            self._progress_format()
        if current is None or current < 11:
            self._printer_values_formats()

    def _progress_format(self):
        devices = copy.deepcopy(self._settings.get(["devices"]) or [])
        new_devices, changed = progress_format(devices)
        if not changed:
            return
        self._settings.set(["devices"], new_devices)
        self._logger.info("Gave the job progress controls the percent format")

    def _printer_values_formats(self):
        devices = copy.deepcopy(self._settings.get(["devices"]) or [])
        new_devices, changed = printer_values_formats(devices, temp_token)
        if not changed:
            return
        self._settings.set(["devices"], new_devices)
        self._logger.info("Moved the printer readouts to the named printer values")

    def _role_icons(self):
        actions = copy.deepcopy(self._settings.global_get(["system", "actions"]) or [])
        new_actions, changed = role_icons(actions)
        if not changed:
            return
        self._settings.global_set(["system", "actions"], new_actions)
        self._logger.info("Gave the On and Off switch commands the toggle icons")

    def _power_icons(self):
        actions = copy.deepcopy(self._settings.global_get(["system", "actions"]) or [])
        new_actions, changed = power_icons(actions)
        if not changed:
            return
        self._settings.global_set(["system", "actions"], new_actions)
        self._logger.info("Gave the On and Off switch commands the power icon in green and red")

    def _retained_publish(self):
        actions = copy.deepcopy(self._settings.global_get(["system", "actions"]) or [])
        new_actions, changed = retained_publish(actions)
        if not changed:
            return
        self._settings.global_set(["system", "actions"], new_actions)
        self._logger.info("Made the MQTT publish commands non-retained")

    def _live_plug_reads(self):
        devices = copy.deepcopy(self._settings.get(["devices"]) or [])
        new_devices, changed = live_plug_reads(devices)
        if not changed:
            return
        self._settings.set(["devices"], new_devices)
        self._logger.info("Put the TP-Link and Tasmota plug reads back in live updates")

    def _link_devices(self):
        devices = copy.deepcopy(self._settings.get(["devices"]) or [])
        actions = copy.deepcopy(self._settings.global_get(["system", "actions"]) or [])
        new_devices, new_actions, changed = link_devices(devices, actions, key_for)
        if not changed:
            return
        self._settings.global_set(["system", "actions"], new_actions)
        self._settings.set(["devices"], new_devices)
        self._logger.info("Turned the link controls into standalone link commands")

    def _mark_presets(self):
        devices = copy.deepcopy(self._settings.get(["devices"]) or [])
        actions = copy.deepcopy(self._settings.global_get(["system", "actions"]) or [])
        new_devices, new_actions, changed = mark_presets(devices, actions, maintenance_actions())
        if not changed:
            return
        if new_actions != actions:
            self._settings.global_set(["system", "actions"], new_actions)
        if new_devices != devices:
            self._settings.set(["devices"], new_devices)
        self._logger.info("Marked the presets already in use, so the picker can track them by id")

    def _place_readouts(self):
        devices = self._settings.get(["devices"]) or []
        actions = copy.deepcopy(self._settings.global_get(["system", "actions"]) or [])
        new_devices, new_actions, changed = place_readouts(devices, actions)
        if not changed:
            return
        if new_actions != actions:
            self._settings.global_set(["system", "actions"], new_actions)
        if new_devices != devices:
            self._settings.set(["devices"], new_devices)
        self._logger.info("Placed readouts in the custom commands list")

    def _convert_legacy_commands(self):
        system_actions = copy.deepcopy(self._settings.global_get(["system", "actions"]) or [])
        legacy_actions = copy.deepcopy(self._settings.get(["actions"]) or [])

        self._backup(system_actions, legacy_actions)

        actions, report = convert(system_actions, legacy_actions)

        if command_count(actions) < command_count(system_actions):
            # convert() only ever adds commands; never write a shorter list over a longer one
            self._logger.error(
                "Not converting system commands: the result would hold fewer commands than system.actions"
            )
            return

        if actions != system_actions:
            self._settings.global_set(["system", "actions"], actions)
        self._settings.remove(["actions"])

        self._logger.info(
            "Converted system commands: %d commands, %d duplicates removed %s, %d restored from the plugin's "
            "old copy %s, %d invalid entries skipped",
            command_count(actions),
            len(report["duplicates"]),
            report["duplicates"],
            len(report["restored"]),
            report["restored"],
            report["invalid"],
        )

    def _backup(self, system_actions, legacy_actions):
        if not system_actions and not legacy_actions:
            return
        path = os.path.join(
            self.get_plugin_data_folder(), "pre-2.0-backup-{}.yaml".format(time.strftime("%Y%m%d-%H%M%S"))
        )
        try:
            with io.open(path, "w", encoding="utf-8") as f:
                yaml.safe_dump(
                    {"system_actions": system_actions, "plugin_actions": legacy_actions},
                    f,
                    default_flow_style=False,
                    allow_unicode=True,
                )
            self._logger.info("Saved the system commands as they were before conversion to %s", path)
        except Exception:
            self._logger.exception("Could not save a backup of the system commands to %s", path)

    def is_template_autoescaped(self):
        return True

    def get_template_configs(self):
        return [{"type": "settings", "custom_bindings": True}]

    def get_assets(self):
        return {
            "js": [
                "js/systemcommandeditor_icons.js",
                "js/systemcommandeditor_iconsearch.js",
                "js/systemcommandeditor.js",
                "js/systemcommandeditor_menu.js",
            ],
            "css": ["css/systemcommandeditor.css"],
        }

    def get_update_information(self):
        return {
            "systemcommandeditor": {
                "displayName": "System Command Editor Plugin",
                "displayVersion": self._plugin_version,
                "type": "github_release",
                "user": "synman",
                "repo": "OctoPrint-SystemCommandEditor",
                "current": self._plugin_version,
                "pip": "https://github.com/synman/OctoPrint-SystemCommandEditor/archive/{target_version}.zip",
            }
        }


__plugin_name__ = "System Command Editor"
__plugin_pythoncompat__ = ">=3.7,<4"


def __plugin_load__():
    global __plugin_implementation__
    __plugin_implementation__ = SystemCommandEditorPlugin()

    global __plugin_hooks__
    __plugin_hooks__ = {
        "octoprint.plugin.softwareupdate.check_config": __plugin_implementation__.get_update_information
    }

    global __plugin_license__
    __plugin_license__ = "AGPLv3"
