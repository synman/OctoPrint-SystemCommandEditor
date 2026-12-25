import logging
import time
import types

import pytest

pytest.importorskip("octoprint")

import flask  # noqa: E402
from werkzeug.exceptions import BadRequest, Forbidden, NotFound  # noqa: E402

import octoprint.events  # noqa: E402
from octoprint.access.permissions import Permissions  # noqa: E402

import octoprint_systemcommandeditor as plugin_module  # noqa: E402
from octoprint_systemcommandeditor import SystemCommandEditorPlugin  # noqa: E402
from octoprint_systemcommandeditor import condition_effect, printer_state  # noqa: E402
from octoprint_systemcommandeditor.presets import CATALOG, action_of, device_of, entry_of, maintenance  # noqa: E402
from octoprint_systemcommandeditor.presets import octoprint_presets  # noqa: E402
from octoprint_systemcommandeditor.presets import webcam_presets  # noqa: E402


class FakeSettings:
    """The parts of PluginSettings the API uses, over a plain config dict."""

    def __init__(self, system_actions, devices, core, server_commands):
        self.config = {
            "system": {"actions": system_actions},
            "server": {"commands": server_commands},
            "plugins": {"systemcommandeditor": {"devices": devices, "core": core}},
        }
        self.calls = []

    def global_get(self, path):
        node = self.config
        for key in path:
            node = node.get(key) if isinstance(node, dict) else None
        return node

    def get(self, path, merged=False):
        value = self.config["plugins"]["systemcommandeditor"].get(path[0])
        if merged and isinstance(value, dict):
            # OctoPrint's merged read: the saved values over the plugin's defaults, one level per key
            defaults = SystemCommandEditorPlugin().get_settings_defaults().get(path[0]) or {}
            value = {key: {**(defaults.get(key) or {}), **(value.get(key) or {})} for key in set(defaults) | set(value)}
        return value

    def get_boolean(self, path):
        return bool(self.get(path))

    def set(self, path, value):
        node = self.config["plugins"]["systemcommandeditor"]
        for key in path[:-1]:
            node = node.setdefault(key, {})
        node[path[-1]] = value
        self.calls.append(("set", path[0], value))

    def global_set(self, path, value):
        node = self.config
        for key in path[:-1]:
            node = node.setdefault(key, {})
        node[path[-1]] = value
        self.calls.append(("global_set", list(path), value))

    def save(self):
        self.calls.append(("save",))


class FakePlugins:
    """The parts of the plugin manager the API uses: plugins given as keyword arguments are installed."""

    def __init__(self, **impls):
        self.impls = impls

    def get_plugin_info(self, identifier, require_enabled=True):
        impl = self.impls.get(identifier)
        return None if impl is None else types.SimpleNamespace(implementation=impl, enabled=True)

    def get_helpers(self, name, *helpers):
        impl = self.impls.get(name)
        if impl is None:
            return None
        exported = getattr(impl, "exported", {})
        return {helper: exported[helper] for helper in helpers if helper in exported}


class FakePrinter:
    """The printer's state flags; the defaults are a connected, idle printer."""

    def __init__(self, printing=False, paused=False, error=False, operational=True):
        self.flags = dict(printing=printing, paused=paused, error=error, operational=operational)

    def is_printing(self):
        return self.flags["printing"]

    def is_paused(self):
        return self.flags["paused"]

    def is_error(self):
        return self.flags["error"]

    def is_operational(self):
        return self.flags["operational"]


def make_plugin(system_actions=(), devices=(), core=None, server_commands=None, plugins=None, printer=None):
    plugin = SystemCommandEditorPlugin()
    plugin._settings = FakeSettings(
        list(system_actions), list(devices), core or {}, server_commands or {}
    )
    plugin._logger = logging.getLogger("test")
    plugin._plugin_manager = FakePlugins(**(plugins or {}))
    plugin._printer = printer or FakePrinter()
    return plugin


def request_context():
    return flask.Flask(__name__).test_request_context()


def deny(monkeypatch):
    monkeypatch.setattr(Permissions.SYSTEM, "can", lambda: False)


def allow(monkeypatch):
    monkeypatch.setattr(Permissions.SYSTEM, "can", lambda: True)


def test_get_denied_without_system_permission(monkeypatch):
    deny(monkeypatch)
    plugin = make_plugin()
    with request_context(), pytest.raises(Forbidden):
        plugin.on_api_get(None)


def test_command_denied_without_system_permission(monkeypatch):
    deny(monkeypatch)
    plugin = make_plugin()
    with request_context(), pytest.raises(Forbidden):
        plugin.on_api_command("status", {"ids": []})


def test_settings_defaults_include_devices():
    assert SystemCommandEditorPlugin().get_settings_defaults()["devices"] == []


def test_settings_default_live_updates_on_every_5_seconds():
    defaults = SystemCommandEditorPlugin().get_settings_defaults()
    assert defaults["live_updates"] is True
    assert defaults["live_interval"] == 5


def test_settings_default_status_timeout_is_10_seconds():
    assert SystemCommandEditorPlugin().get_settings_defaults()["status_timeout"] == 10


MISSING = object()


@pytest.mark.parametrize("setting, seconds", [(4, 4), (0, 1), (-3, 1), ("15", 15), ("0", 1), ("x", 10), (True, 10), (MISSING, 10),
                                              (3600, 3600), (1e9, 3600), ("inf", 3600), ("nan", 10)])
def test_status_timeout_passes_the_setting_to_status_and_reading(monkeypatch, setting, seconds):
    allow(monkeypatch)
    monkeypatch.setattr(Permissions.SETTINGS, "can", lambda: True)
    seen = []

    def fake_check(devices, entries, ids, runner=None, timeout=10):
        seen.append(timeout)
        return {i: {"state": None, "output": "", "exit": None, "error": None} for i in ids}

    monkeypatch.setattr(plugin_module, "check_devices", fake_check)
    device = {"id": "d", "type": "switch", "status": "echo on", "on_pattern": "^on$", "off_pattern": "^off$"}
    plugin = make_plugin(devices=[device])
    store = plugin._settings.config["plugins"]["systemcommandeditor"]
    if setting is not MISSING:
        store["status_timeout"] = setting
    with request_context():
        plugin.on_api_command("status", {"ids": ["d"]})
        plugin.on_api_command("reading", {"device": device, "choices": []})
    assert seen == [seconds, seconds]


def test_settings_default_success_toast_off():
    assert SystemCommandEditorPlugin().get_settings_defaults()["success_toast"] is False


def test_settings_default_busy_icon_is_spinner():
    assert SystemCommandEditorPlugin().get_settings_defaults()["busy_icon"] == "fa-solid fa-spinner"


def test_get_reports_success_toast_when_turned_on(monkeypatch):
    monkeypatch.setattr(Permissions.SYSTEM, "can", lambda: True)
    plugin = make_plugin()
    plugin._settings.config["plugins"]["systemcommandeditor"]["success_toast"] = True
    app = flask.Flask(__name__)
    with app.test_request_context():
        body = plugin.on_api_get(None).get_json()
    assert body["success_toast"] is True


def test_api_commands_declare_status_ids_and_presets():
    assert SystemCommandEditorPlugin().get_api_commands() == {
        "status": ["ids"], "presets": [], "run": ["action"], "states": [], "values": [], "preview": ["format"], "offers": [],
        "reading": ["device"],
    }


def test_settings_default_presets_loaded_off():
    assert SystemCommandEditorPlugin().get_settings_defaults()["presets_loaded"] is False


def test_presets_command_returns_detected_list(monkeypatch):
    allow(monkeypatch)
    detected = [{"id": "disk", "available": True, "value": "5G free"}]
    maintenance_listed = [{"action": "backup_now", "available": True, "sample": True, "note": ""}]
    monkeypatch.setattr(plugin_module, "detect", lambda: detected)
    monkeypatch.setattr(plugin_module, "detect_maintenance", lambda env: maintenance_listed)
    webcam = {"plugin": "webcam", "name": "Webcam services", "presets": []}
    monkeypatch.setattr(plugin_module, "webcam_presets", lambda: webcam)
    plugin = make_plugin()
    plugin._maintenance_env = lambda: {"octoprint": "x", "basedir": "b", "timelapse": "t", "logs": "l"}
    monkeypatch.setattr(plugin_module.socket, "gethostname", lambda: "atom-octo.local")
    with request_context():
        body = plugin.on_api_command("presets", {}).get_json()
    assert body["presets"] == detected and body["maintenance"] == maintenance_listed
    # harvested groups, then the webcam services group, then OctoPrint's own
    assert [group["plugin"] for group in body["plugins"]] == ["webcam", "octoprint"]
    # the host and OctoPrint switches, with the roles OctoPrint's own commands take on them, as first start uses
    assert body["switches"] == [
        {"id": "host", "type": "switch", "name": "atom-octo", "icon": "fa-solid fa-server",
         "members": {"reboot": "restart", "shutdown": "off"}, "available": True},
        {"id": "octoprint", "type": "switch", "name": "OctoPrint", "icon": "fa-solid fa-print",
         "members": {"restart": "restart", "restart_safe": "safe_restart"}, "available": True},
    ]
    assert plugin_module.SYSTEM_GROUPS == {
        "reboot": ("host", "restart"), "shutdown": ("host", "off"),
        "restart": ("octoprint", "restart"), "restart_safe": ("octoprint", "safe_restart"),
    }


def test_startup_loads_presets_in_background_until_done(monkeypatch):
    started = []

    class FakeThread:
        def __init__(self, target, daemon):
            started.append((target, daemon))

        def start(self):
            pass

    monkeypatch.setattr(plugin_module.threading, "Thread", FakeThread)
    plugin = make_plugin()

    plugin.on_after_startup()
    assert started == [(plugin._first_start, True)]

    plugin._settings.config["plugins"]["systemcommandeditor"]["presets_loaded"] = True
    plugin.on_after_startup()
    assert len(started) == 1


