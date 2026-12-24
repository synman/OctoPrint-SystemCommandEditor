"""The logging this plugin owes, read from its real source and proven on the real plugin. Nothing drives a machine.

OctoPrint owns the log file, its rotation and the level of every plugin logger (Settings > Logging), so the
plugin must leave all three alone: no handler, no setLevel, no logging setup, no disable, no logger cut off.
The switch is the level of the plugin's own logger. What is left to the plugin is read by `log_reader.py`,
copied whole from the testing kit.

Each allowance names its reason on the same line. A reason that starts with FINDING: is a gap in the plugin
that nobody has ruled on: it is listed here so it shows, not because it is right. A red here is fixed in the
plugin, never by a new entry here without the owner's reason.
"""

import ast
import logging
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

import log_reader  # noqa: E402

PACKAGE = "octoprint_systemcommandeditor"
FILES = sorted(str(p.relative_to(ROOT)) for p in (ROOT / PACKAGE).rglob("*.py"))
INIT = PACKAGE + "/__init__.py"
ADAPTERS = PACKAGE + "/adapters.py"
CONVERT = PACKAGE + "/convert.py"
PRESETS = PACKAGE + "/presets.py"
STATUS = PACKAGE + "/status.py"

# Files with no logger of their own. path: reason.
NO_LOGGER_NEEDED = {
    INIT: "logs through self._logger, the plugin logger OctoPrint injects",
    CONVERT: "pure rules that rewrite settings lists; the plugin logs each change it makes with them",
    ADAPTERS: "hands each error back, and the plugin logs it with the id of the command or control it belongs to",
    STATUS: "hands the exit code and the error back, a timeout included, and the plugin logs them with the control's id",
}
# Callbacks that write no line. function: reason.
FIXED_ANSWER = "answers fixed data, nothing happens that a line could report"
QUIET_CALLBACKS = {
    "get_settings_defaults": FIXED_ANSWER,
    "get_settings_version": FIXED_ANSWER,
    "get_api_commands": FIXED_ANSWER,
    "is_api_protected": FIXED_ANSWER,
    "is_template_autoescaped": FIXED_ANSWER,
    "get_template_configs": FIXED_ANSWER,
    "get_assets": FIXED_ANSWER,
    "get_update_information": FIXED_ANSWER,
    "store": "the MQTT message callback: a busy topic would flood the log, and a payload can hold a secret",
}
# Except blocks that write no line. "path function": (a piece of the fallback the block still holds, the owner's reason).
PARSE = "value parsing with a stated fallback"
HANDED_BACK = "hands the error text back to its caller"
SILENT_BY_DESIGN = {
    INIT + " _status_timeout": ("return 10", PARSE),
    ADAPTERS + " parsed": ("return body", PARSE),
    ADAPTERS + " run_with_timeout": ("'timed out'", HANDED_BACK),
    ADAPTERS + " mqtt_field": ("return payload", PARSE),
    CONVERT + " _refused_field": ("return True", PARSE),
    CONVERT + " _rename_fields": ("return None", PARSE),
    PRESETS + " _deploy_cameras": ("return []", "no readable octoprint_deploy file means no cameras"),
    STATUS + " _kill_group": ("pass", "the process is already gone"),
    STATUS + " run_status": ("'timeout'", HANDED_BACK),
    STATUS + " _temperature_pair": ("return None", PARSE),
    STATUS + " format_value": ("value = text", PARSE),
    STATUS + " format_value #2": ("return text", PARSE),
    STATUS + " _value_field": ("return None", PARSE),
    STATUS + " format_values": ("pattern[start:]", PARSE),
    STATUS + " _values_text": ("return ''", PARSE),
    STATUS + " _switch": ("return 'unknown'", PARSE),
}
# Functions that leave the process with no line of their own. "path function": reason.
QUIET_OUTSIDE_CALLS = {
    STATUS + " run_status": "the plugin logs the outcome with the control's id; the command text can hold a secret",
}
# The reason the plugin has no DEBUG call, when it has none.
DEBUG_DETAIL = ""


