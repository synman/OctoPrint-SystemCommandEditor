"use strict";
// Node test for SceModel.matchLine: the Matches line of a switch and the Choice line of a choice command. Pure helpers,
// no DOM. Run: node --test tests/match_line.test.js (or node --test tests/).

const path = require("path");
const assert = require("assert");
const {test} = require("node:test");

const M = require(path.join(__dirname, "..", "octoprint_systemcommandeditor", "static", "js", "systemcommandeditor_menu.js"));
const {switchLine, choiceLine} = M.matchLine;

test("switchLine: no answer yet is notread, whatever the patterns", () => {
    assert.strictEqual(switchLine("on", "off", null), "notread");
    assert.strictEqual(switchLine("", "", null), "notread");
});

test("switchLine: an answer with an error is error, before any other row", () => {
    assert.strictEqual(switchLine("on", "", {state: null, error: "bad read"}), "error");
    assert.strictEqual(switchLine("", "", {state: "on", error: "bad read"}), "error");
});

test("switchLine: both patterns empty, or only spaces, read the exit code", () => {
    assert.strictEqual(switchLine("", "", {state: "on", error: null}), "exit-on");
    assert.strictEqual(switchLine("", "", {state: "off", error: null}), "exit-off");
    assert.strictEqual(switchLine("   ", "  ", {state: "on", error: null}), "exit-on");
    assert.strictEqual(switchLine(" ", "", {state: "off", error: null}), "exit-off");
});

test("switchLine: one pattern set is not the exit code case", () => {
    assert.strictEqual(switchLine("on", "", {state: "on", error: null}), "on");
    assert.strictEqual(switchLine("", "off", {state: "off", error: null}), "off");
    assert.strictEqual(switchLine("on", "", {state: "off", error: null}), "off");
});

test("switchLine: the state decides on, off, and anything else is neither", () => {
    assert.strictEqual(switchLine("on", "off", {state: "on", error: null}), "on");
    assert.strictEqual(switchLine("on", "off", {state: "off", error: null}), "off");
    assert.strictEqual(switchLine("on", "off", {state: "unknown", error: null}), "neither");
    assert.strictEqual(switchLine("on", "off", {state: null, error: null}), "neither");
});

test("switchLine: the rows are checked in order, the error row before the exit code row", () => {
    assert.strictEqual(switchLine("", "", {state: "on", error: "x"}), "error");
});

test("choiceLine: no answer yet is notread", () => {
    assert.strictEqual(choiceLine("on", null), "notread");
    assert.strictEqual(choiceLine("", null), "notread");
});

test("choiceLine: an answer with an error is error", () => {
    assert.strictEqual(choiceLine("on", {state: null, error: "bad read"}), "error");
});

test("choiceLine: a value empty after trimming is empty, before any match check", () => {
    assert.strictEqual(choiceLine("", {state: "", error: null}), "empty");
    assert.strictEqual(choiceLine("   ", {state: "   ", error: null}), "empty");
});

test("choiceLine: a value equal to the state is match, and spaces around the value do not count", () => {
    assert.strictEqual(choiceLine("1080", {state: "1080", error: null}), "match");
    assert.strictEqual(choiceLine("  1080 ", {state: "1080", error: null}), "match");
});

test("choiceLine: any other state is nomatch, including unknown", () => {
    assert.strictEqual(choiceLine("1080", {state: "1000", error: null}), "nomatch");
    assert.strictEqual(choiceLine("1080", {state: "unknown", error: null}), "nomatch");
    assert.strictEqual(choiceLine("1080", {state: null, error: null}), "nomatch");
});