def test_load_sample_presets_fills_empty_devices_and_marks_done(monkeypatch):
    monkeypatch.setattr(plugin_module.socket, "gethostname", lambda: "atom-octo.local")
    detected = [
        {**device_of(CATALOG[0]), "sample": True, "available": True, "value": "5G free"},
        {**device_of(CATALOG[7]), "sample": False, "available": True, "value": "-50 dBm"},
    ]
    plugin = make_plugin()
    plugin._load_sample_presets(plugin_groups=[], detector=lambda: detected, maintenance_detector=lambda: [])
    devices = plugin._settings.config["plugins"]["systemcommandeditor"]["devices"]
    assert devices[:2] == [
        {"id": "host", "type": "switch", "name": "atom-octo", "icon": "fa-solid fa-server", "preset": "host"},
        {"id": "octoprint", "type": "switch", "name": "OctoPrint", "icon": "fa-solid fa-print", "preset": "octoprint"},
    ]
    assert devices[2:] == [{**device_of(CATALOG[0]), "preset": "disk"}]
    assert ("set", "presets_loaded", True) in plugin._settings.calls
    assert plugin._settings.calls[-1] == ("save",)


def test_load_sample_presets_keeps_existing_devices(monkeypatch):
    monkeypatch.setattr(plugin_module.socket, "gethostname", lambda: "atom-octo.local")
    existing = [{"id": "mine", "type": "switch"}]
    plugin = make_plugin(devices=existing)
    plugin._load_sample_presets(plugin_groups=[], detector=lambda: [], maintenance_detector=lambda: [])
    assert plugin._settings.config["plugins"]["systemcommandeditor"]["devices"] == [
        {"id": "host", "type": "switch", "name": "atom-octo", "icon": "fa-solid fa-server", "preset": "host"},
        {"id": "octoprint", "type": "switch", "name": "OctoPrint", "icon": "fa-solid fa-print", "preset": "octoprint"},
    ] + existing
    assert ("set", "presets_loaded", True) in plugin._settings.calls
    assert plugin._settings.calls[-1] == ("save",)


def test_get_passes_a_plugin_commands_run_to_the_menu(monkeypatch):
    # a plugin-backed command reaches the menu with its run, so the menu can send it to this plugin's run command
    allow(monkeypatch)
    run = {"plugin": "psucontrol", "helper": "turn_psu_on"}
    plugin = make_plugin(system_actions=[{"action": "c", "name": "C", "run": run, "group": "g", "role": "on"}])
    with request_context():
        body = plugin.on_api_get(None).get_json()
    assert body["entries"]["c"]["run"] == run


def test_get_answers_order_in_system_actions_order_without_dividers(monkeypatch):
    allow(monkeypatch)
    # not alphabetical: the saved order is what the menu must draw, and dividers are left out
    actions = [
        {"action": "zeta", "name": "Zeta", "command": "echo z"},
        {"action": "divider", "name": "Section"},
        {"action": "alpha", "name": "Alpha", "command": "echo a", "group": "d", "role": "run"},
        {"action": "mid", "name": "Mid", "command": "echo m", "group": "d", "role": "run"},
    ]
    plugin = make_plugin(system_actions=actions, devices=[{"id": "d", "type": "action"}])

    with request_context():
        body = plugin.on_api_get(None).get_json()

    assert body["order"] == ["zeta", "alpha", "mid"]


def test_get_returns_entries_and_core_commands(monkeypatch):
    allow(monkeypatch)
    actions = [
        {"action": "a", "name": "A", "command": "echo a", "secret_field": "x", "when": "yes", "icon_color": "#ff0000"},
        {"action": "divider"},
        {"name": "no action"},
        {"action": "b", "name": "B", "command": "echo b", "group": "g", "role": "choice", "value": "v"},
    ]
    server_commands = {
        "systemShutdownCommand": "shutdown now",
        "systemRestartCommand": "",
        "serverRestartCommand": "restart octoprint",
    }
    plugin = make_plugin(
        system_actions=actions,
        devices=[{"id": "d", "type": "switch"}],
        core={"shutdown": {"icon": "i"}},
        server_commands=server_commands,
    )

    with request_context():
        body = plugin.on_api_get(None).get_json()

    assert set(body) == {"devices", "core", "entries", "order", "core_commands", "success_toast", "live_updates", "live_interval", "busy_icon"}
    assert body["busy_icon"] == "fa-solid fa-spinner"
    assert body["live_updates"] is False
    assert body["live_interval"] == 5
    assert body["success_toast"] is False
    assert body["devices"] == [{"id": "d", "type": "switch"}]
    # the saved icon wins; every other key comes from the defaults
    assert body["core"]["shutdown"]["icon"] == "i"
    assert body["core"]["shutdown"]["heading"] == "System"
    # OctoPrint's own restart entries carry no heading by default
    assert body["core"]["restart"]["heading"] == "" and body["core"]["restart_safe"]["heading"] == ""
    assert set(body["core"]) == {"shutdown", "reboot", "restart", "restart_safe"}
    assert body["entries"] == {
        "a": {"action": "a", "name": "A", "command": "echo a", "when": "yes", "icon_color": "#ff0000"},
        "b": {"action": "b", "name": "B", "command": "echo b", "group": "g", "role": "choice", "value": "v"},
    }
    assert body["core_commands"] == {
        "shutdown": "shutdown now",
        "restart": "restart octoprint",
        "restart_safe": "restart octoprint",
    }


def test_command_status_selector_choices_include_core_entries(monkeypatch):
    allow(monkeypatch)
    devices = [{"id": "sel", "type": "selector", "status": "echo fast"}]
    core = {"speed": {"group": "sel", "role": "choice", "value": "fast"}}
    plugin = make_plugin(devices=devices, core=core)
    with request_context():
        body = plugin.on_api_command("status", {"ids": ["sel"]}).get_json()
    assert body["results"]["sel"]["state"] == "fast"


def test_command_status_without_status_device(monkeypatch):
    allow(monkeypatch)
    plugin = make_plugin(devices=[{"id": "d", "type": "switch"}])
    with request_context():
        body = plugin.on_api_command("status", {"ids": ["d", "missing"]}).get_json()
    assert body == {
        "results": {
            "d": {"state": None, "output": "", "exit": None, "error": None},
            "missing": {"state": "unknown", "output": "", "exit": None, "error": "unknown device"},
        }
    }


def test_api_is_declared_protected():
    assert make_plugin().is_api_protected() is True


MAINTENANCE_ENV = {"octoprint": "/opt/octo/bin/octoprint", "basedir": "/b", "timelapse": "/t", "logs": "/l"}


def maintenance_listing(exit_by_action):
    """What detect_maintenance returns for the fake outcomes: each action available unless its exit is nonzero."""
    listed = []
    for preset in maintenance(MAINTENANCE_ENV):
        exit_code = exit_by_action.get(preset["action"], 0)
        listed.append({**{k: preset[k] for k in ("action", "name", "icon", "command", "confirm", "async", "sample")},
                       "status": preset.get("status", ""), "available": exit_code == 0, "note": ""})
    return listed


def test_load_sample_presets_adds_maintenance_divider_when_no_custom_command():
    plugin = make_plugin(system_actions=[{"action": "divider", "name": "Webcam"}])
    plugin._load_sample_presets(plugin_groups=[], 
        detector=lambda: [],
        maintenance_detector=lambda: maintenance_listing({}),
    )
    actions = plugin._settings.config["system"]["actions"]
    backup = [preset for preset in maintenance(MAINTENANCE_ENV) if preset["action"] == "backup_now"][0]
    device, run = action_of(backup, set())
    assert actions == [
        {"action": "divider", "name": "Webcam"},
        {"action": "divider", "name": "Maintenance"},
        run,
    ]
    assert run["group"] == device["id"] == "backup_now" and run["role"] == "run"
    assert device in plugin._settings.config["plugins"]["systemcommandeditor"]["devices"]
    assert ("save",) == plugin._settings.calls[-1]


def test_load_sample_presets_adds_no_maintenance_when_a_custom_command_exists():
    existing = [{"action": "laser_on_cmd", "name": "Laser on", "command": "echo on"}]
    plugin = make_plugin(system_actions=existing)
    plugin._load_sample_presets(plugin_groups=[], detector=lambda: [], maintenance_detector=lambda: maintenance_listing({}))
    assert plugin._settings.config["system"]["actions"] == existing
    assert not [call for call in plugin._settings.calls if call[0] == "global_set"]


def sample_disk(available=True):
    return [{**device_of(CATALOG[0]), "sample": True, "available": available, "value": "5G free"}]


def test_load_sample_presets_does_not_load_unavailable_maintenance_sample():
    plugin = make_plugin()
    plugin._load_sample_presets(plugin_groups=[], 
        detector=lambda: [],
        maintenance_detector=lambda: maintenance_listing({"backup_now": 1}),
    )
    assert plugin._settings.config["system"]["actions"] == []
    assert not [call for call in plugin._settings.calls if call[0] == "global_set"]


def test_first_start_skins_host_and_octoprint_devices_and_core_entries(monkeypatch):
    monkeypatch.setattr(plugin_module.socket, "gethostname", lambda: "atom-octo.local")
    plugin = make_plugin(core=SystemCommandEditorPlugin().get_settings_defaults()["core"])
    plugin._load_sample_presets(plugin_groups=[], detector=sample_disk, maintenance_detector=lambda: [])
    config = plugin._settings.config["plugins"]["systemcommandeditor"]
    assert [device["id"] for device in config["devices"]] == ["host", "octoprint", "disk"]
    assert config["devices"][0] == {"id": "host", "type": "switch", "name": "atom-octo", "icon": "fa-solid fa-server",
                                    "preset": "host"}
    assert config["devices"][1] == {"id": "octoprint", "type": "switch", "name": "OctoPrint",
                                    "icon": "fa-solid fa-print", "preset": "octoprint"}
    core = config["core"]
    assert (core["reboot"]["group"], core["reboot"]["role"]) == ("host", "restart")
    assert (core["shutdown"]["group"], core["shutdown"]["role"]) == ("host", "off")
    assert (core["restart"]["group"], core["restart"]["role"]) == ("octoprint", "restart")
    assert (core["restart_safe"]["group"], core["restart_safe"]["role"]) == ("octoprint", "safe_restart")
    assert core["reboot"]["heading"] == "" and core["shutdown"]["heading"] == "System"


def test_first_start_leaves_core_alone_when_an_entry_already_has_a_group(monkeypatch):
    monkeypatch.setattr(plugin_module.socket, "gethostname", lambda: "atom-octo.local")
    core = SystemCommandEditorPlugin().get_settings_defaults()["core"]
    core["restart"]["group"] = "mine"
    plugin = make_plugin(core=core)
    plugin._load_sample_presets(plugin_groups=[], detector=sample_disk, maintenance_detector=lambda: [])
    config = plugin._settings.config["plugins"]["systemcommandeditor"]
    assert [device["id"] for device in config["devices"]] == ["disk"]
    assert config["core"]["restart"]["group"] == "mine"
    assert config["core"]["reboot"]["group"] == ""
    assert config["core"]["reboot"]["role"] == ""


