"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const handlers = new Map();
const timers = new Map();
const classes = (initial = []) => ({ classes: new Set(initial) });
const elements = {
    container: classes(["prjActive"]),
    taskmanager: classes(),
    androidautoRightPlaceholder: classes(["factory"])
};
const document = { hidden: false, getElementById: id => elements[id] };
let onClassChange;
let nextTimer = 0;
let page = "androidautoMain";
let popup = false;
let safetyPopup = false;
const desktop = {
    shouldBeVisible: false,
    rvcActive: false,
    popupIsShown: () => popup,
    sefetyPopupIsShown: () => safetyPopup
};
const rvcManager = { isDuringDisclaimer: false };
const window = {
    PM: { getCurrentPage: () => page, rvcManager },
    CM: { Desktop: desktop },
    jQuery: element => ({
        on(names, selector, callback) {
            for (const name of names.split(" ")) {
                handlers.set(name, callback || selector);
            }
        },
        hasClass: name => element.classes.has(name),
        addClass: name => element.classes.add(name),
        removeClass: name => element.classes.delete(name)
    }),
    MutationObserver: function (callback) {
        onClassChange = callback;
        this.observe = () => {};
    },
    setTimeout(callback, delay) {
        timers.set(++nextTimer, { callback, delay });
        return nextTimer;
    },
    clearTimeout(timer) {
        timers.delete(timer);
    }
};
const source = path.join(__dirname, "../tools/hmi/a90-sidebar.js");
vm.runInNewContext(fs.readFileSync(source, "utf8"), { window, document });

const sidebar = window.a90ProjectionSidebar;
const send = (policy = 1, ttl = 500) => sidebar.apply(sidebar.state().epoch, policy, ttl);
const hidden = () => elements.androidautoRightPlaceholder.classes.has("a90FullscreenProjection");
const fire = (name, params) => handlers.get(name + ".a90Sidebar")({ params });

assert.equal(hidden(), false);
assert.equal(sidebar.state().aaForeground, true);
assert.equal(sidebar.state().factoryInterruption, false);
send(0);
assert.equal(hidden(), false);
send();
assert.equal(hidden(), true);
assert.equal(timers.get(nextTimer).delay, 500);

for (const event of ["cmGoVisible", "pageHidden", "cmPopupRequestStatus",
    "cmProjectionAvailability", "rvcShown", "rvcDisclaimerShown", "rvcHidden",
    "visibilitychange", "pagehide"]) {
    const previous = sidebar.state().epoch;
    fire(event);
    assert.equal(hidden(), false, event);
    sidebar.apply(previous, 1, 500);
    assert.equal(hidden(), false, "delayed reply after " + event);
    send();
    assert.equal(hidden(), true, "new reply after " + event);
}

fire("cmProjectionStatus", { prjType: 1, prjStatus: 11 });
assert.equal(hidden(), true);
fire("cmProjectionStatus", { prjType: 0, prjStatus: 14 });
assert.equal(hidden(), false);
send();
elements.taskmanager.classes.add("tmShown");
onClassChange();
assert.equal(hidden(), false);
send();
assert.equal(hidden(), false);
elements.taskmanager.classes.delete("tmShown");

for (const change of [
    enabled => { desktop.shouldBeVisible = enabled; },
    enabled => { desktop.rvcActive = enabled; },
    enabled => { rvcManager.isDuringDisclaimer = enabled; },
    enabled => { popup = enabled; },
    enabled => { safetyPopup = enabled; }
]) {
    change(true);
    assert.equal(sidebar.state().factoryInterruption, true);
    send();
    assert.equal(hidden(), false);
    change(false);
}

page = "carplayMain";
send();
assert.equal(hidden(), false);
page = "androidautoMain";
send();
const previous = sidebar.state().epoch;
timers.get(nextTimer).callback();
assert.equal(hidden(), false);
sidebar.apply(previous, 1, 500);
assert.equal(hidden(), false);
send(1, 1001);
assert.equal(hidden(), false);
send(1, NaN);
assert.equal(hidden(), false);
assert.deepEqual([...elements.androidautoRightPlaceholder.classes], ["factory"]);
