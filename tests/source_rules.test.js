"use strict";
// Node test for SceModel.source: the editor's Source pick, the read it saves and the format it keeps. Pure helpers,
// no DOM. Run: node --test tests/source_rules.test.js (or node --test tests/).

const path = require("path");
const assert = require("assert");
const {test} = require("node:test");

const M = require(path.join(__dirname, "..", "octoprint_systemcommandeditor", "static", "js", "systemcommandeditor_menu.js"));
const S = M.source;

const MQTT = {mqtt: "home/switch/state", field: "temp"};

test("sourceOf: no read is status, a mqtt key (even empty) is mqtt, printer values is values, the rest is other", () => {
    assert.strictEqual(S.sourceOf(undefined), "status");
    assert.strictEqual(S.sourceOf(null), "status");
    assert.strictEqual(S.sourceOf({mqtt: "a/b"}), "mqtt");
    assert.strictEqual(S.sourceOf({mqtt: ""}), "mqtt");
    assert.strictEqual(S.sourceOf({printer: "values"}), "values");
    assert.strictEqual(S.sourceOf({plugin: "x", helper: "y"}), "other");
    assert.strictEqual(S.sourceOf({printer: "state"}), "other");
});

test("hasFormat is true for readout and action only", () => {
    assert.strictEqual(S.hasFormat("readout"), true);
    assert.strictEqual(S.hasFormat("action"), true);
    assert.strictEqual(S.hasFormat("switch"), false);
    assert.strictEqual(S.hasFormat("selector"), false);
});

test("choices for a new control: status always, mqtt only when offered, values only for a format type", () => {
    assert.deepStrictEqual(S.choices("readout", undefined, {mqtt: true}, "status"), ["status", "mqtt", "values"]);
    assert.deepStrictEqual(S.choices("action", undefined, {mqtt: true}, "status"), ["status", "mqtt", "values"]);
    assert.deepStrictEqual(S.choices("switch", undefined, {mqtt: true}, "status"), ["status", "mqtt"]);
    assert.deepStrictEqual(S.choices("selector", undefined, {mqtt: true}, "status"), ["status", "mqtt"]);
});

test("choices with offers false or undefined do not list mqtt for a new control", () => {
    assert.deepStrictEqual(S.choices("readout", undefined, {mqtt: false}, "status"), ["status", "values"]);
    assert.deepStrictEqual(S.choices("switch", undefined, {mqtt: false}, "status"), ["status"]);
    assert.deepStrictEqual(S.choices("switch", undefined, undefined, "status"), ["status"]);
    assert.deepStrictEqual(S.choices("readout", undefined, undefined, "status"), ["status", "values"]);
});

test("a saved mqtt read lists mqtt even when offers.mqtt is false", () => {
    assert.deepStrictEqual(S.choices("switch", MQTT, {mqtt: false}, "mqtt"), ["status", "mqtt"]);
});

test("a saved values read on a switch lists values only as the kept current pick", () => {
    assert.deepStrictEqual(S.choices("switch", {printer: "values"}, {mqtt: true}, "values"), ["status", "mqtt", "values"]);
    assert.deepStrictEqual(S.choices("switch", {printer: "values"}, {mqtt: true}, "status"), ["status", "mqtt"]);
});

test("a plugin read lists other as a fourth pick, selected or not", () => {
    const plugin = {plugin: "x", helper: "y"};
    assert.deepStrictEqual(S.choices("readout", plugin, {mqtt: true}, "other"), ["status", "mqtt", "values", "other"]);
    assert.deepStrictEqual(S.choices("switch", {printer: "state"}, undefined, "other"), ["status", "other"]);
});

test("current is always listed, so the pick never loses the value it shows", () => {
    assert.deepStrictEqual(S.choices("switch", undefined, undefined, "mqtt"), ["status", "mqtt"]);
    assert.deepStrictEqual(S.choices("switch", undefined, undefined, "values"), ["status", "values"]);
    assert.deepStrictEqual(S.choices("switch", undefined, undefined, "other"), ["status", "other"]);
    assert.deepStrictEqual(S.choices("switch", undefined, undefined, "status"), ["status"]);
});

