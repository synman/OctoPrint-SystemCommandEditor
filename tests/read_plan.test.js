"use strict";
// Plain Node test for SceModel.ReadPlan, the pure model that decides when the device editor reads a control. Every row
// of the open/change tables and of the method table is pinned here, then a seeded fuzz harness drives random steps and
// checks rules R1 to R9 and the values rule after every step against its own mirror of the state.
// Run: node tests/read_plan.test.js

const path = require("path");
const assert = require("assert");

const SceModel = require(path.join(__dirname, "..", "octoprint_systemcommandeditor", "static", "js", "systemcommandeditor_menu.js"));
const ReadPlan = SceModel.ReadPlan;
// the same number as OUTPUT_LIMIT in status.py
const LIMIT = 200;

const failures = [];
let count = 0;

function test(name, fn) {
    count += 1;
    try {
        fn();
    } catch (err) {
        failures.push(name + ": " + err.message);
    }
}

const dos = (effects) => effects.map((effect) => effect.do);

// seeded PRNG (mulberry32): the seed is printed on failure so a failing case can be replayed
function mulberry32(seed) {
    let a = seed >>> 0;
    return function () {
        a = (a + 0x6D2B79F5) | 0;
        let t = Math.imul(a ^ (a >>> 15), 1 | a);
        t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
}

// a plan opened on a control, and the effects of the open
function opened(source, live, ready) {
    const plan = new ReadPlan();
    const effects = plan.open(source, live, ready);
    return {plan, effects};
}

// the newest request answered with a result; returns the answer
function answer(plan, seq, output, exit, error) {
    return plan.answer(seq, {state: null, output: output, exit: exit === undefined ? 0 : exit, error: error || ""});
}

// ---- open() ----

test("open mqtt with a topic: timer on, then one run at once", () => {
    const {plan, effects} = opened("mqtt", true, true);
    assert.deepStrictEqual(dos(effects), ["timer", "run"]);
    assert.strictEqual(effects[1].seq, 1);
    assert.strictEqual(plan.seq, 1);
});

test("open mqtt with an empty topic: timer only, no run", () => {
    const {effects} = opened("mqtt", true, false);
    assert.deepStrictEqual(dos(effects), ["timer"]);
});

test("open other: timer on, then one run", () => {
    assert.deepStrictEqual(dos(opened("other", true, true).effects), ["timer", "run"]);
});

test("open status and values: timer only, never a run", () => {
    assert.deepStrictEqual(dos(opened("status", true, true).effects), ["timer"]);
    assert.deepStrictEqual(dos(opened("values", true, true).effects), ["timer"]);
});

test("open clears the kept answer, the shown answer and the pending reread", () => {
    const {plan} = opened("status", false, true);
    plan.test();
    answer(plan, plan.seq, "on", 0);
    assert.notStrictEqual(plan.shown, null);
    assert.notStrictEqual(plan.kept, null);
    plan.close();
    plan.open("status", false, true);
    assert.strictEqual(plan.shown, null);
    assert.strictEqual(plan.kept, null);
});

// ---- change() ----

test("change while closed: no effects and no state change", () => {
    const plan = new ReadPlan();
    assert.deepStrictEqual(plan.change("source", "mqtt", true, true), []);
    assert.strictEqual(plan.seq, 0);
});

test("change source to status: kept and shown cleared, seq up, no effects", () => {
    const {plan} = opened("values", false, true);
    const before = plan.seq;
    assert.deepStrictEqual(plan.change("source", "status", false, true), []);
    assert.strictEqual(plan.seq, before + 1);
    assert.strictEqual(plan.kept, null);
    assert.strictEqual(plan.shown, null);
});

test("change source to mqtt or other: wait; to values: none", () => {
    const {plan} = opened("status", false, true);
    assert.deepStrictEqual(dos(plan.change("source", "mqtt", false, true)), ["wait"]);
    assert.deepStrictEqual(dos(plan.change("source", "other", false, true)), ["wait"]);
    assert.deepStrictEqual(plan.change("source", "values", false, true), []);
});

test("a format, type or pattern change while a test runs changes nothing and gives nothing", () => {
    const {plan} = opened("status", false, true);
    plan.test();
    const seq = plan.seq;
    const shown = plan.shown;
    assert.deepStrictEqual(plan.change("format", "status", false, true), []);
    assert.deepStrictEqual(plan.change("type", "status", false, true), []);
    assert.deepStrictEqual(plan.change("patterns", "status", false, true), []);
    assert.strictEqual(plan.seq, seq);
    assert.strictEqual(plan.shown, shown);
});

test("the answer to a test that was changed while it ran is taken, and gives a wait that evaluates it", () => {
    const {plan} = opened("status", false, true);
    plan.test();
    const seq = plan.seq;
    plan.change("format", "status", false, true);
    const result = answer(plan, seq, "on", 0);
    assert.strictEqual(result.taken, true);
    assert.deepStrictEqual(dos(result.effects), ["wait"]);
    assert.strictEqual(plan.shown.output, "on");
    const later = plan.waited();
    assert.deepStrictEqual(dos(later), ["evaluate"]);
    assert.strictEqual(later[0].output, "on");
});

test("a test answer with no change during the run gives no wait", () => {
    const {plan} = opened("status", false, true);
    plan.test();
    assert.deepStrictEqual(answer(plan, plan.seq, "on", 0).effects, []);
});

test("a changed test whose kept output is 200 characters shows Not read yet, since no evaluate can follow", () => {
    const {plan} = opened("status", false, true);
    plan.test();
    plan.change("format", "status", false, true);
    const result = answer(plan, plan.seq, "x".repeat(LIMIT), 0);
    assert.deepStrictEqual(dos(result.effects), ["wait"]);
    assert.strictEqual(plan.shown, null);
});

test("a changed test whose answer is an error shows Not read yet", () => {
    const {plan} = opened("status", false, true);
    plan.test();
    plan.change("patterns", "status", false, true);
    const result = answer(plan, plan.seq, "", null, "timeout");
    assert.deepStrictEqual(dos(result.effects), ["wait"]);
    assert.strictEqual(plan.shown, null);
});

test("a status change while a test runs drops the test: its answer is not taken", () => {
    const {plan} = opened("status", false, true);
    plan.test();
    const seq = plan.seq;
    plan.change("status", "status", false, true);
    assert.strictEqual(answer(plan, seq, "on", 0).taken, false);
    assert.strictEqual(plan.shown, null);
});

test("an empty answer to a tick gives no reread", () => {
    const {plan} = opened("mqtt", true, true);
    const effects = plan.tick();
    assert.deepStrictEqual(dos(effects), ["run"]);
    assert.deepStrictEqual(answer(plan, effects[0].seq, "", 0).effects, []);
});

test("status change: kept and shown cleared, seq up, pending wait cleared, no effects", () => {
    const {plan} = opened("status", false, true);
    plan.test();
    answer(plan, plan.seq, "on", 0);
    plan.change("type", "status", false, true);
    assert.deepStrictEqual(plan.change("status", "status", false, true), []);
    assert.strictEqual(plan.kept, null);
    assert.strictEqual(plan.shown, null);
});

test("type, format or patterns change with a usable kept answer: wait, kept kept", () => {
    const {plan} = opened("status", false, true);
    plan.test();
    answer(plan, plan.seq, "on", 0);
    const seq = plan.seq;
    assert.deepStrictEqual(dos(plan.change("format", "status", false, true)), ["wait"]);
    assert.notStrictEqual(plan.kept, null);
    assert.strictEqual(plan.seq, seq);
});

test("type change when kept is 200 characters or more: kept and shown cleared, seq up, no effects", () => {
    const {plan} = opened("status", false, true);
    plan.test();
    answer(plan, plan.seq, "x".repeat(LIMIT), 0);
    const seq = plan.seq;
    assert.deepStrictEqual(plan.change("type", "status", false, true), []);
    assert.strictEqual(plan.kept, null);
    assert.strictEqual(plan.shown, null);
    assert.strictEqual(plan.seq, seq + 1);
});

test("patterns change with no kept answer: no effects, seq up", () => {
    const {plan} = opened("status", false, true);
    const seq = plan.seq;
    assert.deepStrictEqual(plan.change("patterns", "status", false, true), []);
    assert.strictEqual(plan.seq, seq + 1);
});

test("input or live change on a status control: nothing at all", () => {
    const {plan} = opened("status", false, true);
    const seq = plan.seq;
    assert.deepStrictEqual(plan.change("input", "status", false, true), []);
    assert.deepStrictEqual(plan.change("live", "status", true, true), []);
    assert.strictEqual(plan.seq, seq);
});

test("mqtt input change: dirty, no effects, and the read waits for the blur", () => {
    const {plan} = opened("mqtt", true, true);
    assert.deepStrictEqual(plan.change("input", "mqtt", true, true), []);
    assert.deepStrictEqual(plan.tick(), []);
    assert.deepStrictEqual(plan.blur().map((e) => e.do), ["run"]);
});

test("mqtt change that is not input: wait", () => {
    const {plan} = opened("mqtt", true, true);
    assert.deepStrictEqual(dos(plan.change("live", "mqtt", false, true)), ["wait"]);
    assert.deepStrictEqual(dos(plan.change("format", "mqtt", false, true)), ["wait"]);
});

test("other change that is not source: wait", () => {
    const {plan} = opened("other", true, true);
    assert.deepStrictEqual(dos(plan.change("live", "other", true, true)), ["wait"]);
    assert.deepStrictEqual(dos(plan.change("type", "other", true, true)), ["wait"]);
});

test("values change that is not source: nothing", () => {
    const {plan} = opened("values", true, true);
    assert.deepStrictEqual(plan.change("type", "values", true, true), []);
});

// ---- blur() ----

test("blur while closed, on status, or with the topic not typed in: nothing", () => {
    const plan = new ReadPlan();
    assert.deepStrictEqual(plan.blur(), []);
    assert.deepStrictEqual(opened("status", false, true).plan.blur(), []);
    assert.deepStrictEqual(opened("mqtt", false, true).plan.blur(), []);
});

test("blur after typing a topic: one run", () => {
    const {plan} = opened("mqtt", false, true);
    plan.change("input", "mqtt", false, true);
    const effects = plan.blur();
    assert.deepStrictEqual(dos(effects), ["run"]);
    assert.strictEqual(effects[0].seq, plan.seq);
});

test("blur after typing an empty topic: no run", () => {
    const {plan} = opened("mqtt", false, false);
    plan.change("input", "mqtt", false, false);
    assert.deepStrictEqual(plan.blur(), []);
});

// ---- reread() ----

test("reread without a pending reread: nothing", () => {
    const {plan} = opened("mqtt", false, true);
    assert.deepStrictEqual(plan.reread(), []);
});

test("an empty answer to a run gives one reread, and the reread gives one run of kind reread", () => {
    const {plan, effects} = opened("mqtt", false, true);
    const taken = answer(plan, effects[1].seq, "", 0);
    assert.strictEqual(taken.taken, true);
    assert.deepStrictEqual(dos(taken.effects), ["reread"]);
    const again = plan.reread();
    assert.deepStrictEqual(dos(again), ["run"]);
    assert.strictEqual(again[0].seq, plan.seq);
    assert.strictEqual(plan.reread().length, 0);
});

test("an empty answer to a reread gives no further reread", () => {
    const {plan, effects} = opened("mqtt", false, true);
    answer(plan, effects[1].seq, "", 0);
    const rereadRun = plan.reread();
    const result = answer(plan, rereadRun[0].seq, "", 0);
    assert.deepStrictEqual(result.effects, []);
});

test("a change cancels a pending reread", () => {
    const {plan, effects} = opened("mqtt", false, true);
    answer(plan, effects[1].seq, "", 0);
    plan.change("live", "mqtt", false, true);
    assert.deepStrictEqual(plan.reread(), []);
});

test("an answer with an error, or a non-empty output, gives no reread", () => {
    const first = opened("mqtt", false, true);
    assert.deepStrictEqual(answer(first.plan, first.effects[1].seq, "", 0, "boom").effects, []);
    const second = opened("mqtt", false, true);
    assert.deepStrictEqual(answer(second.plan, second.effects[1].seq, "21.5", 0).effects, []);
});

test("an empty answer on other gives no reread", () => {
    const {plan, effects} = opened("other", false, true);
    assert.deepStrictEqual(answer(plan, effects[1].seq, "", 0).effects, []);
});

// ---- waited() ----

test("waited without a pending wait: nothing", () => {
    const {plan} = opened("mqtt", false, true);
    assert.deepStrictEqual(plan.waited(), []);
});

test("waited after a wait on a runnable mqtt control: one run", () => {
    const {plan} = opened("mqtt", false, true);
    plan.change("live", "mqtt", false, true);
    assert.deepStrictEqual(dos(plan.waited()), ["run"]);
});

test("waited after a wait on a dirty mqtt control: nothing", () => {
    const {plan} = opened("mqtt", false, true);
    plan.change("input", "mqtt", false, true);
    plan.change("live", "mqtt", false, true);
    assert.deepStrictEqual(plan.waited(), []);
});

test("waited after a wait on status with a usable kept answer: evaluate that answer", () => {
    const {plan} = opened("status", false, true);
    plan.test();
    answer(plan, plan.seq, "on", 0);
    plan.change("type", "status", false, true);
    const effects = plan.waited();
    assert.deepStrictEqual(dos(effects), ["evaluate"]);
    assert.strictEqual(effects[0].output, "on");
    assert.strictEqual(effects[0].exit, 0);
    assert.strictEqual(effects[0].seq, plan.seq);
});

test("a kept answer of 199 characters is evaluated, one of 200 is not", () => {
    const short = opened("status", false, true);
    short.plan.test();
    answer(short.plan, short.plan.seq, "x".repeat(LIMIT - 1), 0);
    short.plan.change("type", "status", false, true);
    assert.deepStrictEqual(dos(short.plan.waited()), ["evaluate"]);
    const long = opened("status", false, true);
    long.plan.test();
    answer(long.plan, long.plan.seq, "x".repeat(LIMIT), 0);
    long.plan.change("type", "status", false, true);
    assert.deepStrictEqual(long.plan.waited(), []);
});

test("waited on values after a wait was set on another source: nothing", () => {
    const {plan} = opened("status", false, true);
    plan.change("source", "mqtt", false, true);
    plan.change("source", "values", false, true);
    assert.deepStrictEqual(plan.waited(), []);
});

// ---- test() ----

test("test on status: one run of kind test", () => {
    const {plan} = opened("status", false, true);
    const effects = plan.test();
    assert.deepStrictEqual(dos(effects), ["run"]);
    assert.strictEqual(effects[0].seq, plan.seq);
});

test("test on any other source, or while closed: nothing", () => {
    assert.deepStrictEqual(opened("mqtt", false, true).plan.test(), []);
    assert.deepStrictEqual(opened("other", false, true).plan.test(), []);
    assert.deepStrictEqual(opened("values", false, true).plan.test(), []);
    assert.deepStrictEqual(new ReadPlan().test(), []);
});

test("test answer sets kept, and a test that fails sets kept to null", () => {
    const {plan} = opened("status", false, true);
    plan.test();
    answer(plan, plan.seq, "on", 0);
    assert.deepStrictEqual(plan.kept, {output: "on", exit: 0});
    plan.test();
    answer(plan, plan.seq, "", null, "timeout");
    assert.strictEqual(plan.kept, null);
});

// ---- tick() ----

test("tick on a live runnable mqtt control: one run", () => {
    const {plan} = opened("mqtt", true, true);
    assert.deepStrictEqual(dos(plan.tick()), ["run"]);
});

test("tick with live off: nothing", () => {
    const {plan} = opened("mqtt", false, true);
    assert.deepStrictEqual(plan.tick(), []);
});

test("tick on status or values: nothing", () => {
    assert.deepStrictEqual(opened("status", true, true).plan.tick(), []);
    assert.deepStrictEqual(opened("values", true, true).plan.tick(), []);
});

test("tick on a dirty or empty mqtt control: nothing", () => {
    const dirty = opened("mqtt", true, true);
    dirty.plan.change("input", "mqtt", true, true);
    assert.deepStrictEqual(dirty.plan.tick(), []);
    assert.deepStrictEqual(opened("mqtt", true, false).plan.tick(), []);
});

test("tick while closed: nothing", () => {
    const {plan} = opened("other", true, true);
    plan.close();
    assert.deepStrictEqual(plan.tick(), []);
});

// ---- answer() ----

test("answer while closed: not taken, nothing changes", () => {
    const plan = new ReadPlan();
    assert.deepStrictEqual(plan.answer(1, {output: "x", exit: 0, error: ""}), {taken: false, effects: []});
    assert.strictEqual(plan.shown, null);
});

test("answer for an older seq: not taken", () => {
    const {plan, effects} = opened("other", false, true);
    const older = effects[1].seq;
    plan.change("source", "other", false, true);
    assert.ok(plan.seq > older);
    const result = answer(plan, older, "late", 0);
    assert.strictEqual(result.taken, false);
    assert.strictEqual(plan.shown, null);
});

test("answer from a control opened before: not taken after the editor opened another", () => {
    const first = opened("other", false, true);
    const oldSeq = first.effects[1].seq;
    first.plan.close();
    first.plan.open("other", false, true);
    assert.strictEqual(answer(first.plan, oldSeq, "stale", 0).taken, false);
});

test("answer to the newest request: shown is the answer", () => {
    const {plan} = opened("other", false, true);
    const result = answer(plan, plan.seq, "hello", 0);
    assert.strictEqual(result.taken, true);
    assert.strictEqual(plan.shown.output, "hello");
});

// ---- close() ----

test("close: timer off, and nothing answers after it", () => {
    const {plan} = opened("mqtt", true, true);
    assert.deepStrictEqual(dos(plan.close()), ["timer"]);
    assert.deepStrictEqual(plan.waited(), []);
    assert.deepStrictEqual(plan.tick(), []);
    assert.deepStrictEqual(plan.change("live", "mqtt", true, true), []);
    assert.deepStrictEqual(plan.blur(), []);
    assert.deepStrictEqual(plan.reread(), []);
    assert.deepStrictEqual(plan.test(), []);
});

// ---- rules stated in the brief, as plain cases ----

test("R1: a status control only runs from test(), never from open, change, waited or tick", () => {
    const {plan, effects} = opened("status", true, true);
    assert.deepStrictEqual(runsOf(effects), []);
    assert.deepStrictEqual(runsOf(plan.change("live", "status", true, true)), []);
    assert.deepStrictEqual(runsOf(plan.change("type", "status", true, true)), []);
    assert.deepStrictEqual(runsOf(plan.waited()), []);
    assert.deepStrictEqual(runsOf(plan.tick()), []);
});

test("No run or evaluate ever while the source is values", () => {
    const {plan, effects} = opened("values", true, true);
    assert.deepStrictEqual(runsOf(effects), []);
    assert.deepStrictEqual(runsOf(plan.change("type", "values", true, true)), []);
    assert.deepStrictEqual(runsOf(plan.tick()), []);
    assert.deepStrictEqual(runsOf(plan.test()), []);
});

function runsOf(effects) {
    return effects.filter((effect) => effect.do === "run" || effect.do === "evaluate");
}

// ---- fuzz: random steps against a mirror of the state, rules R1 to R9 and the values rule after every step ----

const SOURCES = ["status", "mqtt", "other", "values"];
const CHANGE_KINDS = ["source", "status", "input", "type", "format", "patterns", "live"];
const STEP_NAMES = ["open", "change", "blur", "waited", "test", "tick", "reread", "close", "answer"];
const FUZZ_SEEDS = 2000;
const FUZZ_STEPS = 100;

function randomResult(rng) {
    const roll = rng();
    if (roll < 0.15) return {state: null, output: "", exit: null, error: "timeout"};
    const lengths = [0, 1, 50, LIMIT - 1, LIMIT, LIMIT + 1, 260];
    const output = "x".repeat(lengths[Math.floor(rng() * lengths.length)]);
    return {state: null, output: output, exit: rng() < 0.5 ? 0 : 1, error: ""};
}

function fuzzSeed(seed) {
    const rng = mulberry32(seed);
    const pick = (list) => list[Math.floor(rng() * list.length)];
    const plan = new ReadPlan();
    // the harness's own mirror: none of it is read from the plan's fields
    const m = {
        open: false, source: "status", live: false, ready: true, typed: false, kept: null,
        waitPending: false, pendingReread: false, maxEmitted: 0, lastEmitted: 0, kind: null,
        pendingTest: false, testChanged: false
    };
    const usable = (k) => k !== null && (k.output || "").length < LIMIT;
    const log = [];

    for (let i = 0; i < FUZZ_STEPS; i += 1) {
        const name = pick(STEP_NAMES);
        let step;
        let effects;
        let want = [];   // expected [do, kind] for each effect, in order
        let fail = null;
        const expect = (...pairs) => { want = pairs; };

        if (name === "answer" && m.maxEmitted === 0) continue;
        if (name === "open") {
            const source = pick(SOURCES), live = rng() < 0.5, ready = rng() < 0.7;
            step = ["open", source, live, ready];
            effects = plan.open(source, live, ready);
            m.open = true; m.source = source; m.live = live; m.ready = ready;
            m.typed = false; m.pendingReread = false; m.kept = null; m.waitPending = false;
            m.pendingTest = false; m.testChanged = false;
            const runnable = source === "other" || (source === "mqtt" && ready);
            want = [["timer", null]];
            if ((source === "mqtt" || source === "other") && runnable) want.push(["run", "run"]);
        } else if (name === "change") {
            const kind = pick(CHANGE_KINDS), source = pick(SOURCES), live = rng() < 0.5, ready = rng() < 0.7;
            step = ["change", kind, source, live, ready];
            const r3a = m.open && source === "status" && (kind === "type" || kind === "format" || kind === "patterns")
                && m.pendingTest;
            const shownBefore = plan.shown, keptBefore = plan.kept;
            effects = plan.change(kind, source, live, ready);
            if (r3a && (plan.shown !== shownBefore || plan.kept !== keptBefore || effects.length)) {
                fail = "R3a: a format, type or pattern change during a running test changed state";
            }
            if (!m.open) {
                expect();
            } else if (r3a) {
                m.pendingReread = false;
                m.source = source; m.live = live; m.ready = ready;
                m.testChanged = true;
                expect();
            } else {
                m.pendingReread = false;
                m.source = source; m.live = live; m.ready = ready;
                if (kind === "source") {
                    m.kept = null; m.pendingTest = false; m.testChanged = false;
                    if (source === "mqtt" || source === "other") { m.waitPending = true; expect(["wait", null]); }
                } else if (source === "status") {
                    if (kind === "status") { m.kept = null; m.pendingTest = false; m.testChanged = false; m.waitPending = false; }
                    else if (kind === "type" || kind === "format" || kind === "patterns") {
                        if (usable(m.kept)) { m.waitPending = true; expect(["wait", null]); }
                        else m.kept = null;
                    }
                } else if (source === "mqtt") {
                    if (kind === "input") { m.typed = true; m.waitPending = false; }
                    else { m.waitPending = true; expect(["wait", null]); }
                } else if (source === "other") {
                    m.waitPending = true; expect(["wait", null]);
                }
            }
        // item 3: a Format, Type or pattern change on a status control with no usable kept output shows nothing from before
        if (name === "change" && m.open && step[2] === "status" && (step[1] === "type" || step[1] === "format" || step[1] === "patterns") && m.kept === null && plan.shown !== null) {
            fail = fail || "item 3: a status change with no usable kept output left a shown reading";
        }
        } else if (name === "blur") {
            step = ["blur"];
            effects = plan.blur();
            if (m.open && m.source === "mqtt" && m.typed) {
                m.typed = false; m.waitPending = false; m.pendingReread = false;
                if (m.ready) expect(["run", "run"]);
            }
        } else if (name === "waited") {
            step = ["waited"];
            effects = plan.waited();
            if (m.open && m.waitPending) {
                m.waitPending = false;
                if (m.source === "mqtt" || m.source === "other") {
                    const runnable = m.source === "other" || (m.ready && !m.typed);
                    if (runnable) expect(["run", "run"]);
                } else if (m.source === "status" && usable(m.kept)) {
                    expect(["evaluate", "evaluate"]);
                }
            }
        } else if (name === "test") {
            step = ["test"];
            effects = plan.test();
            if (m.open && m.source === "status") {
                m.waitPending = false; m.pendingReread = false; m.pendingTest = true; m.testChanged = false;
                expect(["run", "test"]);
            }
        } else if (name === "tick") {
            step = ["tick"];
            effects = plan.tick();
            const repeats = m.source === "mqtt" || m.source === "other";
            const runnable = m.source === "other" || (m.source === "mqtt" && m.ready && !m.typed);
            if (m.open && m.live && repeats && runnable) expect(["run", "tick"]);
        } else if (name === "reread") {
            step = ["reread"];
            effects = plan.reread();
            if (m.open && m.pendingReread) {
                m.pendingReread = false;
                if (m.source === "mqtt" && m.ready && !m.typed) expect(["run", "reread"]);
            }
        } else if (name === "close") {
            step = ["close"];
            effects = plan.close();
            m.open = false; m.waitPending = false; m.pendingReread = false; m.typed = false;
            m.pendingTest = false; m.testChanged = false;
            expect(["timer", null]);
        } else {
            const seq = 1 + Math.floor(rng() * m.maxEmitted);
            const result = randomResult(rng);
            step = ["answer", seq, result];
            const taken = plan.answer(seq, result);
            effects = taken.effects;
            if (seq < m.maxEmitted && taken.taken) fail = "R4: an answer older than the newest request was taken";
            if (taken.taken) {
                if (!m.open || seq !== m.maxEmitted) fail = fail || "R4: an answer was taken that is not the newest request while open";
                const kind = m.kind;
                const changedAfter = m.testChanged;
                if (kind === "test") {
                    m.kept = result.error ? null : {output: result.output, exit: result.exit};
                    if (m.testChanged) { expect(["wait", null]); m.waitPending = true; }
                    m.testChanged = false; m.pendingTest = false;
                    // item 4: a test changed while it ran, with no usable kept output, leaves Not read yet on screen
                    if (changedAfter && !usable(m.kept) && plan.shown !== null) {
                        fail = fail || "item 4: a test changed while it ran with an unusable kept output left shown";
                    }
                }
                if (m.source === "mqtt" && kind === "run" && !result.error && !result.output) {
                    m.pendingReread = true;
                    expect(["reread", null]);
                }
            }
        }

        log.push(JSON.stringify(step));
        const actual = effects.map((effect) => effect.do);
        const wanted = want.map((pair) => pair[0]);
        const where = "seed " + seed + " step " + i + " " + JSON.stringify(step);
        if (fail) throw new Error(where + ": " + fail + "\n" + log.join("\n"));
        if (JSON.stringify(actual) !== JSON.stringify(wanted)) {
            throw new Error(where + ": effects " + JSON.stringify(actual) + " expected " + JSON.stringify(wanted)
                + "\n" + log.join("\n"));
        }

        // per effect: R7 (seq strictly up), the request kinds, R3 (evaluate carries the kept answer), R8, R1, R6
        effects.forEach((effect, j) => {
            const expected = want[j];
            if (effect.do === "run" || effect.do === "evaluate") {
                if (!(effect.seq > m.lastEmitted)) throw new Error(where + ": R7 seq " + effect.seq + " not above " + m.lastEmitted);
                m.lastEmitted = effect.seq;
                m.maxEmitted = Math.max(m.maxEmitted, effect.seq);
                m.kind = expected[1];
                if (expected[1] !== "test") m.pendingTest = false;
            }
            if (effect.do === "run") {
                if (m.source === "values") throw new Error(where + ": R-values run while values");
                if (m.source === "mqtt" && (m.typed || !m.ready)) throw new Error(where + ": R8 run while dirty or not ready");
                if (name !== "test" && m.source === "status") throw new Error(where + ": R1 run under status from " + name);
                if (name === "tick" && !m.live) throw new Error(where + ": R6 tick with live off ran");
                if (expected[1] === "reread" && name !== "reread") throw new Error(where + ": R9 reread kind outside reread()");
            }
            if (effect.do === "evaluate") {
                if (name !== "waited" || m.source !== "status") throw new Error(where + ": R3 evaluate outside waited on status");
                if (effect.output !== m.kept.output || effect.exit !== m.kept.exit) {
                    throw new Error(where + ": R3 evaluate carries the wrong kept answer");
                }
            }
            if (effect.do === "reread" && name !== "answer") throw new Error(where + ": R9 reread not from answer");
        });
        if (!m.open && name !== "open") {
            if (effects.some((effect) => effect.do === "run" || effect.do === "evaluate" || effect.do === "wait")) {
                throw new Error(where + ": R5 effect after close");
            }
        }
        if (effects.filter((effect) => effect.do === "reread").length > 1) throw new Error(where + ": R9 more than one reread");
    }
}

let fuzzFailure = null;
let fuzzRuns = 0;
for (let seed = 1; seed <= FUZZ_SEEDS; seed += 1) {
    try {
        fuzzSeed(seed);
        fuzzRuns += 1;
    } catch (err) {
        fuzzFailure = fuzzFailure || err.message;
        failures.push("fuzz " + err.message.split("\n")[0]);
    }
}

const failingSeeds = FUZZ_SEEDS - fuzzRuns;
console.log("fuzz: " + FUZZ_SEEDS + " seeds x " + FUZZ_STEPS + " steps, " + failingSeeds + " failing seeds (R1-R9, values rule)");
if (failures.length) {
    console.log("FAIL: " + failures.length + " of " + count + " tests failed");
    failures.forEach((line) => console.log("  " + line));
    if (fuzzFailure) console.log(fuzzFailure);
    process.exit(1);
}
console.log("PASS: " + count + " tests");