def test_first_start_skips_skin_when_host_device_exists(monkeypatch):
    monkeypatch.setattr(plugin_module.socket, "gethostname", lambda: "atom-octo.local")
    core = SystemCommandEditorPlugin().get_settings_defaults()["core"]
    existing = [{"id": "host", "type": "switch", "name": "Mine", "icon": "fa-solid fa-star"}]
    plugin = make_plugin(devices=existing, core=core)
    plugin._load_sample_presets(plugin_groups=[], detector=sample_disk, maintenance_detector=lambda: [])
    config = plugin._settings.config["plugins"]["systemcommandeditor"]
    assert config["devices"] == existing
    assert config["core"]["reboot"]["group"] == ""
    assert config["core"]["restart"]["group"] == ""



def test_get_merges_saved_core_entries_over_their_defaults(monkeypatch):
    # first start saves only group and role on a core entry; its default heading must still reach the menu
    monkeypatch.setattr(Permissions.SYSTEM, "can", lambda: True)
    plugin = make_plugin(core={"shutdown": {"group": "host", "role": "off"}})
    with flask.Flask(__name__).test_request_context():
        core = plugin.on_api_get(None).get_json()["core"]
    assert core["shutdown"]["heading"] == "System"
    assert core["shutdown"]["group"] == "host"


def test_first_start_marks_maintenance_control_and_command_with_their_action(tmp_path):
    plugin = make_plugin()
    plugin._load_sample_presets(plugin_groups=[], detector=lambda: [], maintenance_detector=lambda: maintenance_listing({}))
    config = plugin._settings.config["plugins"]["systemcommandeditor"]
    control = [device for device in config["devices"] if device["id"] == "backup_now"][0]
    command = [entry for entry in plugin._settings.config["system"]["actions"] if entry.get("action") == "backup_now"][0]
    assert control["preset"] == "backup_now" and command["preset"] == "backup_now"


def test_first_start_marks_readout_placement_with_its_readout(monkeypatch):
    monkeypatch.setattr(plugin_module.socket, "gethostname", lambda: "atom-octo.local")
    plugin = make_plugin(core=SystemCommandEditorPlugin().get_settings_defaults()["core"])
    plugin._load_sample_presets(plugin_groups=[], detector=sample_disk, maintenance_detector=lambda: [])
    config = plugin._settings.config["plugins"]["systemcommandeditor"]
    placement = [entry for entry in plugin._settings.config["system"]["actions"] if entry.get("device") == "disk"][0]
    assert placement["preset"] == "disk"
    assert [d for d in config["devices"] if d["id"] == "disk"][0]["preset"] == "disk"


def test_settings_version_is_11():
    assert SystemCommandEditorPlugin().get_settings_version() == 11


def printer_in(state):
    return FakePrinter(
        printing=state == "printing",
        paused=state == "paused",
        error=state == "error",
        operational=state == "ready",
    )


STATES = ("printing", "paused", "error", "ready", "offline")


def test_printer_state_names_each_state():
    for state in STATES:
        assert printer_state(printer_in(state)) == state


def test_printer_state_takes_paused_then_printing_then_error_then_ready():
    assert printer_state(FakePrinter(printing=True, paused=True, error=True)) == "paused"
    assert printer_state(FakePrinter(printing=True, error=True)) == "printing"
    assert printer_state(FakePrinter(paused=True, error=True)) == "paused"
    assert printer_state(FakePrinter(error=True, operational=True)) == "error"


def test_condition_effect_is_none_without_a_when():
    assert condition_effect(None, "ready") is None
    assert condition_effect({}, "ready") is None


def test_condition_effect_for_every_state_mode_and_effect():
    for effect in ("hide", "disable"):
        for state in STATES:
            never = {"mode": "never", "states": ["printing"], "effect": effect}
            only = {"mode": "only", "states": ["printing"], "effect": effect}
            assert condition_effect(never, state) == (effect if state == "printing" else None)
            assert condition_effect(only, state) == (effect if state != "printing" else None)


def test_condition_effect_defaults_to_hide_and_ignores_an_unknown_mode():
    assert condition_effect({"mode": "never", "states": ["printing"]}, "printing") == "hide"
    assert condition_effect({"mode": "sometimes", "states": ["printing"], "effect": "disable"}, "ready") is None


def test_condition_effect_lists_several_states():
    when = {"mode": "only", "states": ["paused", "error"], "effect": "hide"}
    assert condition_effect(when, "ready") == "hide"
    assert condition_effect(when, "paused") is None


def run_entry(**extra):
    return {"action": "boot", "name": "Boot", "run": {"plugin": "p", "helper": "boot"}, **extra}


def helper_plugin(helper):
    return types.SimpleNamespace(exported={"boot": helper})


def test_run_is_404_for_an_unknown_action(monkeypatch):
    allow(monkeypatch)
    plugin = make_plugin(system_actions=[run_entry()])
    with request_context(), pytest.raises(NotFound):
        plugin.on_api_command("run", {"action": "missing"})


def test_run_is_404_for_a_command_with_no_run(monkeypatch):
    allow(monkeypatch)
    plugin = make_plugin(system_actions=[{"action": "ls", "name": "ls", "command": "ls"}])
    with request_context(), pytest.raises(NotFound):
        plugin.on_api_command("run", {"action": "ls"})


def test_run_is_400_when_run_is_no_run_kind(monkeypatch):
    allow(monkeypatch)
    plugin = make_plugin(system_actions=[run_entry(run={"helper": "boot"})])
    with request_context(), pytest.raises(BadRequest):
        plugin.on_api_command("run", {"action": "boot"})


def test_run_is_409_and_does_not_run_when_the_when_hides_it(monkeypatch):
    allow(monkeypatch)
    calls = []

    def boot():
        calls.append(1)
        return "ran"

    when = {"mode": "never", "states": ["printing"], "effect": "hide"}
    plugin = make_plugin(
        system_actions=[run_entry(when=when)],
        plugins={"p": helper_plugin(boot)},
        printer=FakePrinter(printing=True),
    )
    with request_context():
        response = plugin.on_api_command("run", {"action": "boot"})
    assert response.status_code == 409
    assert response.get_json() == {"ok": False, "error": "Not available while the printer is printing"}
    assert calls == []


def test_run_is_409_when_the_when_disables_it_offline(monkeypatch):
    allow(monkeypatch)
    when = {"mode": "only", "states": ["ready"], "effect": "disable"}
    plugin = make_plugin(
        system_actions=[run_entry(when=when)],
        plugins={"p": helper_plugin(lambda: "ran")},
        printer=FakePrinter(operational=False),
    )
    with request_context():
        response = plugin.on_api_command("run", {"action": "boot"})
    assert response.status_code == 409
    assert response.get_json()["error"] == "Not available while the printer is offline"


def test_run_goes_ahead_when_the_when_does_not_apply(monkeypatch):
    allow(monkeypatch)
    when = {"mode": "never", "states": ["printing"], "effect": "hide"}
    plugin = make_plugin(system_actions=[run_entry(when=when)], plugins={"p": helper_plugin(lambda: "ran")})
    with request_context():
        response = plugin.on_api_command("run", {"action": "boot"})
    assert response.status_code == 200
    assert response.get_json() == {"ok": True, "output": "ran", "error": None}


def test_run_answers_ok_false_with_the_error_when_the_call_fails(monkeypatch):
    allow(monkeypatch)

    def boot():
        raise RuntimeError("boom")

    plugin = make_plugin(system_actions=[run_entry()], plugins={"p": helper_plugin(boot)})
    with request_context():
        body = plugin.on_api_command("run", {"action": "boot"}).get_json()
    assert body == {"ok": False, "output": "", "error": "p: RuntimeError: boom"}


def read_devices(read, **extra):
    return [{"id": "d", "type": "switch", "read": read, "on_pattern": "^on$", "off_pattern": "^off$", **extra}]


def test_status_reads_a_control_through_its_read(monkeypatch):
    allow(monkeypatch)
    plugin = make_plugin(
        devices=read_devices({"plugin": "p", "helper": "get"}),
        plugins={"p": types.SimpleNamespace(exported={"get": lambda: "on"})},
    )
    with request_context():
        body = plugin.on_api_command("status", {"ids": ["d"]}).get_json()
    assert body["results"]["d"] == {"state": "on", "output": "on", "exit": 0, "error": None}


def test_status_runs_a_plain_status_beside_a_read(monkeypatch):
    allow(monkeypatch)
    devices = [
        {"id": "s", "type": "readout", "status": "echo hello"},
        {"id": "r", "type": "readout", "read": {"plugin": "p", "helper": "get"}},
    ]
    plugin = make_plugin(devices=devices, plugins={"p": types.SimpleNamespace(exported={"get": lambda: "x"})})
    with request_context():
        results = plugin.on_api_command("status", {"ids": ["s", "r"]}).get_json()["results"]
    assert results["s"]["state"] == "hello"
    assert results["r"]["state"] == "x"


def test_status_skips_a_live_false_read_only_when_live(monkeypatch):
    allow(monkeypatch)
    calls = []

    def get():
        calls.append(1)
        return "on"

    devices = read_devices({"plugin": "p", "helper": "get", "live": False})
    plugin = make_plugin(devices=devices, plugins={"p": types.SimpleNamespace(exported={"get": get})})
    with request_context():
        live = plugin.on_api_command("status", {"ids": ["d"], "live": True}).get_json()["results"]
        assert live["d"] == {"state": None, "output": "", "exit": None, "error": None, "skipped": True}
        assert calls == []
        polled = plugin.on_api_command("status", {"ids": ["d"]}).get_json()["results"]
    assert polled["d"]["state"] == "on"
    assert calls == [1]


