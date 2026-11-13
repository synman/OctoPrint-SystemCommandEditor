"use strict";
// Node test for SceModel.commandKind: the kind of a saved command, the kinds its Kind pick lists, and the one field each
// kind saves. Pure helpers, no DOM. Run: node --test tests/command_kind.test.js (or node --test tests/).

const path = require("path");
const assert = require("assert");
const {test} = require("node:test");

const M = require(path.join(__dirname, "..", "octoprint_systemcommandeditor", "static", "js", "systemcommandeditor_menu.js"));
const {of, choices, fields} = M.commandKind;

// the typed boxes, with each box's default; a test overrides only what it needs
function parts(over) {
    return Object.assign({command: "", url: "", gcode: "", topic: "", payload: ""}, over || {});
}

test("of: a non-empty url is a link, whatever else the entry holds", () => {
    assert.strictEqual(of({url: "http://printer.local/page"}), "link");
    assert.strictEqual(of({url: "http://x", run: {gcode: ["G28"]}}), "link");
});

test("of: a url of only spaces is not a link", () => {
    assert.strictEqual(of({url: "   "}), "shell");
    assert.strictEqual(of({url: "   ", command: "echo"}), "shell");
});

test("of: a run with an array gcode is G-code", () => {
    assert.strictEqual(of({run: {gcode: ["G28"]}}), "gcode");
    assert.strictEqual(of({run: {gcode: [], plugin: "x"}}), "gcode");
});

test("of: a run that is an MQTT publish is mqtt", () => {
    assert.strictEqual(of({run: {plugin: "mqtt", helper: "mqtt_publish", args: {topic: "t"}}}), "mqtt");
});

test("of: an MQTT run with another helper, or a G-code-less plugin run, is other", () => {
    assert.strictEqual(of({run: {plugin: "mqtt", helper: "mqtt_other"}}), "other");
    assert.strictEqual(of({run: {plugin: "psucontrol", api: "turn_psu_on"}}), "other");
    assert.strictEqual(of({run: {plugin: "mqtt"}}), "other");
});

test("of: a run with the MQTT publish helper but another plugin is other, not mqtt", () => {
    assert.strictEqual(of({run: {plugin: "psucontrol", helper: "mqtt_publish"}}), "other");
    assert.strictEqual(of({run: {helper: "mqtt_publish", args: {topic: "t"}}}), "other");
});

test("of: an entry with a command, or with nothing, is shell", () => {
    assert.strictEqual(of({command: "echo hi"}), "shell");
    assert.strictEqual(of({}), "shell");
});

test("choices: a shell command lists shell, link and G-code, and MQTT only when offered", () => {
    assert.deepStrictEqual(choices("shell", {mqtt: false}), ["shell", "link", "gcode"]);
    assert.deepStrictEqual(choices("shell", {mqtt: true}), ["shell", "link", "gcode", "mqtt"]);
});

test("choices: a link or G-code kind lists the same kinds as a shell command", () => {
    assert.deepStrictEqual(choices("link", {mqtt: false}), ["shell", "link", "gcode"]);
    assert.deepStrictEqual(choices("gcode", {mqtt: true}), ["shell", "link", "gcode", "mqtt"]);
});

test("choices: MQTT is listed for current mqtt even with offers.mqtt false", () => {
    assert.deepStrictEqual(choices("mqtt", {mqtt: false}), ["shell", "link", "gcode", "mqtt"]);
});

test("choices: a missing offers answer lists no MQTT", () => {
    assert.deepStrictEqual(choices("shell", undefined), ["shell", "link", "gcode"]);
    assert.deepStrictEqual(choices("shell", {}), ["shell", "link", "gcode"]);
});

test("choices: another plugin's run has no Kind pick", () => {
    assert.deepStrictEqual(choices("other", {mqtt: true}), []);
    assert.deepStrictEqual(choices("other", {mqtt: false}), []);
});