def tree(name):
    return ast.parse((ROOT / name).read_text(encoding="utf-8"))


def calls_of(name):
    return log_reader.log_calls(tree(name))


def numbered(found):
    """Each "path:line function" finding as (key, line): "path function", then " #2" for the next of that name."""
    out, seen = [], {}
    for item in found:
        where, _, function = item.partition(" ")
        path, _, line = where.rpartition(":")
        key = "%s %s" % (path, function)
        seen[key] = seen.get(key, 0) + 1
        out.append((key if seen[key] == 1 else "%s #%d" % (key, seen[key]), int(line)))
    return out


def definitions():
    for name in FILES:
        for node in ast.walk(tree(name)):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                yield name, node


def callbacks():
    """Every function something outside the plugin calls, as name: (path, node). Read from the real class and code."""
    import octoprint_systemcommandeditor as plugin_module

    cls = plugin_module.SystemCommandEditorPlugin
    inherited = {name for base in cls.__mro__[1:] if base is not object for name in vars(base)}
    names = {name for name in vars(cls) if name in inherited and not name.startswith("__") and callable(vars(cls)[name])}
    names.add("is_api_protected")  # the first 1.11 releases have no such mixin method, so their classes do not name it
    plugin_module.__plugin_load__()
    names |= {hook.__name__ for hook in plugin_module.__plugin_hooks__.values()}
    for _path, node in definitions():
        for call in (n for n in ast.walk(node) if isinstance(n, ast.Call)):
            called = ast.unparse(call.func)
            if called == "threading.Thread":
                names |= {k.value.attr for k in call.keywords if k.arg == "target"}
            elif called == "subscribe":
                # the callback handed to the mqtt plugin: the function its maker method returns
                maker = call.args[1].func.attr
                made = next(n for _p, n in definitions() if n.name == maker)
                names |= {n.name for n in ast.walk(made) if isinstance(n, ast.FunctionDef) and n is not made}
    found = {}
    for path, node in definitions():
        if node.name in names:
            assert node.name not in found, "two functions share a callback's name: " + node.name
            found[node.name] = (path, node)
    assert set(found) == names, names - set(found)
    return found


# --- static: read from disk -----------------------------------------------------------------------


def test_the_reader_sees_the_plugin():
    # de-vacuum: with no files, or a reader that sees no call, every check below would pass on nothing
    assert {INIT, ADAPTERS, CONVERT, PRESETS, STATUS} <= set(FILES)
    assert sum(len(calls_of(name)) for name in FILES) >= 15


def test_the_plugin_leaves_level_handler_setup_and_file_to_octoprint():
    assert log_reader.set_level_calls(ROOT, FILES) == []
    assert log_reader.handler_setups(ROOT, FILES) == []
    assert log_reader.setups(ROOT, FILES) == []
    assert log_reader.disable_calls(ROOT, FILES) == []
    assert log_reader.propagate_off(ROOT, FILES) == []


def test_bounded_the_plugin_opens_no_log_file():
    assert log_reader.log_files(ROOT, FILES) == []
    assert log_reader.unbounded_sinks(ROOT, FILES) == []


def test_nothing_prints_and_no_log_call_builds_its_text_early():
    assert log_reader.prints(ROOT, FILES) == []
    assert log_reader.eager_log_calls(ROOT, FILES) == []


def test_every_callback_writes_a_line_or_is_allowed_with_a_reason():
    found = callbacks()
    # de-vacuum: one of each kind the search has to find
    assert {"on_api_command", "get_update_information", "_first_start", "store"} <= set(found)
    quiet = []
    for name, (path, node) in found.items():
        if not any(node.lineno <= call.lineno <= node.end_lineno for call in calls_of(path)):
            quiet.append(name)
    assert sorted(quiet) == sorted(QUIET_CALLBACKS)