def test_status_reads_an_mqtt_topic_and_keeps_its_subscription_on_the_plugin(monkeypatch):
    allow(monkeypatch)
    subscriptions = []

    def subscribe(topic, callback):
        subscriptions.append((topic, callback))

    plugin = make_plugin(
        devices=read_devices({"mqtt": "printer/power"}),
        plugins={"mqtt": types.SimpleNamespace(exported={"mqtt_subscribe": subscribe})},
    )
    with request_context():
        before = plugin.on_api_command("status", {"ids": ["d"]}).get_json()["results"]["d"]
        subscriptions[0][1]("printer/power", b"on", retained=False, qos=0)
        after = plugin.on_api_command("status", {"ids": ["d"]}).get_json()["results"]["d"]
    assert before["state"] == "unknown"
    assert after["state"] == "on"
    assert [topic for topic, _ in subscriptions] == ["printer/power"]


class Recording(FakePrinter):
    """A FakePrinter that also records the commands the run API sends it."""

    def __init__(self, **flags):
        super().__init__(**flags)
        self.calls = []

    def commands(self, lines, force=False):
        self.calls.append(("commands", list(lines), force))


class Events:
    def __init__(self):
        self.fired = []

    def fire(self, name, payload):
        self.fired.append((name, payload))


def test_run_sends_gcode_and_answers_ok(monkeypatch):
    allow(monkeypatch)
    printer = Recording()
    plugin = make_plugin(system_actions=[run_entry(run={"gcode": ["G28", ""]})], printer=printer)
    with request_context():
        body = plugin.on_api_command("run", {"action": "boot"}).get_json()
    assert body == {"ok": True, "output": "", "error": None}
    assert printer.calls == [("commands", ["G28"], False)]


def test_run_refuses_gcode_while_offline_and_sends_nothing(monkeypatch):
    allow(monkeypatch)
    printer = Recording(operational=False)
    plugin = make_plugin(system_actions=[run_entry(run={"gcode": ["G28"]})], printer=printer)
    with request_context():
        response = plugin.on_api_command("run", {"action": "boot"})
    assert response.status_code == 200
    assert response.get_json() == {"ok": False, "output": "", "error": "The printer is not connected"}
    assert printer.calls == []


def test_run_checks_the_when_first_for_a_builtin_run(monkeypatch):
    allow(monkeypatch)
    printer = Recording(printing=True)
    when = {"mode": "never", "states": ["printing"], "effect": "hide"}
    plugin = make_plugin(system_actions=[run_entry(run={"gcode": ["G28"]}, when=when)], printer=printer)
    with request_context():
        response = plugin.on_api_command("run", {"action": "boot"})
    assert response.status_code == 409
    assert printer.calls == []


def test_run_fires_a_custom_event_through_the_event_manager(monkeypatch):
    allow(monkeypatch)
    events = Events()
    monkeypatch.setattr(octoprint.events, "eventManager", lambda: events)
    entry = run_entry(run={"event": "systemcommandeditor_custom", "payload": {"a": 1}})
    plugin = make_plugin(system_actions=[entry])
    with request_context():
        body = plugin.on_api_command("run", {"action": "boot"}).get_json()
    assert body == {"ok": True, "output": "", "error": None}
    assert events.fired == [("systemcommandeditor_custom", {"a": 1})]


def test_status_reads_the_printer_state_live(monkeypatch):
    allow(monkeypatch)

    class Operating(FakePrinter):
        def get_state_string(self):
            return "Operating"

    plugin = make_plugin(devices=read_devices({"printer": "state"}), printer=Operating())
    with request_context():
        body = plugin.on_api_command("status", {"ids": ["d"], "live": True}).get_json()
    assert body["results"]["d"]["output"] == "Operating"
    assert body["results"]["d"]["exit"] == 0 and body["results"]["d"]["error"] is None


def test_status_reads_temperatures_and_progress(monkeypatch):
    allow(monkeypatch)

    class Hot(FakePrinter):
        def get_current_temperatures(self):
            return {"tool0": {"actual": 210.2, "target": 215.0}, "bed": {"actual": 60, "target": 60}}

        def get_current_data(self):
            return {"progress": {"completion": 42.3}}

    devices = [
        {"id": "t", "type": "readout", "read": {"printer": "temperatures"}},
        {"id": "p", "type": "readout", "read": {"printer": "progress"}, "format": "{value:.0f}%"},
        {"id": "raw", "type": "readout", "read": {"printer": "progress"}},
        {"id": "pair", "type": "readout", "read": {"printer": "temperature", "item": "tool0"},
         "format": "{actual:.0f}/{target:.0f} °C"},
        {"id": "bed", "type": "readout", "read": {"printer": "temperature", "item": "bed", "field": "target"},
         "format": "{value:.0f} °C"},
        {"id": "gone", "type": "readout", "read": {"printer": "temperature", "item": "chamber"},
         "format": "{actual:.0f}/{target:.0f} °C"},
    ]
    plugin = make_plugin(devices=devices, printer=Hot())
    with request_context():
        ids = [device["id"] for device in devices]
        results = plugin.on_api_command("status", {"ids": ids}).get_json()["results"]
    # the joined line of 2.1 still answers for a control saved with it
    assert results["t"]["state"] == "T0 210/215 · Bed 60/60"
    assert results["p"]["state"] == "42%"
    assert results["raw"]["state"] == "42.3"
    assert results["pair"]["state"] == "210/215 °C"
    assert results["bed"]["state"] == "60 °C"
    assert results["gone"]["state"] == "" and results["gone"]["error"] is None


class ValuesPrinter(FakePrinter):
    """A printer that answers every value the values read names: a job, a bed with no target, and a tool."""

    def get_state_string(self):
        return "Printing"

    def get_current_data(self):
        return {"progress": {"completion": 41.2, "printTimeLeft": 885, "printTime": 3900},
                "job": {"file": {"name": "cube.gcode"}}, "currentZ": 12.0}

    def get_current_temperatures(self):
        return {"tool0": {"actual": 210.4, "target": 215.0}, "bed": {"actual": 41.4, "target": None}}


def values_plugin(profile=None, printer=None, devices=()):
    plugin = make_plugin(devices=devices, printer=printer or ValuesPrinter())
    plugin._printer_profile_manager = types.SimpleNamespace(
        get_current_or_default=lambda: profile or {"extruder": {"count": 1}, "heatedBed": True})
    return plugin


def test_values_lists_the_builtin_names_then_every_temperature_name_in_name_order(monkeypatch):
    allow(monkeypatch)
    plugin = values_plugin()
    with request_context():
        rows = plugin.on_api_command("values", {}).get_json()["values"]
    assert [row["name"] for row in rows] == [
        "state", "progress", "time_left", "time_elapsed", "file", "z",
        "temp_bed", "temp_bed_target", "temp_tool0", "temp_tool0_target",
    ]
    by_name = {row["name"]: row for row in rows}
    assert by_name["state"] == {"name": "state", "kind": "text", "now": "Printing", "insert": "{state}"}
    assert by_name["progress"] == {"name": "progress", "kind": "number", "now": "41.2", "insert": "{progress:.0f}"}
    assert by_name["time_left"] == {"name": "time_left", "kind": "text", "now": "14 min", "insert": "{time_left}"}
    assert by_name["time_elapsed"]["now"] == "1 h 05 min"
    assert by_name["file"] == {"name": "file", "kind": "text", "now": "cube.gcode", "insert": "{file}"}
    assert by_name["z"] == {"name": "z", "kind": "number", "now": "12.0", "insert": "{z:.2f}"}
    assert by_name["temp_bed"] == {"name": "temp_bed", "kind": "number", "now": "41.4", "insert": "{temp_bed:.0f}"}
    assert by_name["temp_bed_target"]["now"] == "–"


def test_values_lists_a_profile_heater_the_printer_reports_nothing_for_as_a_dash(monkeypatch):
    allow(monkeypatch)
    profile = {"extruder": {"count": 1}, "heatedBed": True, "heatedChamber": True}
    plugin = values_plugin(profile=profile)
    with request_context():
        rows = {row["name"]: row for row in plugin.on_api_command("values", {}).get_json()["values"]}
    assert rows["temp_chamber"]["now"] == "–" and rows["temp_chamber_target"]["insert"] == "{temp_chamber_target:.0f}"


class ChamberPrinter(FakePrinter):
    """Reports a target-named item and nothing for the chamber heater the profile lists."""

    def get_state_string(self):
        return "Idle"

    def get_current_data(self):
        return {}

    def get_current_temperatures(self):
        return {"chamber_target": {"actual": 20, "target": None}}


def test_the_list_and_a_readout_name_an_unreported_heater_the_same_way(monkeypatch):
    allow(monkeypatch)
    devices = [{"id": "r", "type": "readout", "read": {"printer": "values"},
                "format": "{temp_chamber_target_2:.0f} {temp_chamber_target:.0f}"}]
    plugin = values_plugin(profile={"extruder": {"count": 0}, "heatedChamber": True}, printer=ChamberPrinter(),
                           devices=devices)
    with request_context():
        rows = {row["name"]: row["now"] for row in plugin.on_api_command("values", {}).get_json()["values"]}
        state = plugin.on_api_command("status", {"ids": ["r"]}).get_json()["results"]["r"]["state"]
    # the reported item is named after the heater the profile adds, so the list and the readout agree on it
    assert rows["temp_chamber_target_2"] == "20" and rows["temp_chamber_target"] == "–"
    assert state == "20 –"


class TargetOnlyPrinter(FakePrinter):
    """Reports the target-named item only; the profile's bed heater is the one that gives it its name."""

    def get_state_string(self):
        return "Idle"

    def get_current_data(self):
        return {}

    def get_current_temperatures(self):
        return {"bed_target": {"actual": 20, "target": None}}


def test_the_preview_names_an_item_by_the_profile_heaters_as_the_list_does(monkeypatch):
    allow(monkeypatch)
    # the profile's bed makes the reported bed_target "bed_target_2"; without that heater it would be "bed_target"
    plugin = values_plugin(profile={"extruder": {"count": 0}, "heatedBed": True}, printer=TargetOnlyPrinter())
    with request_context():
        answer = plugin.on_api_command("preview", {"format": "{temp_bed_target_2:.0f}"}).get_json()
    assert answer == {"text": "20", "error": None}


def test_preview_answers_the_text_or_the_refusal_of_a_format_on_the_live_values(monkeypatch):
    allow(monkeypatch)
    plugin = values_plugin()
    with request_context():
        ok = plugin.on_api_command("preview", {"format": "{progress:.0f}% · {time_left} left"}).get_json()
        bad = plugin.on_api_command("preview", {"format": "{state:.0f}"}).get_json()
        unknown = plugin.on_api_command("preview", {"format": "{value}"}).get_json()
    assert ok == {"text": "41% · 14 min left", "error": None}
    assert bad == {"text": "", "error": "{state:.0f}"}
    assert unknown == {"text": "", "error": "{value}"}