test("afterTypeChange: values becomes status only when the new type has no format", () => {
    assert.strictEqual(S.afterTypeChange("values", "switch"), "status");
    assert.strictEqual(S.afterTypeChange("values", "selector"), "status");
    assert.strictEqual(S.afterTypeChange("values", "readout"), "values");
    assert.strictEqual(S.afterTypeChange("values", "action"), "values");
    assert.strictEqual(S.afterTypeChange("mqtt", "switch"), "mqtt");
    assert.strictEqual(S.afterTypeChange("status", "readout"), "status");
    assert.strictEqual(S.afterTypeChange("other", "switch"), "other");
});

test("buildRead status is undefined whatever the input", () => {
    assert.strictEqual(S.buildRead("status", {topic: "a", field: "b", live: false}, MQTT), undefined);
    assert.strictEqual(S.buildRead("status", {topic: "", field: "", live: true}, undefined), undefined);
});

test("buildRead mqtt for a new control: topic trimmed, no field key when the box is empty", () => {
    assert.deepStrictEqual(S.buildRead("mqtt", {topic: "  home/x  ", field: "", live: true}, undefined), {mqtt: "home/x"});
    assert.deepStrictEqual(S.buildRead("mqtt", {topic: "home/x", field: "  ", live: true}, undefined), {mqtt: "home/x"});
    assert.deepStrictEqual(S.buildRead("mqtt", {topic: "home/x", field: " temp ", live: true}, undefined),
        {mqtt: "home/x", field: "temp"});
});

test("buildRead mqtt keeps an unknown key of a saved mqtt read", () => {
    const saved = {mqtt: "a", field: "x", qos: 1};
    assert.deepStrictEqual(S.buildRead("mqtt", {topic: "b", field: "x", live: true}, saved),
        {mqtt: "b", field: "x", qos: 1});
});

test("buildRead mqtt drops field on an empty box, even from a saved read", () => {
    const saved = {mqtt: "a", field: "x", qos: 1};
    assert.deepStrictEqual(S.buildRead("mqtt", {topic: "a", field: "", live: true}, saved), {mqtt: "a", qos: 1});
});

test("buildRead mqtt over a values read carries nothing of the values read", () => {
    assert.deepStrictEqual(S.buildRead("mqtt", {topic: "t", field: "", live: true}, {printer: "values"}), {mqtt: "t"});
});

test("buildRead values: a new control gets printer values; a saved values read is copied", () => {
    assert.deepStrictEqual(S.buildRead("values", {topic: "", field: "", live: true}, undefined), {printer: "values"});
    assert.deepStrictEqual(S.buildRead("values", {topic: "", field: "", live: true}, {printer: "values", x: 2}),
        {printer: "values", x: 2});
});

test("buildRead values over an mqtt read carries nothing of the mqtt read", () => {
    assert.deepStrictEqual(S.buildRead("values", {topic: "", field: "", live: true}, MQTT), {printer: "values"});
});

test("buildRead other is a copy of the saved read", () => {
    const saved = {plugin: "x", helper: "y", n: 3};
    assert.deepStrictEqual(S.buildRead("other", {topic: "", field: "", live: true}, saved), {plugin: "x", helper: "y", n: 3});
});

test("buildRead live: false sets live false for mqtt, values and other; true removes it", () => {
    assert.deepStrictEqual(S.buildRead("mqtt", {topic: "a", field: "", live: false}, undefined), {mqtt: "a", live: false});
    assert.deepStrictEqual(S.buildRead("values", {topic: "", field: "", live: false}, undefined),
        {printer: "values", live: false});
    assert.deepStrictEqual(S.buildRead("other", {topic: "", field: "", live: false}, {plugin: "x"}),
        {plugin: "x", live: false});
    assert.deepStrictEqual(S.buildRead("mqtt", {topic: "a", field: "", live: true}, {mqtt: "a", live: false}), {mqtt: "a"});
    assert.deepStrictEqual(S.buildRead("other", {topic: "", field: "", live: true}, {plugin: "x", live: false}), {plugin: "x"});
});

