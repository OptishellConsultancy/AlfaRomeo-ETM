"use strict";

// Exercises tools/hmi/performance.js (VELOCE//OVERDRIVE HUD, Tier-1 schema)
// and tools/hmi/a90-performance-menu.js (the file:// status-file poller)
// against a small hand-rolled DOM. performance.js renders DOM-safely (text
// nodes via appendChild/removeChild, never innerHTML), so the mock elements
// below implement just enough of that surface — not a full jsdom.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const hmi = path.join(__dirname, "../tools/hmi");
const html = fs.readFileSync(path.join(hmi, "performance.html"), "utf8");

function makeElement(id) {
    let children = [];
    let override; // set only when code assigns el.textContent = "..." directly
    return {
        id,
        style: {},
        className: "",
        get firstChild() { return children[0] || null; },
        appendChild(child) { children.push(child); override = undefined; return child; },
        removeChild(child) {
            const i = children.indexOf(child);
            if (i >= 0) { children.splice(i, 1); }
            return child;
        },
        getElementsByTagName(tag) { return children.filter(c => c.tagName === tag); },
        get textContent() {
            if (override !== undefined) { return override; }
            return children.map(c => (c.tagName === "#text" ? c.data : c.textContent) || "").join("");
        },
        set textContent(value) { override = value; children = []; }
    };
}

const elements = new Map(Array.from(html.matchAll(/id="([^"]+)"/g), ([, id]) => [
    id, makeElement(id)
]));

// Reattach the nested <small>/<span> children performance.js's field()
// captures once and re-appends after each clear, mirroring performance.html.
function attachSmall(id, unit) {
    const el = elements.get(id);
    if (el) { el.appendChild({ tagName: "small", children: [], textContent: unit }); }
}
attachSmall("heat-v", "\u00b0C");
attachSmall("fuel", "%");
attachSmall("oil-level", "%");
attachSmall("ambient-temp", "\u00b0C");
attachSmall("odometer", "mi");
const enginePill = elements.get("engine-status");
if (enginePill) { enginePill.appendChild({ tagName: "span", children: [], textContent: "SYS OFFLINE" }); }

const timers = new Map();
let nextTimer = 0;
const window = {
    setTimeout(callback, delay) {
        timers.set(++nextTimer, { callback, delay });
        return nextTimer;
    },
    clearTimeout(timer) {
        timers.delete(timer);
    },
    setInterval() { return 0; }, // the demo/animator loops aren't under test here
    a90PerformanceNoDemo: true // suppress performance.js's self-demo fallback
};
vm.runInNewContext(fs.readFileSync(path.join(hmi, "performance.js"), "utf8"), {
    window,
    document: {
        getElementById: id => elements.get(id),
        createTextNode: data => ({ tagName: "#text", data })
    },
    Math
});

const page = window.a90PerformancePage;
const reading = id => elements.get(id).textContent;

// performance.js unconditionally schedules its startDemo() poll at load,
// even with a90PerformanceNoDemo set (the flag is only checked once the
// timer fires). Drop it so it doesn't pollute the timer assertions below.
timers.clear();
nextTimer = 0;

page.render(null);
assert.equal(reading("lateral-g"), "--");
assert.equal(reading("longitudinal-g"), "--");
assert.equal(reading("yaw-rate"), "--");
assert.equal(reading("slope"), "--");

page.render({
    lateralG: { value: 0, remainingMs: 250 },
    longitudinalG: { value: 0.75, remainingMs: 500 },
    yawRate: { value: 10, remainingMs: 750 },
    slope: { value: 2.5, remainingMs: 1000 }
});
assert.equal(reading("lateral-g"), "+0.00");
assert.equal(reading("longitudinal-g"), "+0.75");
assert.equal(reading("yaw-rate"), "+10");
assert.equal(reading("slope"), "+3");
assert.deepEqual(Array.from(timers.values(), timer => timer.delay), [250, 500, 750, 1000]);
const yawTimeout = timers.get(3).callback;
timers.get(1).callback();
assert.equal(reading("lateral-g"), "--");
assert.equal(reading("longitudinal-g"), "+0.75");

page.render({
    lateralG: { value: 0.5, remainingMs: 1000 },
    longitudinalG: { value: -0.25, remainingMs: 1000 },
    yawRate: { value: -5, remainingMs: 1000 },
    slope: { value: -1.5, remainingMs: 1000 }
});
yawTimeout();
assert.equal(reading("lateral-g"), "+0.50");
assert.equal(reading("longitudinal-g"), "-0.25");
assert.equal(reading("yaw-rate"), "-5");
assert.equal(reading("slope"), "-2");

// Fields outside Tier-1's wired scope (speed/gear/fuel/...) are never
// touched by the gyro publisher: a snapshot naming only them must still
// clear any gyro fields it omits, and must schedule no stray timers.
page.render({ speedKph: 90, gear: 3, fuelPercent: 62, oilLevelPercent: 88, ambientTempC: 14, odometerKm: 41280, engineStatus: "RUNNING" });
for (const id of ["lateral-g", "longitudinal-g", "yaw-rate", "slope"]) {
    assert.equal(reading(id), "--");
}
assert.equal(timers.size, 0);

let now = 5000;
let handler;
let request;
let source;
const frame = {
    contentWindow: window,
    hasAttribute: () => Boolean(source),
    getAttribute: () => "performance.html",
    setAttribute: (name, value) => { source = value; },
    removeAttribute: () => { source = undefined; }
};
window.jQuery = () => ({ on(events, selector, callback) {
    if (selector === "#a90PerformancePage") {
        handler = callback;
    }
} });
window.XMLHttpRequest = class {
    open(method, url) {
        assert.equal(method, "GET");
        assert.match(url, /^file:\/\/\/var\/volatile\/tmp\/a90-projection-status\/performance\?/);
    }
    send() { request = this; }
    abort() { this.aborted = true; }
    respond(payload) {
        this.status = 0;
        this.readyState = 4;
        this.responseText = payload;
        this.onreadystatechange();
    }
};
vm.runInNewContext(fs.readFileSync(path.join(hmi, "a90-performance-menu.js"), "utf8"), {
    window, document: { getElementById: () => frame }, Date: { now: () => now }
});
function poll() {
    Array.from(timers.values()).find(timer => timer.delay === 250).callback();
}

handler({ type: "pageShown" });
const snapshot = JSON.stringify({
    publishedAtMs: 4900,
    readings: {
        lateralG: { value: 0.25, remainingMs: 600 },
        longitudinalG: { value: -0.1, remainingMs: 500 },
        yawRate: { value: 5, remainingMs: 700 },
        slope: { value: 1.2, remainingMs: 200 }
    }
});
request.respond(snapshot);
assert.equal(reading("lateral-g"), "+0.25");
assert.equal(reading("longitudinal-g"), "-0.10");
assert.equal(reading("yaw-rate"), "+5");
assert.equal(reading("slope"), "+1");
const firstTimers = Array.from(timers).filter(([, timer]) => timer.delay !== 250);
assert.deepEqual(firstTimers.map(([, timer]) => timer.delay), [500, 400, 600, 100]);
now = 5250;
poll();
request.respond(snapshot);
assert.ok(firstTimers.every(([id]) => timers.has(id)));
poll();
request.respond(JSON.stringify({ publishedAtMs: now + 1, readings: {} }));
assert.equal(reading("lateral-g"), "--");
poll();
handler({ type: "pageHidden" });
assert.equal(request.aborted, true);
request.respond(snapshot);
assert.equal(reading("lateral-g"), "--");
assert.equal(timers.size, 0);

console.log("test_a90_performance_page.js: ok");