def test_status_answers_a_printer_values_readout_by_its_names(monkeypatch):
    allow(monkeypatch)
    devices = [
        {"id": "job", "type": "action", "read": {"printer": "values"}, "format": "{progress:.0f}% · {time_left} left"},
        {"id": "bed", "type": "readout", "read": {"printer": "values"},
         "format": "{temp_bed:.0f}/{temp_bed_target:.0f} °C"},
        {"id": "plain", "type": "readout", "read": {"printer": "values"}},
    ]
    plugin = values_plugin(devices=devices)
    with request_context():
        results = plugin.on_api_command("status", {"ids": ["job", "bed", "plain"]}).get_json()["results"]
    assert results["job"]["state"] == "41% · 14 min left"
    assert results["bed"]["state"] == "41/– °C"
    assert results["plain"]["state"] == ""


def test_presets_api_lists_the_octoprint_group_with_its_six_presets(monkeypatch):
    allow(monkeypatch)
    monkeypatch.setattr(plugin_module, "detect", lambda: [])
    monkeypatch.setattr(plugin_module, "detect_maintenance", lambda env: [])
    plugin = make_plugin()
    plugin._maintenance_env = lambda: {}
    with request_context():
        body = plugin.on_api_command("presets", {}).get_json()
    group = body["plugins"][-1]
    assert group["plugin"] == "octoprint" and group["name"] == "OctoPrint"
    assert [preset["preset"] for preset in group["presets"]] == [
        "octoprint:connection", "octoprint:job", "octoprint:printer", "octoprint:value",
        "octoprint:gcode", "octoprint:event",
    ]


def test_presets_api_offers_the_snapshot_from_classicwebcam_first(monkeypatch):
    allow(monkeypatch)
    monkeypatch.setattr(plugin_module, "detect", lambda: [])
    monkeypatch.setattr(plugin_module, "detect_maintenance", lambda env: [])
    plugin = make_plugin()
    plugin._maintenance_env = lambda: {}
    plugin._settings.config["webcam"] = {"snapshot": "http://printer.local/own"}
    plugin._settings.config["plugins"]["classicwebcam"] = {"snapshot": "http://printer.local/classic"}
    with request_context():
        body = plugin.on_api_command("presets", {}).get_json()
    presets = body["plugins"][-1]["presets"]
    assert presets[-1]["preset"] == "octoprint:snapshot"
    assert presets[-1]["commands"][0]["url"] == "http://printer.local/classic"


def test_presets_api_offers_the_snapshot_from_the_webcam_setting_when_classicwebcam_is_unset(monkeypatch):
    allow(monkeypatch)
    monkeypatch.setattr(plugin_module, "detect", lambda: [])
    monkeypatch.setattr(plugin_module, "detect_maintenance", lambda env: [])
    plugin = make_plugin()
    plugin._maintenance_env = lambda: {}
    plugin._settings.config["webcam"] = {"snapshot": "http://printer.local/own"}
    with request_context():
        body = plugin.on_api_command("presets", {}).get_json()
    assert body["plugins"][-1]["presets"][-1]["commands"][0]["url"] == "http://printer.local/own"


def test_presets_api_has_no_snapshot_preset_without_either_setting(monkeypatch):
    allow(monkeypatch)
    monkeypatch.setattr(plugin_module, "detect", lambda: [])
    monkeypatch.setattr(plugin_module, "detect_maintenance", lambda env: [])
    plugin = make_plugin()
    plugin._maintenance_env = lambda: {}
    with request_context():
        body = plugin.on_api_command("presets", {}).get_json()
    assert "octoprint:snapshot" not in [p["preset"] for p in body["plugins"][-1]["presets"]]


def test_presets_api_skips_a_blank_classicwebcam_snapshot_and_trims_the_one_it_uses(monkeypatch):
    allow(monkeypatch)
    monkeypatch.setattr(plugin_module, "detect", lambda: [])
    monkeypatch.setattr(plugin_module, "detect_maintenance", lambda env: [])
    plugin = make_plugin()
    plugin._maintenance_env = lambda: {}
    plugin._settings.config.setdefault("plugins", {})["classicwebcam"] = {"snapshot": "   "}
    plugin._settings.config["webcam"] = {"snapshot": " http://printer.local/own "}
    with request_context():
        body = plugin.on_api_command("presets", {}).get_json()
    assert body["plugins"][-1]["presets"][-1]["commands"][0]["url"] == "http://printer.local/own"


def psu_group():
    # the PSU Control plugin's group as harvest builds it: one switch with On and Off
    control = {"type": "switch", "name": "Printer power", "icon": "fa-solid fa-plug",
               "read": {"plugin": "psucontrol", "helper": "get_psu_state"}, "on_pattern": "^true$",
               "off_pattern": "^false$"}
    commands = [{"name": "On", "run": {"plugin": "psucontrol", "helper": "turn_psu_on"}, "role": "on"},
                {"name": "Off", "run": {"plugin": "psucontrol", "helper": "turn_psu_off"}, "role": "off"}]
    return {"plugin": "psucontrol", "name": "PSU Control", "presets": [
        {"preset": "psucontrol:psu", "name": "PSU Control", "control": control, "commands": commands}]}


def test_first_start_adds_ready_made_switches_and_commands_after_maintenance(monkeypatch, caplog):
    monkeypatch.setattr(plugin_module.socket, "gethostname", lambda: "atom-octo.local")
    plugin = make_plugin(core=SystemCommandEditorPlugin().get_settings_defaults()["core"])
    with caplog.at_level(logging.INFO, logger="test"):
        plugin._load_sample_presets(
            detector=sample_disk,
            maintenance_detector=lambda: maintenance_listing({}),
            plugin_groups=[psu_group(), octoprint_presets()],
        )
    config = plugin._settings.config["plugins"]["systemcommandeditor"]
    assert [device["id"] for device in config["devices"]] == [
        "host", "octoprint", "disk", "backup_now", "connection", "printer_power",
    ]
    actions = plugin._settings.config["system"]["actions"]
    backup = [preset for preset in maintenance(MAINTENANCE_ENV) if preset["action"] == "backup_now"][0]
    _, backup_run = action_of(backup, set())
    assert actions[2:4] == [{"action": "divider", "name": "Maintenance"}, backup_run]
    assert actions[4:] == [
        {"action": "divider", "name": "Plugin devices"},
        {"action": "connection_connect", "name": "Connect", "run": {"printer": "connect"}, "role": "on",
         "icon": "fa-solid fa-power-off", "icon_color": "#00c800", "group": "connection", "preset": "octoprint:connection"},
        {"action": "connection_disconnect", "name": "Disconnect", "run": {"printer": "disconnect"},
         "role": "off", "icon": "fa-solid fa-power-off", "icon_color": "#c80000", "group": "connection", "preset": "octoprint:connection"},
        {"action": "psu_control_on", "name": "On", "run": {"plugin": "psucontrol", "helper": "turn_psu_on"},
         "role": "on", "group": "printer_power", "preset": "psucontrol:psu"},
        {"action": "psu_control_off", "name": "Off", "run": {"plugin": "psucontrol", "helper": "turn_psu_off"},
         "role": "off", "group": "printer_power", "preset": "psucontrol:psu"},
    ]
    assert ("set", "devices", config["devices"]) in plugin._settings.calls
    assert ("global_set", ["system", "actions"], actions) in plugin._settings.calls
    assert "Added ready-made controls: ['connection', 'printer_power']" in caplog.text


def test_first_start_with_existing_controls_adds_no_ready_made_switches_or_commands(monkeypatch):
    monkeypatch.setattr(plugin_module.socket, "gethostname", lambda: "atom-octo.local")
    existing = [{"id": "mine", "type": "switch", "name": "Mine", "icon": "fa-solid fa-star"}]
    plugin = make_plugin(devices=existing)
    plugin._load_sample_presets(detector=lambda: [], maintenance_detector=lambda: [],
                                plugin_groups=[psu_group(), octoprint_presets()])
    config = plugin._settings.config["plugins"]["systemcommandeditor"]
    ids = [device["id"] for device in config["devices"]]
    assert "connection" not in ids and "printer_power" not in ids
    assert ids == ["host", "octoprint", "mine"]
    assert plugin._settings.config["system"]["actions"] == []


def test_first_start_never_adds_the_connection_twice_when_its_marker_is_already_on_a_control(monkeypatch):
    monkeypatch.setattr(plugin_module.socket, "gethostname", lambda: "atom-octo.local")
    plugin = make_plugin(core=SystemCommandEditorPlugin().get_settings_defaults()["core"])
    # the same OctoPrint group twice: the second connection finds its marker already on the first one's control
    plugin._load_sample_presets(detector=lambda: [], maintenance_detector=lambda: [],
                                plugin_groups=[octoprint_presets(), octoprint_presets()])
    config = plugin._settings.config["plugins"]["systemcommandeditor"]
    connections = [device for device in config["devices"] if device.get("preset") == "octoprint:connection"]
    assert [device["id"] for device in connections] == ["connection"]
    actions = plugin._settings.config["system"]["actions"]
    assert [entry["action"] for entry in actions if entry.get("group") == "connection"] == [
        "connection_connect", "connection_disconnect",
    ]


def test_presets_answer_puts_the_webcam_group_between_harvested_groups_and_octoprint(monkeypatch):
    allow(monkeypatch)
    monkeypatch.setattr(plugin_module, "detect", lambda: [])
    monkeypatch.setattr(plugin_module, "detect_maintenance", lambda env: [])
    monkeypatch.setattr(plugin_module, "webcam_presets", lambda: {"plugin": "webcam", "name": "Webcam services",
                                                                  "presets": []})
    plugin = make_plugin()
    plugin._maintenance_env = lambda: {"octoprint": "x", "basedir": "b", "timelapse": "t", "logs": "l"}
    plugin._plugin_presets = lambda: [psu_group()]
    with request_context():
        body = plugin.on_api_command("presets", {}).get_json()
    assert [group["plugin"] for group in body["plugins"]] == ["psucontrol", "webcam", "octoprint"]


def webcam_one_up(command, timeout=10):
    """Fake runner: only webcamd is installed, and sudo works."""
    if command == "systemctl cat webcamd.service >/dev/null 2>&1" or command == "sudo -n true":
        return 0, "", None
    return 1, "", None


