import json
import os
import shlex
import sys
import time

import pytest

from octoprint_systemcommandeditor.status import (
    check_devices,
    evaluate,
    format_value,
    format_values,
    result_of,
    run_status,
    temp_token,
    temp_tokens,
    time_text,
)


def switch(**extra):
    return dict({"id": "dev", "type": "switch", "status": "x"}, **extra)


def test_switch_on_pattern_matches():
    assert evaluate(switch(on_pattern="ON"), [], 0, "state ON", None) == "on"


def test_switch_off_pattern_matches():
    assert evaluate(switch(off_pattern="OFF"), [], 0, "state OFF", None) == "off"


def test_switch_pattern_set_but_no_match_is_unknown():
    assert evaluate(switch(on_pattern="ON"), [], 0, "nothing", None) == "unknown"


def test_switch_off_pattern_set_but_no_match_is_unknown():
    assert evaluate(switch(off_pattern="OFF"), [], 0, "nothing", None) == "unknown"


def test_switch_without_patterns_exit_zero_is_on():
    assert evaluate(switch(), [], 0, "", None) == "on"


def test_switch_without_patterns_other_exit_is_off():
    assert evaluate(switch(), [], 3, "", None) == "off"


def test_switch_invalid_regex_is_unknown():
    assert evaluate(switch(on_pattern="(["), [], 0, "anything", None) == "unknown"


def test_error_is_unknown():
    assert evaluate(switch(), [], 0, "", "boom") == "unknown"


def test_selector_matching_choice_returns_it():
    device = {"id": "sel", "type": "selector"}
    assert evaluate(device, ["slow", "fast"], 0, "  fast \n", None) == "fast"


def test_selector_not_in_choices_is_unknown():
    device = {"id": "sel", "type": "selector"}
    assert evaluate(device, ["slow", "fast"], 0, "medium", None) == "unknown"


def test_readout_returns_first_line():
    device = {"id": "ro", "type": "readout"}
    assert evaluate(device, [], 0, "first\nsecond", None) == "first"


def test_readout_empty_output_is_empty_string():
    device = {"id": "ro", "type": "readout"}
    assert evaluate(device, [], 0, "", None) == ""


def test_unknown_type_is_none():
    assert evaluate({"id": "x", "type": "other"}, [], 0, "out", None) is None


def test_run_status_success():
    assert run_status("echo hi") == (0, "hi", None)


def test_run_status_exit_code():
    assert run_status("exit 3") == (3, "", None)