test("fields: shell saves the trimmed command and no other key", () => {
    const saved = fields("shell", parts({command: "  echo hi  "}), undefined);
    assert.deepStrictEqual(saved, {command: "echo hi"});
});

test("fields: link saves the trimmed url, and a url of only spaces saves as empty", () => {
    assert.deepStrictEqual(fields("link", parts({url: "  http://x/page  "}), undefined), {url: "http://x/page"});
    assert.deepStrictEqual(fields("link", parts({url: "   "}), undefined), {url: ""});
});

test("fields: G-code with no saved run saves the trimmed non-blank lines", () => {
    const saved = fields("gcode", parts({gcode: "G28\n\n  M117 hi  \n  "}), undefined);
    assert.deepStrictEqual(saved, {run: {gcode: ["G28", "M117 hi"]}});
});

test("fields: a G-code save keeps the other keys of a saved G-code run", () => {
    const run = {gcode: ["old"], timeout: 5, confirm: "x"};
    const saved = fields("gcode", parts({gcode: "G4 P1"}), run);
    assert.deepStrictEqual(saved, {run: {gcode: ["G4 P1"], timeout: 5, confirm: "x"}});
});

test("fields: a G-code save drops the keys of a saved MQTT run", () => {
    const run = {plugin: "mqtt", helper: "mqtt_publish", args: {topic: "t", payload: "p", retained: false}};
    const saved = fields("gcode", parts({gcode: "G28"}), run);
    assert.deepStrictEqual(saved, {run: {gcode: ["G28"]}});
});

test("fields: MQTT publish with no saved run saves the mqtt run with the topic trimmed and retained false", () => {
    const saved = fields("mqtt", parts({topic: "  home/switch/set  ", payload: "ON"}), undefined);
    assert.deepStrictEqual(saved, {run: {plugin: "mqtt", helper: "mqtt_publish",
        args: {topic: "home/switch/set", payload: "ON", retained: false}}});
});

test("fields: MQTT publish keeps the other keys of a saved MQTT run and its args", () => {
    const run = {plugin: "mqtt", helper: "mqtt_publish", label: "keep", args: {topic: "old", payload: "A", qos: 1, retained: true}};
    const saved = fields("mqtt", parts({topic: "new", payload: "B"}), run);
    assert.deepStrictEqual(saved, {run: {plugin: "mqtt", helper: "mqtt_publish", label: "keep",
        args: {topic: "new", payload: "B", qos: 1, retained: false}}});
});

test("fields: MQTT publish drops the G-code key of a saved G-code run", () => {
    const saved = fields("mqtt", parts({topic: "t", payload: "p"}), {gcode: ["G28"], timeout: 5});
    assert.deepStrictEqual(saved, {run: {plugin: "mqtt", helper: "mqtt_publish", args: {topic: "t", payload: "p", retained: false}}});
});

test("fields: another plugin's run is saved as it was", () => {
    const run = {plugin: "psucontrol", api: "turn_psu_on"};
    assert.deepStrictEqual(fields("other", parts({command: "ignored"}), run), {run: run});
});

test("fields: every kind saves exactly one key", () => {
    const run = {plugin: "psucontrol", api: "x"};
    const gcode = {gcode: ["G28"]};
    const mqtt = {plugin: "mqtt", helper: "mqtt_publish", args: {topic: "t"}};
    const typed = parts({command: "echo", url: "http://x", gcode: "G28", topic: "t", payload: "p"});
    assert.strictEqual(Object.keys(fields("shell", typed, undefined)).length, 1);
    assert.strictEqual(Object.keys(fields("link", typed, undefined)).length, 1);
    assert.strictEqual(Object.keys(fields("gcode", typed, gcode)).length, 1);
    assert.strictEqual(Object.keys(fields("mqtt", typed, mqtt)).length, 1);
    assert.strictEqual(Object.keys(fields("other", typed, run)).length, 1);
});