def test_first_start_adds_only_the_available_webcam_switch_with_shell_commands(monkeypatch):
    monkeypatch.setattr(plugin_module.socket, "gethostname", lambda: "atom-octo.local")
    group = webcam_presets(runner=webcam_one_up, cameras_file="/nonexistent/octoprint_cameras")
    group["presets"] = [p for p in group["presets"] if p["preset"] in ("webcam:webcamd", "webcam:ustreamer")]
    assert [p["available"] for p in group["presets"]] == [True, False]
    plugin = make_plugin(core=SystemCommandEditorPlugin().get_settings_defaults()["core"])
    plugin._load_sample_presets(detector=lambda: [], maintenance_detector=lambda: [], plugin_groups=[group])
    config = plugin._settings.config["plugins"]["systemcommandeditor"]
    assert [device["id"] for device in config["devices"]] == ["host", "octoprint", "webcam_webcamd"]
    device = config["devices"][-1]
    assert device["preset"] == "webcam:webcamd"
    assert device["status"] == "systemctl is-active webcamd.service"
    assert device["on_pattern"] == "^active$" and device["off_pattern"] == "^(inactive|failed)$"
    actions = plugin._settings.config["system"]["actions"]
    assert actions == [
        {"action": "divider", "name": "Plugin devices"},
        {"action": "webcam_webcamd_start", "name": "Start", "command": "sudo systemctl start webcamd", "role": "on",
         "icon": "fa-solid fa-power-off", "icon_color": "#00c800", "group": "webcam_webcamd", "preset": "webcam:webcamd"},
        {"action": "webcam_webcamd_stop", "name": "Stop", "command": "sudo systemctl stop webcamd", "role": "off",
         "icon": "fa-solid fa-power-off", "icon_color": "#c80000", "group": "webcam_webcamd", "preset": "webcam:webcamd"},
        {"action": "webcam_webcamd_restart", "name": "Restart", "command": "sudo systemctl restart webcamd",
         "role": "restart", "icon": "fa-solid fa-rotate-right", "group": "webcam_webcamd", "preset": "webcam:webcamd"},
    ]


def test_first_start_default_groups_offer_the_webcam_group(monkeypatch):
    # no groups passed: the default list must include the webcam group, so a real first start offers its switch
    webcam = {"plugin": "webcam", "name": "Webcam services", "presets": [
        {"preset": "webcam:webcamd", "name": "Webcam (webcamd)", "available": True, "note": "",
         "control": {"type": "switch", "name": "Webcam (webcamd)", "icon": "fa-solid fa-video",
                     "status": "systemctl is-active webcamd.service", "on_pattern": "^active$",
                     "off_pattern": "^(inactive|failed)$"},
         "commands": [{"name": "Start", "command": "sudo systemctl start webcamd", "role": "on",
                       "icon": "fa-solid fa-play"}]}]}
    monkeypatch.setattr(plugin_module, "webcam_presets", lambda: webcam)
    monkeypatch.setattr(plugin_module, "octoprint_presets", lambda *args, **kwargs: {"plugin": "octoprint",
                                                                                    "name": "OctoPrint",
                                                                                    "presets": []})
    plugin = make_plugin(core=SystemCommandEditorPlugin().get_settings_defaults()["core"])
    plugin._plugin_presets = lambda: []
    plugin._add_ready_made()
    config = plugin._settings.config["plugins"]["systemcommandeditor"]
    assert [device["id"] for device in config["devices"]] == ["webcam_webcamd"]
    assert config["devices"][0]["status"] == "systemctl is-active webcamd.service"



GRBL_ALARM_ONLY = {"mode": "only", "states": ["Alarm"], "effect": "disable"}


def gated_boot(when_control, read_helper, **extra):
    # a run command in group "grbl", whose control reads through the plugin helper ``read_helper``
    entry = {"action": "boot", "name": "Boot", "run": {"plugin": "p", "helper": "boot"}, "role": "run",
             "group": "grbl", "when_control": when_control, **extra}
    devices = [{"id": "grbl", "type": "action", "name": "Grbl", "read": {"plugin": "p", "helper": "get"}}]
    return entry, devices, read_helper


def control_plugin(calls, read_value=None, read_error=False):
    def boot():
        calls.append("boot")
        return "ran"

    def get():
        if read_error:
            raise RuntimeError("no read")
        return read_value

    return types.SimpleNamespace(exported={"boot": boot, "get": get})


def test_states_answers_the_printer_list_a_helper_list_and_free_for_a_status(monkeypatch):
    allow(monkeypatch)
    plugin = make_plugin(plugins={"p": types.SimpleNamespace(exported={"state_values": lambda: ["A", "B"]})})
    with request_context():
        printer = plugin.on_api_command("states", {"read": {"printer": "state"}}).get_json()
        helper = plugin.on_api_command("states", {"read": {"plugin": "p", "helper": "get"}}).get_json()
        free = plugin.on_api_command("states", {"status": "echo hi"}).get_json()
    assert printer["source"] == "printer" and len(printer["states"]) == 19
    assert helper == {"source": "helper", "states": ["A", "B"]}
    assert free == {"source": "free", "states": []}


def test_states_answers_the_catalog_for_bettergrbl(monkeypatch):
    allow(monkeypatch)
    plugin = make_plugin()
    with request_context():
        body = plugin.on_api_command("states", {"read": {"plugin": "bettergrblsupport", "helper": "state"}}).get_json()
    assert body["source"] == "catalog" and body["states"][0] == "Idle"


def test_states_is_403_without_system_permission(monkeypatch):
    deny(monkeypatch)
    plugin = make_plugin()
    with request_context(), pytest.raises(Forbidden):
        plugin.on_api_command("states", {"read": {"printer": "state"}})


def test_run_answers_409_with_the_control_reason_and_runs_nothing_when_the_word_blocks(monkeypatch):
    allow(monkeypatch)
    calls = []
    entry, devices, _ = gated_boot(GRBL_ALARM_ONLY, None)
    plugin = make_plugin(system_actions=[entry], devices=devices, plugins={"p": control_plugin(calls, "Idle:0")})
    with request_context():
        response = plugin.on_api_command("run", {"action": "boot"})
    assert response.status_code == 409
    assert response.get_json() == {"ok": False, "error": "Not available while Grbl is Idle"}
    assert calls == []


def test_run_reads_the_control_state_when_its_read_is_left_out_of_live_updates(monkeypatch):
    # live false spares the timer only: a run still needs the state its limit is judged against
    allow(monkeypatch)
    calls = []
    entry, devices, _ = gated_boot(GRBL_ALARM_ONLY, None)
    devices[0]["read"]["live"] = False
    plugin = make_plugin(system_actions=[entry], devices=devices, plugins={"p": control_plugin(calls, "Idle:0")})
    with request_context():
        response = plugin.on_api_command("run", {"action": "boot"})
    assert response.status_code == 409
    assert response.get_json() == {"ok": False, "error": "Not available while Grbl is Idle"}
    assert calls == []


def test_run_goes_ahead_when_the_control_word_is_unknown_after_a_read_error(monkeypatch):
    allow(monkeypatch)
    calls = []
    entry, devices, _ = gated_boot(GRBL_ALARM_ONLY, None)
    plugin = make_plugin(system_actions=[entry], devices=devices,
                         plugins={"p": control_plugin(calls, read_error=True)})
    with request_context():
        response = plugin.on_api_command("run", {"action": "boot"})
    assert response.status_code == 200
    assert response.get_json() == {"ok": True, "output": "ran", "error": None}
    assert calls == ["boot"]


def test_run_goes_ahead_when_the_control_word_matches_the_when_control(monkeypatch):
    allow(monkeypatch)
    calls = []
    entry, devices, _ = gated_boot(GRBL_ALARM_ONLY, None)
    plugin = make_plugin(system_actions=[entry], devices=devices, plugins={"p": control_plugin(calls, "alarm:1")})
    with request_context():
        response = plugin.on_api_command("run", {"action": "boot"})
    assert response.status_code == 200
    assert calls == ["boot"]


def test_run_checks_the_printer_when_before_the_control(monkeypatch):
    allow(monkeypatch)
    calls = []
    entry, devices, _ = gated_boot(GRBL_ALARM_ONLY, None, when={"mode": "never", "states": ["printing"],
                                                                 "effect": "disable"})
    plugin = make_plugin(system_actions=[entry], devices=devices, plugins={"p": control_plugin(calls, "Idle")},
                         printer=FakePrinter(printing=True))
    with request_context():
        response = plugin.on_api_command("run", {"action": "boot"})
    assert response.status_code == 409
    assert response.get_json() == {"ok": False, "error": "Not available while the printer is printing"}
    assert calls == []


def test_run_treats_an_errored_control_read_as_unknown_even_when_it_carries_text(monkeypatch):
    # a read that errors can still return text; that text must not decide the control state
    allow(monkeypatch)
    calls = []
    entry, devices, _ = gated_boot(GRBL_ALARM_ONLY, None)
    plugin = make_plugin(system_actions=[entry], devices=devices, plugins={"p": control_plugin(calls, "Idle:0")})
    import octoprint_systemcommandeditor.adapters as adapters
    monkeypatch.setattr(adapters, "run_with_timeout", lambda *args, **kwargs: ("Idle:0", "read failed"))
    with request_context():
        response = plugin.on_api_command("run", {"action": "boot"})
    assert response.status_code == 200
    assert response.get_json() == {"ok": True, "output": "ran", "error": None}
    assert calls == ["boot"]


def test_get_carries_a_link_commands_url_to_the_menu(monkeypatch):
    allow(monkeypatch)
    entry = {"action": "webcam_snapshot", "name": "Webcam snapshot", "url": "http://cam/snap", "icon": "fa-solid fa-camera"}
    plugin = make_plugin(system_actions=[entry])
    with request_context():
        body = plugin.on_api_get(None).get_json()
    assert body["entries"]["webcam_snapshot"]["url"] == "http://cam/snap"
    assert "command" not in body["entries"]["webcam_snapshot"]


def test_get_carries_when_control_on_each_entry_for_the_menu(monkeypatch):
    allow(monkeypatch)
    entry, devices, _ = gated_boot(GRBL_ALARM_ONLY, None)
    plugin = make_plugin(system_actions=[entry], devices=devices, plugins={"p": control_plugin([])})
    with request_context():
        body = plugin.on_api_get(None).get_json()
    assert body["entries"]["boot"]["when_control"] == GRBL_ALARM_ONLY