def test_an_except_block_writes_a_line_or_is_allowed_with_a_reason():
    found = numbered(log_reader.unlogged_handlers(ROOT, FILES))
    assert sorted(key for key, _line in found) == sorted(SILENT_BY_DESIGN)


def test_a_caught_fault_is_logged_at_warning_or_above():
    """The detail is off by default, so a fault written at DEBUG or INFO is a fault nobody sees."""
    low, seen = [], 0
    for name in FILES:
        parsed = tree(name)
        inside = {id(n) for h in ast.walk(parsed) if isinstance(h, ast.ExceptHandler) for s in h.body for n in ast.walk(s)}
        for call in log_reader.log_calls(parsed):
            if id(call) in inside:
                seen += 1
                if call.func.attr not in ("warning", "error", "exception", "critical"):
                    low.append("%s:%d" % (name, call.lineno))
    assert seen >= 3, "the scan saw too few lines in except blocks"
    assert low == []


def test_a_call_that_leaves_the_process_writes_a_line_or_is_allowed_with_a_reason():
    found = numbered(log_reader.unlogged_outside_calls(ROOT, FILES))
    assert sorted(key for key, _line in found) == sorted(QUIET_OUTSIDE_CALLS)


def test_a_module_has_a_logger_or_is_allowed_with_a_reason():
    assert sorted(log_reader.modules_without_logger(ROOT, FILES)) == sorted(NO_LOGGER_NEEDED)


def test_debug_detail_exists_or_is_listed():
    debug = [c for name in FILES for c in calls_of(name) if c.func.attr == "debug"]
    assert bool(debug) != bool(DEBUG_DETAIL), "a DEBUG call was added: empty DEBUG_DETAIL, or it was never listed"


