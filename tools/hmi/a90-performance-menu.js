(function (window, document, $) {
    "use strict";

    var frame;
    var timer;
    var request;
    var requestNumber = 0;
    var lastResponse;

    function stopReading() {
        window.clearTimeout(timer);
        if (request) {
            var previous = request;
            request = undefined;
            previous.abort();
        }
    }

    function freshReading(reading, age) {
        if (!reading || typeof reading.value !== "number" || !isFinite(reading.value) ||
            typeof reading.remainingMs !== "number" || reading.remainingMs > 2147483647 ||
            !(reading.remainingMs > age)) {
            return null;
        }
        return { value: reading.value, remainingMs: reading.remainingMs - age };
    }

    function refresh() {
        stopReading();
        timer = window.setTimeout(refresh, 250);
        var page = frame.contentWindow && frame.contentWindow.a90PerformancePage;
        if (!page) {
            return;
        }
        var xhr = new window.XMLHttpRequest();
        request = xhr;
        xhr.onreadystatechange = function () {
            if (request !== xhr || xhr.readyState !== 4) {
                return;
            }
            request = undefined;
            var response = (xhr.status === 0 || xhr.status === 200) ? xhr.responseText : "";
            if (response === lastResponse) {
                return;
            }
            lastResponse = response;
            var snapshot;
            try {
                snapshot = JSON.parse(response);
            } catch (error) {
                page.render(null);
                return;
            }
            var written = snapshot && snapshot.publishedAtMs;
            var age = Date.now() - written;
            var readings = snapshot && snapshot.readings;
            if (typeof written !== "number" || written <= 0 || !(age >= 0) || !readings) {
                page.render(null);
                return;
            }
            page.render({
                lateralG: freshReading(readings.lateralG, age),
                longitudinalG: freshReading(readings.longitudinalG, age),
                yawRate: freshReading(readings.yawRate, age),
                slope: freshReading(readings.slope, age)
            });
        };
        try {
            xhr.open("GET", "file:///var/volatile/tmp/a90-projection-status/performance?" +
                Date.now() + "-" + (++requestNumber), true);
            xhr.send(null);
        } catch (error) {
            request = undefined;
            lastResponse = undefined;
            page.render(null);
        }
    }

    $(document).on("a90PerformanceSelected", function () {
        $("#appMenuLabel").removeAttr("i18n").text("Performance");
    });

    $(document).on("pageShown pageHidden", "#a90PerformancePage", function (event) {
        if (event.type === "pageShown") {
            frame = document.getElementById("a90PerformanceFrame");
            if (!frame.hasAttribute("src")) {
                frame.setAttribute("src", frame.getAttribute("data-src"));
                lastResponse = undefined;
                if (window.XMLHttpRequest) {
                    refresh();
                }
            }
        } else if (frame) {
            stopReading();
            var page = frame.contentWindow && frame.contentWindow.a90PerformancePage;
            if (page) {
                page.render(null);
            }
            frame.removeAttribute("src");
            frame = undefined;
        }
    });
}(window, document, window.jQuery));