def test_status_runs_several_plugin_reads_at_once_inside_one_request(monkeypatch):
    # the menu asks for every control at once; reads that run in parallel each need their own copy of the request
    # context, since one copy pushed on two threads at once fails with "created in a different Context"
    allow(monkeypatch)

    class Plug:
        def state(self, n):
            time.sleep(0.2)
            return "on" if flask.request else "off"

    devices = [{"id": "p%d" % n, "type": "switch", "name": "P%d" % n, "on_pattern": "^on$", "off_pattern": "^off$",
                "read": {"plugin": "plug", "method": "state", "args": {"n": n % 2}}} for n in range(4)]
    plugin = make_plugin(devices=devices, plugins={"plug": Plug()})
    with request_context():
        body = plugin.on_api_command("status", {"ids": ["p0", "p1", "p2", "p3"], "live": True}).get_json()
    assert {key: (value["state"], value["error"]) for key, value in body["results"].items()} == {
        "p%d" % n: ("on", None) for n in range(4)}


def test_presets_api_offers_a_temperature_readout_per_profile_heater_and_reported_item(monkeypatch):
    allow(monkeypatch)
    monkeypatch.setattr(plugin_module, "detect", lambda: [])
    monkeypatch.setattr(plugin_module, "detect_maintenance", lambda env: [])

    class Reporting(FakePrinter):
        def get_current_temperatures(self):
            return {"tool0": {"actual": 21, "target": 0}, "humidity": {"actual": 38.0, "target": None}}

    plugin = make_plugin(printer=Reporting())
    plugin._maintenance_env = lambda: {}
    profile = {"extruder": {"count": 1, "sharedNozzle": False}, "heatedBed": True, "heatedChamber": False}
    plugin._printer_profile_manager = types.SimpleNamespace(get_current_or_default=lambda: profile)
    with request_context():
        body = plugin.on_api_command("presets", {}).get_json()
    group = next(g for g in body["plugins"] if g["plugin"] == "octoprint")
    keys = [preset["preset"] for preset in group["presets"] if preset["preset"].startswith("octoprint:temperature:")]
    assert keys == ["octoprint:temperature:tool0", "octoprint:temperature:bed", "octoprint:temperature:humidity"]


def test_presets_api_offers_no_temperature_readout_when_the_profile_cannot_be_read(monkeypatch):
    allow(monkeypatch)
    monkeypatch.setattr(plugin_module, "detect", lambda: [])
    monkeypatch.setattr(plugin_module, "detect_maintenance", lambda env: [])
    plugin = make_plugin()
    plugin._maintenance_env = lambda: {}

    def broken():
        raise RuntimeError("no profile")

    plugin._printer_profile_manager = types.SimpleNamespace(get_current_or_default=broken)
    with request_context():
        body = plugin.on_api_command("presets", {}).get_json()
    group = next(g for g in body["plugins"] if g["plugin"] == "octoprint")
    assert not [p for p in group["presets"] if p["preset"].startswith("octoprint:temperature:")]


def test_migrating_from_v9_gives_a_renamed_progress_control_its_percent_format():
    devices = [{"id": "job", "type": "action", "name": "Renamed by hand", "read": {"printer": "progress"}},
               {"id": "kept", "type": "readout", "read": {"printer": "progress"}, "format": "{value:.2f}"}]
    plugin = make_plugin(devices=devices)
    plugin.on_settings_migrate(10, 9)
    saved = plugin._settings.get(["devices"])
    # v10 gives the percent format and v11 names the value, so both controls end on the progress name
    assert saved[0]["format"] == "{progress:.0f}%" and saved[0]["name"] == "Renamed by hand"
    assert saved[1]["format"] == "{progress:.2f}"


def test_migrating_from_v10_moves_the_printer_readouts_to_the_named_values():
    devices = [
        {"id": "pair", "type": "readout", "read": {"printer": "temperature", "item": "my-sensor"},
         "format": "{actual:.0f}/{target:.0f} °C"},
        {"id": "job", "type": "action", "read": {"printer": "progress"}, "format": "{value:.0f}%"},
        {"id": "state", "type": "readout", "read": {"printer": "state"}, "format": "{value}"},
    ]
    plugin = make_plugin(devices=devices)
    plugin.on_settings_migrate(11, 10)
    saved = plugin._settings.get(["devices"])
    assert saved[0] == {"id": "pair", "type": "readout", "read": {"printer": "values"},
                        "format": "{temp_my_sensor:.0f}/{temp_my_sensor_target:.0f} °C"}
    assert saved[1]["read"] == {"printer": "values"} and saved[1]["format"] == "{progress:.0f}%"
    assert saved[2] == devices[2]


def test_migrating_from_v9_writes_nothing_when_no_control_reads_progress():
    plugin = make_plugin(devices=[{"id": "s", "type": "readout", "status": "echo hi"}])
    plugin.on_settings_migrate(10, 9)
    assert not [call for call in plugin._settings.calls if call[0] in ("set", "global_set")]


class DisabledMqtt:
    """An MQTT plugin that is installed but switched off."""

    def get_plugin_info(self, identifier, require_enabled=True):
        return types.SimpleNamespace(implementation=object(), enabled=False)


def test_offers_reports_mqtt_true_when_installed_and_enabled(monkeypatch):
    allow(monkeypatch)
    plugin = make_plugin(plugins={"mqtt": object()})
    with request_context():
        assert plugin.on_api_command("offers", {}).get_json() == {"mqtt": True}


def test_offers_reports_mqtt_false_when_not_installed(monkeypatch):
    allow(monkeypatch)
    plugin = make_plugin()
    with request_context():
        assert plugin.on_api_command("offers", {}).get_json() == {"mqtt": False}


def test_offers_reports_mqtt_false_when_installed_but_disabled(monkeypatch):
    allow(monkeypatch)
    plugin = make_plugin()
    plugin._plugin_manager = DisabledMqtt()
    with request_context():
        assert plugin.on_api_command("offers", {}).get_json() == {"mqtt": False}


def test_offers_is_denied_without_system_permission(monkeypatch):
    deny(monkeypatch)
    plugin = make_plugin(plugins={"mqtt": object()})
    with request_context(), pytest.raises(Forbidden):
        plugin.on_api_command("offers", {})


def allow_settings(monkeypatch):
    monkeypatch.setattr(Permissions.SETTINGS, "can", lambda: True)


def deny_settings(monkeypatch):
    monkeypatch.setattr(Permissions.SETTINGS, "can", lambda: False)


def refuse_run(*args, **kwargs):
    raise AssertionError("the runner must not run when output is given")


def test_reading_denied_without_settings_permission(monkeypatch):
    allow(monkeypatch)
    deny_settings(monkeypatch)
    plugin = make_plugin()
    with request_context(), pytest.raises(Forbidden):
        plugin.on_api_command("reading", {"device": {"id": "d", "type": "readout", "status": "echo hi"}})


def test_reading_denied_without_system_permission(monkeypatch):
    deny(monkeypatch)
    allow_settings(monkeypatch)
    plugin = make_plugin()
    with request_context(), pytest.raises(Forbidden):
        plugin.on_api_command("reading", {"device": {"id": "d", "type": "readout"}})


def test_reading_device_must_be_an_object(monkeypatch):
    allow(monkeypatch)
    allow_settings(monkeypatch)
    plugin = make_plugin()
    with request_context(), pytest.raises(BadRequest):
        plugin.on_api_command("reading", {"device": "echo hi"})
    with request_context(), pytest.raises(BadRequest):
        plugin.on_api_command("reading", {})


def test_reading_with_given_output_runs_nothing(monkeypatch):
    allow(monkeypatch)
    allow_settings(monkeypatch)
    monkeypatch.setattr(plugin_module, "run_status", refuse_run)
    monkeypatch.setattr(plugin_module, "read_outcome", refuse_run)
    monkeypatch.setattr(plugin_module, "read_builtin", refuse_run)
    plugin = make_plugin()
    switch = {"on_pattern": "^on$", "off_pattern": "^off$", "type": "switch"}
    controls = [
        {"id": "s", "status": "echo on", **switch},
        {"id": "p", "read": {"plugin": "p", "helper": "get"}, **switch},
        {"id": "m", "read": {"mqtt": "printer/power"}, **switch},
    ]
    with request_context():
        for control in controls:
            body = plugin.on_api_command("reading", {"device": control, "output": "on", "exit": 0}).get_json()
            assert body == {"state": "on", "output": "on", "exit": 0, "error": None}
        # a kept output of "" (a command that printed nothing) is still given output: nothing runs for it either
        for control in controls:
            body = plugin.on_api_command("reading", {"device": control, "output": "", "exit": 0}).get_json()
            assert body == {"state": "unknown", "output": "", "exit": 0, "error": None}


def test_reading_without_output_evaluates_a_selector_against_its_choices(monkeypatch):
    allow(monkeypatch)
    allow_settings(monkeypatch)
    plugin = make_plugin(core={"speed": {"group": "sel", "role": "choice", "value": "fast"}})
    device = {"id": "sel", "type": "selector", "status": "echo fast"}
    with request_context():
        given = plugin.on_api_command("reading", {"device": device, "choices": ["fast"]}).get_json()
        saved = plugin.on_api_command("reading", {"device": device}).get_json()
        other = plugin.on_api_command("reading", {"device": device, "choices": ["slow"]}).get_json()
    assert given["state"] == "fast"
    assert saved["state"] == "fast"
    assert other["state"] == "unknown"


def test_reading_given_output_is_cut_to_200_and_the_state_reads_past_it(monkeypatch):
    allow(monkeypatch)
    allow_settings(monkeypatch)
    plugin = make_plugin()
    device = {
        "id": "sw", "type": "switch", "status": "cmd",
        "on_pattern": '"relay_state": ?1', "off_pattern": '"relay_state": ?0',
    }
    text = "a" * 250 + '"relay_state":1'
    with request_context():
        body = plugin.on_api_command("reading", {"device": device, "output": text}).get_json()
    assert body["state"] == "on"
    assert body["output"] == "a" * 200
    assert body["exit"] is None
    assert body["error"] is None


