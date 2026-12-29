/* VELOCE//OVERDRIVE performance HUD - Cyberpunk-2077 yellow build.
 *
 * Driven by window.a90PerformancePage.render(snapshot). Every field is optional
 * and carries its own freshness: { value: <number|string>, remainingMs: <int> }.
 * A field reverts to "--" (stale/absent) when its remainingMs elapses. Pass null
 * to clear everything (transport disconnect / vehicle change).
 *
 * Tier-1 schema (signals the ETM already receives via CPxyVehicle/VMOST):
 *   speedKph, gear, lateralG, longitudinalG, yawRate, slope,
 *   fuelPercent, oilLevelPercent, ambientTempC, odometerKm, engineStatus
 *
 * OVERHEAT: a thermal integrator fed by live gyro G-load. Sustained lateral/
 * longitudinal acceleration heats the "core"; past threshold the HUD flips red
 * and the OVERHEAT alarm shows. Heat only builds while the gyro feed is live and
 * registering real G - so the red state is also proof the gyro signal works. It
 * decays whenever the feed is calm or absent.
 *
 * ES5 only + -webkit- transforms: targets the stock A90 QtWebKit engine.
 * Rendering is DOM-safe: values become text nodes, never innerHTML.
 */
(function () {
    "use strict";

    var MAX_MS = 2147483647;
    var live = false; /* becomes true on the first real render(); cancels demo */

    function numericValid(s) {
        return s && typeof s.value === "number" && isFinite(s.value) &&
            typeof s.remainingMs === "number" && s.remainingMs > 0 && s.remainingMs <= MAX_MS;
    }
    function anyValid(s) {
        return s && s.value !== null && s.value !== undefined &&
            typeof s.remainingMs === "number" && s.remainingMs > 0 && s.remainingMs <= MAX_MS;
    }

    /* Set the element's leading text while preserving a static <small> unit child. */
    function setText(el, small, text) {
        if (!el) return;
        while (el.firstChild) { el.removeChild(el.firstChild); }
        el.appendChild(document.createTextNode(text));
        if (small) { el.appendChild(small); }
    }

    /* generic field: formatted text + per-field freshness timeout */
    function field(id, fmt, isValid, onChange) {
        var el = document.getElementById(id);
        var small = el ? el.getElementsByTagName("small")[0] : null;
        var ph = (el && el.id === "odometer") ? "------" : "--";
        var valid = isValid || numericValid;
        var timer, gen = 0;
        function set(sample) {
            window.clearTimeout(timer);
            var current = ++gen;
            var ok = valid(sample);
            setText(el, small, ok ? String(fmt(sample.value)) : ph);
            if (el) { el.className = el.className.replace(/\s*has-value/, "") + (ok ? " has-value" : ""); }
            if (onChange) { onChange(ok ? sample.value : null, ok); }
            if (ok) {
                timer = window.setTimeout(function () {
                    if (gen === current) { set(null); }
                }, sample.remainingMs);
            }
        }
        return set;
    }

    function round0(v) { return String(Math.round(v)); }
    function signed(d) { return function (v) { return (v >= 0 ? "+" : "") + v.toFixed(d); }; }
    function intComma(v) { return String(Math.round(v)).replace(/\B(?=(\d{3})+(?!\d))/g, ","); }

    /* bars (fuel / oil level) with reserved status colour */
    function bar(barId, lowAt, critAt) {
        var el = document.getElementById(barId);
        return function (value, ok) {
            if (!el) { return; }
            var pct = ok ? Math.max(0, Math.min(100, value)) : 0;
            el.style.width = pct + "%";
            var cls = "bar-fill";
            if (ok && value <= critAt) { cls += " crit"; }
            else if (ok && value <= lowAt) { cls += " low"; }
            el.className = cls;
        };
    }

    /* ---- thermal / overheat model ---- */
    var HEAT_GAIN = 55;   /* heat units per second per g */
    var HEAT_COOL = 12;   /* passive decay, units per second */
    var OVER_ON = 80, OVER_OFF = 60, WARM_AT = 60; /* hysteresis + warm colour */
    var HEAT_MAX = 110;
    var heat = 0, overheat = false;

    function heatColor() {
        if (heat >= OVER_ON) { return [255, 43, 43]; }   /* red */
        if (heat >= WARM_AT) { return [255, 155, 46]; }  /* amber */
        return [246, 255, 0];                            /* yellow */
    }

    /* engine status + warnings -> status pill (status colour + text, never colour-alone) */
    var pill = document.getElementById("engine-status");
    var pillText = pill ? pill.getElementsByTagName("span")[0] : null;
    var warnState = { fuel: 0, oil: 0, engine: "" };
    function paintPill() {
        if (!pill || !pillText) { return; }
        var cls = "status-pill", text = warnState.engine || "SYS OFFLINE";
        if (overheat) { cls += " over"; text = "OVERHEAT"; }
        else if (warnState.fuel === 2 || warnState.oil === 2) { cls += " crit"; text = warnState.oil === 2 ? "OIL LOW" : "FUEL LOW"; }
        else if (warnState.fuel === 1 || warnState.oil === 1) { cls += " warn"; text = warnState.oil === 1 ? "OIL CHECK" : "FUEL LOW"; }
        else if (warnState.engine && /RUN|ON|CRANK/i.test(warnState.engine)) { cls += " ok"; }
        pill.className = cls;
        pillText.textContent = text;
    }

    /* core-temp gauge + whole-stage overheat state */
    var stage = document.getElementById("stage");
    var heatFill = document.getElementById("heat-fill");
    var heatV = document.getElementById("heat-v");
    var heatVSmall = heatV ? heatV.getElementsByTagName("small")[0] : null;
    function paintHeat() {
        var warm = heat >= WARM_AT;
        if (heatFill) { heatFill.style.width = Math.min(100, heat) + "%"; heatFill.className = "heat-fill" + (warm ? " hot" : ""); }
        if (heatV) { setText(heatV, heatVSmall, String(Math.round(42 + heat * 0.9))); heatV.className = "heat-v" + (warm ? " hot" : ""); }
        if (stage) { stage.className = "stage" + (overheat ? " overheat" : ""); }
    }

    /* G-meter canvas */
    var canvas = document.getElementById("gmeter");
    var ctx = canvas && canvas.getContext ? canvas.getContext("2d") : null;
    var W = 280, H = 280, CX = W / 2, CY = H / 2, R = 124; /* R = 1.0 g */
    var gLat = 0, gLon = 0, gLatOk = false, gLonOk = false;
    var trail = [];

    function rgba(c, a) { return "rgba(" + c[0] + "," + c[1] + "," + c[2] + "," + a + ")"; }

    function drawG() {
        if (!ctx) { return; }
        var gOk = gLatOk || gLonOk;
        var col = heatColor();
        ctx.clearRect(0, 0, W, H);
        ctx.lineWidth = 1;
        var rings = [0.5, 1.0], i;
        for (i = 0; i < rings.length; i++) {
            ctx.beginPath();
            ctx.arc(CX, CY, R * rings[i], 0, Math.PI * 2, false);
            ctx.strokeStyle = rgba(col, rings[i] === 1.0 ? 0.5 : 0.24);
            ctx.stroke();
        }
        ctx.strokeStyle = rgba(col, 0.18);
        ctx.beginPath();
        ctx.moveTo(CX - R, CY); ctx.lineTo(CX + R, CY);
        ctx.moveTo(CX, CY - R); ctx.lineTo(CX, CY + R);
        ctx.stroke();
        ctx.fillStyle = "rgba(40,230,255,0.85)"; ctx.font = "11px monospace"; ctx.textAlign = "center";
        ctx.fillText("0.5g", CX, CY - R * 0.5 - 4);
        ctx.fillText("1.0g", CX, CY - R - 4);

        var t;
        for (t = 0; t < trail.length; t++) {
            ctx.beginPath();
            ctx.arc(trail[t].x, trail[t].y, 4, 0, Math.PI * 2, false);
            ctx.fillStyle = rgba(col, (t + 1) / trail.length * 0.5);
            ctx.fill();
        }
        if (gOk) {
            var x = CX + Math.max(-1.4, Math.min(1.4, gLat)) * R;
            var y = CY + Math.max(-1.4, Math.min(1.4, gLon)) * R; /* +lon (accel) downward */
            trail.push({ x: x, y: y }); if (trail.length > 10) { trail.shift(); }
            ctx.shadowColor = rgba(col, 0.9); ctx.shadowBlur = overheat ? 26 : 18;
            ctx.beginPath(); ctx.arc(x, y, 9, 0, Math.PI * 2, false); ctx.fillStyle = rgba(col, 1); ctx.fill();
            ctx.shadowBlur = 0;
            ctx.beginPath(); ctx.arc(x, y, 3, 0, Math.PI * 2, false); ctx.fillStyle = "#fff"; ctx.fill();
        } else {
            trail.length = 0;
            ctx.beginPath(); ctx.arc(CX, CY, 5, 0, Math.PI * 2, false);
            ctx.fillStyle = "rgba(88,85,53,0.9)"; ctx.fill();
        }
    }

    /* 20 fps animator: integrate heat from live G, repaint gauge + stage */
    function tick() {
        var dt = 0.05;
        var gMag = (gLatOk || gLonOk) ? Math.sqrt(gLat * gLat + gLon * gLon) : 0;
        heat += dt * (gMag * HEAT_GAIN - HEAT_COOL);
        if (heat < 0) { heat = 0; } else if (heat > HEAT_MAX) { heat = HEAT_MAX; }
        var was = overheat;
        if (!overheat && heat >= OVER_ON) { overheat = true; }
        else if (overheat && heat <= OVER_OFF) { overheat = false; }
        paintHeat();
        if (was !== overheat) { paintPill(); }
        drawG();
    }

    /* wire fields */
    var setSpeed = field("speed", round0);
    var setGear = field("gear", function (v) { return v; }, anyValid);
    var setLat = field("lateral-g", signed(2), numericValid,
        function (v, ok) { gLat = ok ? v : 0; gLatOk = ok; });
    var setLon = field("longitudinal-g", signed(2), numericValid,
        function (v, ok) { gLon = ok ? v : 0; gLonOk = ok; });
    var setYaw = field("yaw-rate", signed(0));
    var setSlope = field("slope", signed(0));
    var setAmbient = field("ambient-temp", round0);

    /* Odometer: the ETM carries distance in km; show miles as the primary reading
       (UK car) with the km value smaller beneath. */
    var KM_TO_MI = 0.621371;
    var odoKmEl = document.getElementById("odometer-km");
    function setOdoKm(km, ok) {
        if (!odoKmEl) { return; }
        odoKmEl.textContent = (ok ? intComma(km) : "------") + " km";
        odoKmEl.className = "odo-km" + (ok ? " has-value" : "");
    }
    var setOdo = field("odometer", function (km) { return intComma(km * KM_TO_MI); }, numericValid,
        function (km, ok) { setOdoKm(km, ok); });

    var fuelBar = bar("fuel-bar", 15, 7);
    var oilBar = bar("oil-bar", 25, 12);
    var setFuel = field("fuel", round0, numericValid,
        function (v, ok) { fuelBar(v, ok); warnState.fuel = !ok ? 0 : (v <= 7 ? 2 : (v <= 15 ? 1 : 0)); paintPill(); });
    var setOil = field("oil-level", round0, numericValid,
        function (v, ok) { oilBar(v, ok); warnState.oil = !ok ? 0 : (v <= 12 ? 2 : (v <= 25 ? 1 : 0)); paintPill(); });
    var setEngine = field("__engine_noop__", function () { return ""; }, anyValid,
        function (v, ok) { warnState.engine = ok ? String(v) : ""; paintPill(); });

    function apply(snap, key, setter) { setter(snap ? snap[key] : null); }

    window.a90PerformancePage = {
        render: function (snapshot) {
            live = true;
            apply(snapshot, "speedKph", setSpeed);
            apply(snapshot, "gear", setGear);
            apply(snapshot, "lateralG", setLat);
            apply(snapshot, "longitudinalG", setLon);
            apply(snapshot, "yawRate", setYaw);
            apply(snapshot, "slope", setSlope);
            apply(snapshot, "fuelPercent", setFuel);
            apply(snapshot, "oilLevelPercent", setOil);
            apply(snapshot, "ambientTempC", setAmbient);
            apply(snapshot, "odometerKm", setOdo);
            apply(snapshot, "engineStatus", setEngine);
        }
    };

    paintHeat();
    drawG();
    window.setInterval(tick, 50);

    /* Standalone demo so the page shows life when opened without a publisher.
       The first real render() sets live=true and this stops. Suppress with
       window.a90PerformanceNoDemo = true. */
    function startDemo() {
        if (live || window.a90PerformanceNoDemo) { return; }
        var t = 0, fresh = 1500;
        var timer = window.setInterval(function () {
            t += 0.08;
            var speed = 90 + 55 * Math.sin(t * 0.6) + 25 * Math.sin(t * 0.21);
            var lat = 0.78 * Math.sin(t * 1.3);
            var lon = 0.62 * Math.cos(t * 0.9) - 0.1;
            window.a90PerformancePage.render({
                speedKph: { value: Math.max(0, speed), remainingMs: fresh },
                gear: { value: Math.max(1, Math.min(6, Math.round(speed / 35) + 1)), remainingMs: fresh },
                lateralG: { value: lat, remainingMs: fresh },
                longitudinalG: { value: lon, remainingMs: fresh },
                yawRate: { value: 40 * lat, remainingMs: fresh },
                slope: { value: 6 * Math.sin(t * 0.3), remainingMs: fresh },
                fuelPercent: { value: 62, remainingMs: fresh },
                oilLevelPercent: { value: 88, remainingMs: fresh },
                ambientTempC: { value: 14, remainingMs: fresh },
                odometerKm: { value: 41280, remainingMs: fresh },
                engineStatus: { value: "RUNNING", remainingMs: fresh }
            });
            live = false; /* demo's own render() must not latch the live flag */
        }, 80);
        window.__a90DemoTimer = timer;
    }
    window.setTimeout(startDemo, 700);
}());