def test_run_status_timeout():
    assert run_status("sleep 2", timeout=0.3) == (None, "", "timeout")


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_run_status_timeout_leaves_no_process_behind(tmp_path):
    # The background sleep's pid is written to a file, so the check tracks that exact process
    # rather than searching the process table, which would also match this test's own shell.
    pidfile = tmp_path / "pid"
    command = f"sleep 7.7713 & echo $! > {shlex.quote(str(pidfile))}; wait"
    assert run_status(command, timeout=0.5) == (None, "", "timeout")
    pid = int(pidfile.read_text())
    deadline = time.monotonic() + 1.0
    while _alive(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not _alive(pid)


def test_run_status_returns_full_output():
    command = " ".join(shlex.quote(part) for part in [sys.executable, "-c", "print('x' * 300)"])
    exit_code, output, error = run_status(command)
    assert (exit_code, error) == (0, None)
    assert output == "x" * 300


def test_check_devices_unknown_id():
    result = check_devices([], [], ["nope"], runner=lambda c, t: (0, "", None))
    assert result == {"nope": {"state": "unknown", "output": "", "exit": None, "error": "unknown device"}}


def test_check_devices_device_without_status_never_calls_runner():
    calls = []

    def runner(command, timeout):
        calls.append(command)
        return 0, "", None

    result = check_devices([{"id": "d", "type": "switch"}], [], ["d"], runner=runner)
    assert calls == []
    assert result == {"d": {"state": None, "output": "", "exit": None, "error": None}}


def test_check_devices_selector_choices_come_from_entries():
    devices = [{"id": "sel", "type": "selector", "status": "cmd"}]
    entries = [
        {"group": "sel", "role": "choice", "value": "slow"},
        {"group": "sel", "role": "choice", "value": "fast"},
        {"group": "other", "role": "choice", "value": "medium"},
        {"group": "sel", "role": "label", "value": "ignored"},
    ]
    result = check_devices(devices, entries, ["sel"], runner=lambda c, t: (0, "fast", None))
    assert result["sel"]["state"] == "fast"

    result = check_devices(devices, entries, ["sel"], runner=lambda c, t: (0, "medium", None))
    assert result["sel"]["state"] == "unknown"


def test_check_devices_choice_ignores_entries_with_other_roles():
    devices = [{"id": "sel", "type": "selector", "status": "cmd"}]
    entries = [
        {"group": "sel", "role": "on", "value": "ghost"},
        {"group": "sel", "role": "choice", "value": "fast"},
    ]
    result = check_devices(devices, entries, ["sel"], runner=lambda c, t: (0, "ghost", None))
    assert result["sel"]["state"] == "unknown"

    result = check_devices(devices, entries, ["sel"], runner=lambda c, t: (0, "fast", None))
    assert result["sel"]["state"] == "fast"


def test_check_devices_runs_in_parallel():
    devices = [{"id": f"d{i}", "type": "readout", "status": "cmd"} for i in range(3)]

    def slow_runner(command, timeout):
        time.sleep(0.3)
        return 0, "ok", None

    start = time.monotonic()
    result = check_devices(devices, [], ["d0", "d1", "d2"], runner=slow_runner)
    elapsed = time.monotonic() - start

    assert elapsed < 0.8
    assert {key: value["state"] for key, value in result.items()} == {"d0": "ok", "d1": "ok", "d2": "ok"}


def test_check_devices_stores_output_cut_to_200_characters():
    devices = [{"id": "ro", "type": "readout", "status": "cmd"}]
    result = check_devices(devices, [], ["ro"], runner=lambda c, t: (0, "x" * 300, None))
    assert result["ro"]["output"] == "x" * 200


def test_check_devices_switch_pattern_past_200_characters():
    devices = [
        {
            "id": "sw",
            "type": "switch",
            "status": "cmd",
            "on_pattern": '"relay_state": ?1',
            "off_pattern": '"relay_state": ?0',
        }
    ]
    result = check_devices(
        devices, [], ["sw"], runner=lambda c, t: (0, "a" * 250 + '"relay_state":1', None)
    )
    assert result["sw"]["state"] == "on"


def test_check_devices_readout_uses_full_first_line():
    devices = [{"id": "ro", "type": "readout", "status": "cmd"}]
    result = check_devices(devices, [], ["ro"], runner=lambda c, t: (0, "y" * 250, None))
    assert result["ro"]["state"] == "y" * 250
    assert result["ro"]["output"] == "y" * 200


def test_check_devices_real_command_pattern_past_200_characters():
    script = "print('a' * 250 + '\"relay_state\":0')"
    command = " ".join(shlex.quote(part) for part in [sys.executable, "-c", script])
    devices = [
        {
            "id": "plug",
            "type": "switch",
            "status": command,
            "on_pattern": '"relay_state": ?1',
            "off_pattern": '"relay_state": ?0',
        }
    ]
    result = check_devices(devices, [], ["plug"])
    assert result["plug"]["state"] == "off"
    assert len(result["plug"]["output"]) == 200


def test_action_returns_first_line_of_output_as_readout_does():
    assert evaluate({"type": "action"}, [], 0, "Last backup 2 h ago\nmore", None) == "Last backup 2 h ago"


def test_action_error_is_unknown():
    assert evaluate({"type": "action"}, [], None, "", "timeout") == "unknown"


@pytest.mark.parametrize("pattern, text, expected", [
    ("{value:.1f}%", "38", "38.0%"),
    ("${value:,.2f}", "1234.5", "$1,234.50"),
    ("{value:.0f}°F", "82.5", "82°F"),
    ("{value:d} items", "3", "3 items"),
    ("{value:.1f}%", "n/a", "n/a"),
    ("{value.__class__}", "1", "1"),
    ("{}", "1", "1"),
    ("Up {value}", "3 days", "Up 3 days"),
    ("{value}%", "38", "38%"),
    ("{value} = {value:.1f}", "38", "38.0 = 38.0"),
    ("{value:.1f", "1", "1"),
    ("{0}", "1", "1"),
    ("{value!r}", "1", "1"),
    ("{other}", "1", "1"),
    ("{value[0]}", "1", "1"),
    ("{value:{x}}", "1", "1"),
    ("no field", "1", "1"),
    ("{value:d}", "3.5", "3.5"),
])
def test_format_value_pattern_contract(pattern, text, expected):
    assert format_value(pattern, text) == expected


def readout(**extra):
    return dict({"id": "dev", "type": "readout", "status": "x"}, **extra)


def test_readout_uses_format_on_first_line():
    assert evaluate(readout(format="{value:.1f}%"), [], 0, "38\nignored", None) == "38.0%"


def test_action_uses_format_on_first_line():
    device = {"id": "dev", "type": "action", "status": "x", "format": "{value:,.2f} kW"}
    assert evaluate(device, [], 0, "1234.5", None) == "1,234.50 kW"


def test_readout_without_format_is_unchanged():
    assert evaluate(readout(), [], 0, "38\nignored", None) == "38"


def test_switch_ignores_format():
    assert evaluate(switch(on_pattern="ON", format="{value}!"), [], 0, "ON", None) == "on"


def test_selector_ignores_format():
    device = {"id": "dev", "type": "selector", "status": "x", "format": "[{value}]"}
    assert evaluate(device, ["a"], 0, "a", None) == "a"


def temperature(fmt=None, field=None, kind="readout"):
    read = {"printer": "temperature", "item": "bed"}
    if field:
        read["field"] = field
    device = {"id": "dev", "type": kind, "read": read}
    if fmt:
        device["format"] = fmt
    return device


PAIR = '{"actual": 59.6, "target": 60.0}'
NO_TARGET = '{"actual": 41.5, "target": null}'


def test_temperature_pair_formats_actual_and_target_by_name():
    assert evaluate(temperature("{actual:.0f}/{target:.0f} °C"), [], 0, PAIR, None) == "60/60 °C"
    assert evaluate(temperature("{actual:.1f} of {target:d}", kind="action"), [], 0, PAIR, None) == "59.6 of 60"


def test_temperature_pair_value_is_the_actual():
    assert evaluate(temperature("{value:.0f} °C"), [], 0, PAIR, None) == "60 °C"


def test_temperature_pair_without_a_format_shows_the_actual_not_json():
    assert evaluate(temperature(), [], 0, PAIR, None) == "59.6"


def test_temperature_pair_with_no_target_leaves_a_target_format_unapplied():
    assert evaluate(temperature("{actual:.0f}/{target:.0f} °C"), [], 0, NO_TARGET, None) == "41.5"
    assert evaluate(temperature("{actual:.0f} °C"), [], 0, NO_TARGET, None) == "42 °C"
    # a bare {target} has no spec to fail on, so it must not print the word None
    assert evaluate(temperature("{actual}/{target}"), [], 0, NO_TARGET, None) == "41.5"


def test_temperature_blank_stays_blank_under_a_format():
    assert evaluate(temperature("{actual:.0f}/{target:.0f} °C"), [], 0, "", None) == ""


def test_temperature_field_read_is_plain_text_so_named_fields_do_not_apply():
    assert evaluate(temperature("{value:.0f} °C", field="target"), [], 0, "60.0", None) == "60 °C"
    assert evaluate(temperature("{target:.0f} °C", field="target"), [], 0, "60.0", None) == "60.0"


def test_actual_and_target_are_not_fields_for_any_other_read():
    device = {"id": "dev", "type": "readout", "status": "x", "format": "{actual:.0f}"}
    assert evaluate(device, [], 0, PAIR, None) == PAIR
    assert format_value("{actual:.0f}", "5") == "5"


def test_progress_format_rounds_the_bare_number_and_leaves_no_job_blank():
    device = {"id": "dev", "type": "action", "read": {"printer": "progress"}, "format": "{value:.0f}%"}
    assert evaluate(device, [], 0, "41.208095452919125", None) == "41%"
    assert evaluate(device, [], 0, "", None) == ""


@pytest.mark.parametrize("seconds, text", [
    (0, "0 s"), (59, "59 s"), (60, "1 min"), (885, "14 min"), (3599, "59 min"), (3600, "1 h 00 min"),
    (3900, "1 h 05 min"),
])
def test_time_text_rows(seconds, text):
    assert time_text(seconds) == text


def test_time_text_of_no_time_is_none():
    assert time_text(None) is None


def test_temp_token_turns_each_character_but_a_letter_digit_or_underscore_into_an_underscore():
    assert temp_token("my-sensor") == "my_sensor"
    assert temp_token("bed") == "bed"


def test_temp_tokens_keep_a_token_and_its_target_name_apart():
    assert temp_tokens(["bed", "bed_target"]) == {"bed": "bed", "bed_target": "bed_target_2"}
    assert temp_tokens(["my-sensor"]) == {"my-sensor": "my_sensor"}


def test_temp_tokens_never_give_an_item_the_target_name_of_an_item_that_sorted_first():
    # "-_target" takes "__target" as its token, which is "_"'s target name, so "_" must move on to "__2" ("_" + "_2")
    assert temp_tokens(["-_target", "_"]) == {"-_target": "__target", "_": "__2"}


FORMAT_ROWS = [
    ("{progress:.0f}% · {time_left} left", {"progress": 41.2, "time_left": "14 min"}, ("41% · 14 min left", None)),
    ("{temp_bed:.0f}/{temp_bed_target:.0f} °C", {"temp_bed": 41.4, "temp_bed_target": None}, ("41/– °C", None)),
    ("{temp_tool0:.0f} °C", {}, ("– °C", None)),
    ("{progress:.0f}%", {"progress": None}, ("–%", None)),
    ("{state}", {"state": "Printing"}, ("Printing", None)),
    ("{z:d}", {"z": 12.0}, ("12", None)),
    ("{state:.0f}", {"state": "Printing"}, ("", "{state:.0f}")),
    ("{nope}", {}, ("", "{nope}")),
    ("{value}", {}, ("", "{value}")),
    ("{temp_bed.x}", {"temp_bed": 1}, ("", "{temp_bed.x}")),
    ("{temp_bed[0]}", {"temp_bed": 1}, ("", "{temp_bed[0]}")),
    ("{}", {}, ("", "{}")),
    ("{0}", {}, ("", "{0}")),
    ("{state!r}", {"state": "Idle"}, ("", "{state!r}")),
    ("{progress:{z}}", {"progress": 1, "z": 1}, ("", "{progress:{z}}")),
    ("{{literal}} {state}", {"state": "Idle"}, ("{literal} Idle", None)),
    ("plain text", {}, ("plain text", None)),
    ("{", {}, ("", "{")),
    # a field inside the spec is refused even when the value is None, which would otherwise show the dash
    ("{progress:{z}}", {"progress": None, "z": 1}, ("", "{progress:{z}}")),
    ("{value:.0f}", {}, ("", "{value:.0f}")),
]


@pytest.mark.parametrize("pattern, values, result", FORMAT_ROWS)
def test_format_values_rows(pattern, values, result):
    assert format_values(pattern, values) == result


def test_evaluate_a_printer_values_readout_takes_its_names_from_the_json():
    device = {"id": "job", "type": "action", "read": {"printer": "values"},
              "format": "{progress:.0f}% · {time_left} left"}
    output = json.dumps({"progress": 41.2, "time_left": "14 min"})
    assert evaluate(device, [], 0, output, None) == "41% · 14 min left"


def test_evaluate_a_printer_values_readout_is_blank_without_a_format_or_with_bad_json():
    device = {"id": "x", "type": "readout", "read": {"printer": "values"}}
    assert evaluate(device, [], 0, json.dumps({"state": "Idle"}), None) == ""
    device["format"] = "{state}"
    assert evaluate(device, [], 0, "not json", None) == ""


def test_result_of_has_exactly_the_four_keys():
    result = result_of({"id": "ro", "type": "readout"}, [], 0, "x", None)
    assert result == {"state": "x", "output": "x", "exit": 0, "error": None}


def test_result_of_cuts_the_output_and_judges_the_full_text():
    device = {"id": "sw", "type": "switch", "on_pattern": "relay:1"}
    result = result_of(device, [], 0, "a" * 250 + "relay:1", None)
    assert result == {"state": "on", "output": "a" * 200, "exit": 0, "error": None}


def test_result_of_an_error_is_unknown_and_keeps_the_error():
    result = result_of({"id": "sel", "type": "selector"}, ["fast"], None, "", "timeout")
    assert result == {"state": "unknown", "output": "", "exit": None, "error": "timeout"}