def test_reading_answer_has_exactly_four_keys(monkeypatch):
    allow(monkeypatch)
    allow_settings(monkeypatch)
    plugin = make_plugin()
    with request_context():
        body = plugin.on_api_command("reading", {"device": {"id": "d", "type": "readout"}, "output": "x"}).get_json()
    assert set(body) == {"state", "output", "exit", "error"}


def test_reading_control_with_no_status_and_no_read_answers_none(monkeypatch):
    allow(monkeypatch)
    allow_settings(monkeypatch)
    plugin = make_plugin()
    with request_context():
        body = plugin.on_api_command("reading", {"device": {"id": "d", "type": "switch"}}).get_json()
    assert body == {"state": None, "output": "", "exit": None, "error": None}


def test_reading_runs_a_status_command_when_no_output(monkeypatch):
    allow(monkeypatch)
    allow_settings(monkeypatch)
    plugin = make_plugin()
    with request_context():
        body = plugin.on_api_command(
            "reading", {"device": {"id": "ro", "type": "readout", "status": "echo hello"}}
        ).get_json()
    assert body == {"state": "hello", "output": "hello", "exit": 0, "error": None}


def test_reading_runs_a_plugin_read_when_no_output_even_when_not_live(monkeypatch):
    allow(monkeypatch)
    allow_settings(monkeypatch)
    plugin = make_plugin(
        devices=[],
        plugins={"p": types.SimpleNamespace(exported={"get": lambda: "on"})},
    )
    device = {"id": "d", "type": "switch", "read": {"plugin": "p", "helper": "get", "live": False}, "on_pattern": "^on$"}
    with request_context():
        body = plugin.on_api_command("reading", {"device": device}).get_json()
    assert body["state"] == "on"


def test_reading_choices_given_beat_saved_commands(monkeypatch):
    allow(monkeypatch)
    allow_settings(monkeypatch)
    core = {"speed": {"group": "sel", "role": "choice", "value": "fast"}}
    plugin = make_plugin(core=core)
    device = {"id": "sel", "type": "selector"}
    with request_context():
        saved = plugin.on_api_command("reading", {"device": device, "output": "fast", "exit": 0}).get_json()
        given = plugin.on_api_command(
            "reading", {"device": device, "output": "fast", "exit": 0, "choices": ["slow"]}
        ).get_json()
        only_given = plugin.on_api_command(
            "reading", {"device": {"id": "other", "type": "selector"}, "output": "fast", "choices": ["fast"]}
        ).get_json()
    assert saved["state"] == "fast"
    assert given["state"] == "unknown"
    assert only_given["state"] == "fast"


def test_reading_nameless_selector_has_no_saved_choices(monkeypatch):
    allow(monkeypatch)
    allow_settings(monkeypatch)
    actions = [{"action": "fast", "role": "choice", "value": "fast"}]
    plugin = make_plugin(system_actions=actions)
    with request_context():
        body = plugin.on_api_command("reading", {"device": {"type": "selector"}, "output": "fast"}).get_json()
    assert body["state"] == "unknown"


# --- what goes to octoprint.log ---

SECRET = "hunter2"


def logged(caplog):
    lines = [(record.levelname, record.getMessage()) for record in caplog.records if record.name == "test"]
    caplog.clear()
    return lines


def run_logged(monkeypatch, caplog, action="boot", **given):
    allow(monkeypatch)
    plugin = make_plugin(**given)
    with caplog.at_level(logging.INFO, logger="test"), request_context():
        try:
            plugin.on_api_command("run", {"action": action})
        except (NotFound, BadRequest):
            pass
    return logged(caplog)


def test_a_run_logs_its_command_and_never_what_it_sends_or_answers(monkeypatch, caplog):
    entry = run_entry(run={"plugin": "p", "helper": "boot", "args": {"password": SECRET}})
    plugins = {"p": helper_plugin(lambda password: "token " + password)}
    assert run_logged(monkeypatch, caplog, system_actions=[entry], plugins=plugins) == [("INFO", "Ran 'boot'")]


def test_a_failed_run_logs_the_error_the_page_shows(monkeypatch, caplog):
    def boot():
        raise RuntimeError("boom")

    lines = run_logged(monkeypatch, caplog, system_actions=[run_entry()], plugins={"p": helper_plugin(boot)})
    assert lines == [("WARNING", "Could not run 'boot': p: RuntimeError: boom")]


def test_a_run_that_is_refused_logs_why(monkeypatch, caplog):
    when = {"mode": "never", "states": ["printing"], "effect": "hide"}
    lines = run_logged(monkeypatch, caplog, system_actions=[run_entry(when=when)], printer=FakePrinter(printing=True))
    assert lines == [("INFO", "Refused to run 'boot': Not available while the printer is printing")]


def test_a_run_the_control_refuses_logs_why(monkeypatch, caplog):
    entry = run_entry(group="d", when_control={"mode": "never", "states": ["off"], "effect": "disable"})
    devices = [{"id": "d", "name": "Lamp", "type": "switch", "status": "echo off", "off_pattern": "^off$"}]
    lines = run_logged(monkeypatch, caplog, system_actions=[entry], devices=devices)
    assert lines == [("INFO", "Refused to run 'boot': Not available while Lamp is off")]


def test_a_run_of_an_unknown_id_logs_it_on_one_line(monkeypatch, caplog):
    lines = run_logged(monkeypatch, caplog, action="x\nINFO - fake", system_actions=[run_entry()])
    assert lines == [("INFO", r"Refused to run 'x\nINFO - fake': no saved command with that id runs through this plugin")]


def test_a_run_of_an_unknown_kind_logs_it(monkeypatch, caplog):
    lines = run_logged(monkeypatch, caplog, system_actions=[run_entry(run={"helper": "boot"})])
    assert lines == [("WARNING", "Could not run 'boot': unsupported run kind")]


def test_a_control_that_cannot_be_read_is_logged_once_until_it_changes(monkeypatch, caplog):
    allow(monkeypatch)
    answers = iter([(None, "", "timeout"), (None, "", "timeout"), (None, "", "gone"), (0, SECRET, None), (0, SECRET, None),
                    (None, "", "gone")])
    monkeypatch.setattr(plugin_module, "run_status", lambda command, timeout: next(answers))
    plugin = make_plugin(devices=[{"id": "d", "type": "readout", "status": "cat " + SECRET}, {"id": "bare", "type": "switch"}])
    seen = []
    with caplog.at_level(logging.INFO, logger="test"), request_context():
        for _ in range(6):
            plugin.on_api_command("status", {"ids": ["d", "bare", "not saved"], "live": True})
            seen.append(logged(caplog))
    assert seen == [
        [("WARNING", "Could not read control 'd': timeout")],
        [],
        [("WARNING", "Could not read control 'd': gone")],
        [("INFO", "Control 'd' reads again")],
        [],
        [("WARNING", "Could not read control 'd': gone")],
    ]


def test_debug_names_each_request_and_read_and_never_a_command_or_its_output(monkeypatch, caplog):
    allow(monkeypatch)
    monkeypatch.setattr(Permissions.SETTINGS, "can", lambda: True)
    device = {"id": "d", "type": "readout", "status": "echo " + SECRET}
    # a control with nothing to read, and one the page did not ask for, leave no line
    others = [{"id": "bare", "type": "switch"}, {"id": "not asked", "type": "readout", "status": "echo x"}]
    plugin = make_plugin(devices=[device] + others)
    with caplog.at_level(logging.DEBUG, logger="test"), request_context():
        plugin.on_api_get(None)
        plugin.on_api_command("status", {"ids": ["d", "bare"]})
        plugin.on_api_command("reading", {"device": device})
    assert logged(caplog) == [
        ("DEBUG", "Answering the menu's request"),
        ("DEBUG", "Answering a status request"),
        ("DEBUG", "Read control 'd': exit 0, error None"),
        ("DEBUG", "Answering a reading request"),
        ("DEBUG", "Tested a reading of control 'd': exit 0, error None"),
    ]


def test_debug_says_which_permission_a_refused_request_lacked(monkeypatch, caplog):
    plugin = make_plugin()
    with caplog.at_level(logging.DEBUG, logger="test"), request_context():
        deny(monkeypatch)
        with pytest.raises(Forbidden):
            plugin.on_api_get(None)
        with pytest.raises(Forbidden):
            plugin.on_api_command("status", {"ids": []})
        allow(monkeypatch)
        monkeypatch.setattr(Permissions.SETTINGS, "can", lambda: False)
        with pytest.raises(Forbidden):
            plugin.on_api_command("reading", {"device": {}})
    assert logged(caplog) == [
        ("DEBUG", "Refused the menu's request: the user lacks the System permission"),
        ("DEBUG", "Refused a status request: the user lacks the System permission"),
        ("DEBUG", "Answering a reading request"),
        ("DEBUG", "Refused a reading request: the user lacks the Settings permission"),
    ]


def test_startup_logs_whether_it_adds_the_sample_controls(monkeypatch, caplog):
    monkeypatch.setattr(plugin_module.threading, "Thread", lambda target, daemon: types.SimpleNamespace(start=lambda: None))
    plugin = make_plugin()
    with caplog.at_level(logging.DEBUG, logger="test"):
        plugin.on_after_startup()
        plugin._settings.config["plugins"]["systemcommandeditor"]["presets_loaded"] = True
        plugin.on_after_startup()
    assert logged(caplog) == [("DEBUG", "Adding the sample controls in the background"),
                              ("DEBUG", "An earlier start added the sample controls")]


def test_a_first_start_that_fails_is_logged_and_tried_again(caplog):
    plugin = make_plugin()

    def broken():
        raise RuntimeError("no disk")

    plugin._load_sample_presets = broken
    plugin._first_start()
    (record,) = [record for record in caplog.records if record.name == "test"]
    assert record.levelname == "ERROR" and "no disk" in caplog.text
    assert record.getMessage() == "Could not add the sample controls. The next start tries again"
    assert not plugin._settings.get_boolean(["presets_loaded"])


@pytest.mark.parametrize("current, name", [(None, "none"), (10, "10")])
def test_a_settings_migration_names_both_versions(caplog, tmp_path, current, name):
    plugin = make_plugin()
    plugin.get_plugin_data_folder = lambda: str(tmp_path)
    plugin._settings.remove = lambda path: None
    with caplog.at_level(logging.INFO, logger="test"):
        plugin.on_settings_migrate(11, current)
    assert logged(caplog)[0] == ("INFO", "Bringing the settings from version %s to 11" % name)
