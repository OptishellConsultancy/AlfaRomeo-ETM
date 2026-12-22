"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const hmi = path.join(__dirname, "../tools/hmi");
const html = fs.readFileSync(path.join(hmi, "performance.html"), "utf8");
const elements = new Map(Array.from(html.matchAll(/id="([^"]+)"/g), ([, id]) => [
    id, { firstElementChild: { style: {} } }
]));
const timers = new Map();
let nextTimer = 0;
const window = {
    setTimeout(callback, delay) {
        timers.set(++nextTimer, { callback, delay });
        return nextTimer;
    },
    clearTimeout(timer) {
        timers.delete(timer);
    }
};
vm.runInNewContext(fs.readFileSync(path.join(hmi, "performance.js"), "utf8"), {
    window,
    document: { getElementById: id => elements.get(id) }
});

const page = window.a90PerformancePage;
const reading = id => elements.get(id).textContent;
const expired = { value: 38, remainingMs: 0 };
page.render(null);
assert.equal(reading("oil-pressure"), "Unavailable");
assert.equal(elements.get("boost-pressure-scale").hidden, true);

page.render({
    oilPressurePsi: { value: 0, remainingMs: 250 },
    boostPressurePsi: { value: 32, remainingMs: 500 },
    engineTorqueNm: expired
});
assert.equal(reading("oil-pressure"), "0.0");
assert.equal(reading("boost-pressure"), "32.0");
assert.equal(reading("engine-torque"), "Unavailable");
assert.equal(elements.get("boost-pressure-scale").firstElementChild.style.width, "100%");
assert.deepEqual(Array.from(timers.values(), timer => timer.delay), [250, 500]);
const boostTimeout = timers.get(2).callback;
timers.get(1).callback();
assert.equal(reading("oil-pressure"), "Unavailable");
assert.equal(reading("boost-pressure"), "32.0");

page.render({
    oilPressurePsi: { value: "42", remainingMs: 1000 },
    boostPressurePsi: { value: -2.5, remainingMs: 1000 },
    engineTorqueNm: { value: 156.3, remainingMs: 1000 }
});
boostTimeout();
assert.equal(reading("oil-pressure"), "Unavailable");
assert.equal(reading("boost-pressure"), "-2.5");
assert.equal(reading("engine-torque"), "156");
assert.equal(elements.get("boost-pressure-scale").firstElementChild.style.width, "0%");

page.render({ oilTemperatureC: 105, pressureMbar: 2500, batteryVolts: 13.7 });
for (const id of ["oil-pressure", "boost-pressure", "engine-torque"]) {
    assert.equal(reading(id), "Unavailable");
    assert.equal(elements.get(id + "-unit").hidden, true);
}
assert.equal(timers.size, 0);