test("buildRead never modifies savedRead", () => {
    const saved = {mqtt: "a", field: "x", qos: 1, live: false};
    const before = JSON.parse(JSON.stringify(saved));
    S.buildRead("mqtt", {topic: "b", field: "", live: true}, saved);
    S.buildRead("values", {topic: "", field: "", live: false}, saved);
    S.buildRead("other", {topic: "", field: "", live: true}, saved);
    assert.deepStrictEqual(saved, before);
});

test("formatToSave is empty when the type has no format", () => {
    assert.strictEqual(S.formatToSave("status", "switch", "{x}"), "");
    assert.strictEqual(S.formatToSave("values", "selector", ""), "");
});

test("formatToSave keeps the trimmed format when it is not empty", () => {
    assert.strictEqual(S.formatToSave("status", "readout", "  {value:.1f}%  "), "{value:.1f}%");
    assert.strictEqual(S.formatToSave("values", "action", " {temp} "), "{temp}");
});

test("formatToSave is {state} for an empty format on printer values, otherwise empty", () => {
    assert.strictEqual(S.formatToSave("values", "readout", ""), "{state}");
    assert.strictEqual(S.formatToSave("values", "readout", "   "), "{state}");
    assert.strictEqual(S.formatToSave("status", "readout", ""), "");
    assert.strictEqual(S.formatToSave("mqtt", "action", "  "), "");
    assert.strictEqual(S.formatToSave("other", "readout", undefined), "");
});

test("choices lists mqtt only when offers.mqtt is exactly true", () => {
    assert.deepStrictEqual(S.choices("switch", undefined, {mqtt: "yes"}, "status"), ["status"]);
    assert.deepStrictEqual(S.choices("switch", undefined, {mqtt: 1}, "status"), ["status"]);
    assert.deepStrictEqual(S.choices("switch", undefined, {mqtt: true}, "status"), ["status", "mqtt"]);
});

test("a saved mqtt read stays listed when another source is current and offers.mqtt is false", () => {
    assert.deepStrictEqual(S.choices("switch", {mqtt: "a"}, {mqtt: false}, "status"), ["status", "mqtt"]);
});

test("a saved other read stays listed when the current pick is status", () => {
    assert.deepStrictEqual(S.choices("switch", {plugin: "x"}, undefined, "status"), ["status", "other"]);
});

test("buildRead values never modifies a saved values read, when live is unticked or ticked", () => {
    const saved = {printer: "values"};
    const before = JSON.parse(JSON.stringify(saved));
    assert.deepStrictEqual(S.buildRead("values", {topic: "", field: "", live: false}, saved), {printer: "values", live: false});
    assert.deepStrictEqual(saved, before);
    const withLive = {printer: "values", live: false};
    assert.deepStrictEqual(S.buildRead("values", {topic: "", field: "", live: true}, withLive), {printer: "values"});
    assert.deepStrictEqual(withLive, {printer: "values", live: false});
});

test("buildRead removes live unless input.live is exactly false", () => {
    assert.deepStrictEqual(S.buildRead("mqtt", {topic: "a", field: ""}, undefined), {mqtt: "a"});
    assert.deepStrictEqual(S.buildRead("mqtt", {topic: "a", field: "", live: 0}, undefined), {mqtt: "a"});
    assert.deepStrictEqual(S.buildRead("mqtt", {topic: "a", field: "", live: "false"}, undefined), {mqtt: "a"});
    assert.deepStrictEqual(S.buildRead("mqtt", {topic: "a", field: "", live: false}, undefined), {mqtt: "a", live: false});
});