def test_every_allowance_is_still_true():
    found = callbacks()
    for name, reason in QUIET_CALLBACKS.items():
        if reason == FIXED_ANSWER:
            body = found[name][1].body
            assert len(body) == 1 and isinstance(body[0], ast.Return), name
            assert not any(isinstance(n, ast.Call) for n in ast.walk(body[0])), name
    for key, line in numbered(log_reader.unlogged_handlers(ROOT, FILES)):
        path = key.split(" ")[0]
        block = next(n for n in ast.walk(tree(path)) if isinstance(n, ast.ExceptHandler) and n.lineno == line)
        assert SILENT_BY_DESIGN[key][0] in "\n".join(ast.unparse(s) for s in block.body), key
    imported = {a.name for n in ast.walk(tree(CONVERT)) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    assert imported == {"string"}, "convert.py is no longer pure rules"


# --- the real plugin: effective, switchable -------------------------------------------------------

LEGACY = [{"action": "lamp", "name": "Lamp", "command": "true"}]
# What one upgrade from the oldest settings does, as the lines name it.
UPGRADE_LINES = ("Saved the system commands as they were before conversion", "Converted system commands: 1 commands")


class Settings:
    """The parts of PluginSettings the calls here use, over plain dicts."""

    def __init__(self, actions=()):
        self.own = {"actions": [dict(a) for a in actions]}
        self.shared = {}

    def get(self, path, merged=False):
        return self.own.get(path[0])

    def set(self, path, value):
        self.own[path[0]] = value

    def remove(self, path):
        self.own.pop(path[0], None)

    def global_get(self, path):
        return self.shared.get(tuple(path))

    def global_set(self, path, value):
        self.shared[tuple(path)] = value

    def save(self):
        pass


def plugin_id():
    """The identifier OctoPrint loads the plugin under, from the manifest's entry point."""
    lines = (ROOT / "pyproject.toml").read_text(encoding="utf-8").splitlines()
    entry = lines[lines.index('[project.entry-points."octoprint.plugin"]') + 1]
    name, _, module = entry.partition("=")
    assert module.strip().strip('"') == PACKAGE
    return name.strip()


class Lines(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.NOTSET)
        self.records = []

    def emit(self, record):
        self.records.append(record)

    def take(self):
        out = [(r.levelno, r.getMessage()) for r in self.records]
        self.records.clear()
        return out


@contextmanager
def plugin_logger():
    """The logger OctoPrint gives the plugin, with what a handler on it receives. Its level is put back."""
    logger = logging.getLogger("octoprint.plugins." + plugin_id())
    lines, was = Lines(), logger.level
    logger.addHandler(lines)
    try:
        yield logger, lines
    finally:
        logger.removeHandler(lines)
        logger.setLevel(was)


def running_plugin(logger, data_folder):
    import octoprint_systemcommandeditor as plugin_module

    plugin = plugin_module.SystemCommandEditorPlugin()
    plugin._logger = logger
    plugin.get_plugin_data_folder = lambda: str(data_folder)
    return plugin


def upgrade(plugin):
    plugin._settings = Settings(LEGACY)
    plugin.on_settings_migrate(plugin.get_settings_version(), None)


def said(lines, level, start):
    return any(number == level and text.startswith(start) for number, text in lines)


def test_effective_at_debug_an_upgrade_names_what_it_did(tmp_path):
    with plugin_logger() as (logger, lines):
        logger.setLevel(logging.DEBUG)
        upgrade(running_plugin(logger, tmp_path))
        written = lines.take()
    for start in UPGRADE_LINES:
        assert said(written, logging.INFO, start), (start, written)
    backup = next(tmp_path.glob("pre-2.0-backup-*.yaml"))
    assert any(str(backup) in text for _level, text in written)


# Each settings step of an upgrade: the rule it calls, how many lists the rule hands back, and its line.
SETTINGS_STEPS = {
    "_progress_format": ("progress_format", 1, "Gave the job progress controls the percent format"),
    "_printer_values_formats": ("printer_values_formats", 1, "Moved the printer readouts to the named printer values"),
    "_role_icons": ("role_icons", 1, "Gave the On and Off switch commands the toggle icons"),
    "_power_icons": ("power_icons", 1, "Gave the On and Off switch commands the power icon in green and red"),
    "_retained_publish": ("retained_publish", 1, "Made the MQTT publish commands non-retained"),
    "_live_plug_reads": ("live_plug_reads", 1, "Put the TP-Link and Tasmota plug reads back in live updates"),
    "_link_devices": ("link_devices", 2, "Turned the link controls into standalone link commands"),
    "_mark_presets": ("mark_presets", 2, "Marked the presets already in use, so the picker can track them by id"),
    "_place_readouts": ("place_readouts", 2, "Placed readouts in the custom commands list"),
}


@pytest.mark.parametrize("changed", [True, False])
@pytest.mark.parametrize("step", SETTINGS_STEPS)
def test_effective_a_settings_step_says_what_it_changed_and_is_quiet_when_it_changed_nothing(
    tmp_path, monkeypatch, step, changed
):
    import octoprint_systemcommandeditor as plugin_module

    rule, lists, line = SETTINGS_STEPS[step]
    monkeypatch.setattr(plugin_module, rule, lambda *given: ([],) * lists + (changed,))
    with plugin_logger() as (logger, lines):
        logger.setLevel(logging.INFO)
        plugin = running_plugin(logger, tmp_path)
        plugin._settings = Settings()
        getattr(plugin, step)()
        assert lines.take() == ([(logging.INFO, line)] if changed else [])


def test_effective_a_first_start_names_what_it_added(tmp_path):
    with plugin_logger() as (logger, lines):
        logger.setLevel(logging.DEBUG)
        plugin = running_plugin(logger, tmp_path)
        plugin._settings = Settings()
        preset = {"id": "p", "sample": True, "available": True}
        import octoprint_systemcommandeditor as plugin_module

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(plugin_module, "sample_devices", lambda found: [])
            patch.setattr(plugin_module, "system_switches", lambda host: [])
            patch.setattr(plugin_module, "action_of", lambda found, ids: ({"id": "d1"}, {"action": "clean_logs"}))
            plugin._load_sample_presets(lambda: [], lambda: [preset], [])
        written = lines.take()
    assert said(written, logging.INFO, "Added sample devices"), written
    assert said(written, logging.INFO, "Added maintenance commands: ['clean_logs']"), written


def test_an_info_line_is_written_at_octoprints_own_default_levels(tmp_path, monkeypatch):
    """OctoPrint starts with the root at WARNING and `octoprint` at INFO, and sets no level on the plugin's logger. A
    logger whose name is not under `octoprint` would lose every INFO line there."""
    import octoprint_systemcommandeditor.presets as presets

    with plugin_logger() as (logger, lines):
        monkeypatch.setattr(logging.getLogger(), "level", logging.WARNING)
        monkeypatch.setattr(logging.getLogger("octoprint"), "level", logging.INFO)
        monkeypatch.setattr(logging.getLogger("octoprint.plugins"), "level", logging.NOTSET)
        logger.setLevel(logging.NOTSET)
        try:
            upgrade(running_plugin(logger, tmp_path))
            written = lines.take()
            assert all(said(written, logging.INFO, start) for start in UPGRADE_LINES), written
            assert not logger.isEnabledFor(logging.DEBUG)
            assert presets._logger is logger, "the module logger of presets.py is not the plugin's own"
        finally:
            logging.root.manager._clear_cache()


def test_switchable_the_detail_flips_on_and_off_on_one_running_plugin(tmp_path):
    with plugin_logger() as (logger, lines):
        plugin = running_plugin(logger, tmp_path)
        for level, detail in ((logging.WARNING, False), (logging.DEBUG, True), (logging.WARNING, False)):
            logger.setLevel(level)
            upgrade(plugin)
            written = lines.take()
            assert said(written, logging.INFO, UPGRADE_LINES[1]) is detail, (level, written)


class Broken:
    """A printer profile manager and a plugin manager whose calls fail."""

    def get_current_or_default(self):
        raise RuntimeError("profile store gone")

    def get_helpers(self, plugin, *names):
        def state_values():
            raise RuntimeError("helper broke")

        return {"state_values": state_values}


@pytest.mark.parametrize("level", [logging.DEBUG, logging.INFO, logging.WARNING])
def test_switchable_no_level_of_the_switch_hides_a_fault(tmp_path, level):
    import octoprint_systemcommandeditor as plugin_module

    with plugin_logger() as (logger, lines):
        logger.setLevel(level)
        plugin = running_plugin(logger, tmp_path / "not-there")
        plugin._printer_profile_manager = Broken()
        assert plugin._heaters() == []
        # presets.py has its own module logger: it must be the same one the switch moves
        plugin_module.state_list({"plugin": "other", "api": "x"}, Broken())
        plugin._backup(LEGACY, [])
        written = lines.take()
    assert said(written, logging.ERROR, "Could not list the temperature items"), written
    assert said(written, logging.WARNING, "The state_values helper of other failed"), written
    assert said(written, logging.ERROR, "Could not save a backup of the system commands"), written


def test_a_conversion_that_would_lose_commands_says_so_at_error(tmp_path, monkeypatch):
    import octoprint_systemcommandeditor as plugin_module

    monkeypatch.setattr(plugin_module, "convert", lambda system, legacy: ([], {}))
    with plugin_logger() as (logger, lines):
        logger.setLevel(logging.WARNING)
        plugin = running_plugin(logger, tmp_path)
        plugin._settings = Settings()
        plugin._settings.shared[("system", "actions")] = LEGACY
        plugin._convert_legacy_commands()
        written = lines.take()
    assert said(written, logging.ERROR, "Not converting system commands"), written
