(function () {
    "use strict";

    function readout(id, decimals, scaleMax) {
        var reading = document.getElementById(id);
        var unit = document.getElementById(id + "-unit");
        var scale = document.getElementById(id + "-scale");
        var timeout;
        var generation = 0;

        function update(sample) {
            window.clearTimeout(timeout);
            var current = ++generation;
            var valid = sample && typeof sample.value === "number" &&
                isFinite(sample.value) && typeof sample.remainingMs === "number" &&
                sample.remainingMs > 0 && sample.remainingMs <= 2147483647;

            reading.textContent = valid ? sample.value.toFixed(decimals) : "Unavailable";
            reading.className = valid ? "reading has-value" : "reading";
            unit.hidden = !valid;
            if (scale) {
                scale.hidden = !valid;
                var fraction = valid ? Math.max(0, Math.min(1, sample.value / scaleMax)) : 0;
                var angle = "rotate(" + (fraction * 240 - 120) + "deg)";
                scale.style.webkitTransform = angle;
                scale.style.transform = angle;
            }
            if (valid) {
                timeout = window.setTimeout(function () {
                    if (generation === current) {
                        update(null);
                    }
                }, sample.remainingMs);
            }
        }

        return update;
    }

    var oilPressure = readout("oil-pressure", 1);
    var boostPressure = readout("boost-pressure", 1, 30);
    var engineTorque = readout("engine-torque", 0, 600);

    // The publisher supplies validated measurements and remaining freshness in milliseconds.
    // A snapshot replaces all three readings. Pass null on disconnect or a vehicle change.
    window.a90PerformancePage = {
        render: function (snapshot) {
            oilPressure(snapshot && snapshot.oilPressurePsi);
            boostPressure(snapshot && snapshot.boostPressurePsi);
            engineTorque(snapshot && snapshot.engineTorqueNm);
        }
    };
}());
