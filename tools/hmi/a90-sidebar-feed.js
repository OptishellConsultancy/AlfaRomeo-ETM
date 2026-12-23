(function (window, document, $) {
    "use strict";

    var sidebar = window.a90ProjectionSidebar;
    var container = document.getElementById("container");
    if (!sidebar || !container || !$ || !window.MutationObserver || !window.XMLHttpRequest) {
        return;
    }

    var timer;
    var request;
    var requestNumber = 0;
    var observedEpoch;
    var epochStarted;
    var appliedEpoch;
    var leaseMs = 600;

    function stopReading() {
        window.clearTimeout(timer);
        timer = undefined;
        if (request) {
            var previous = request;
            request = undefined;
            previous.abort();
        }
    }

    function refresh() {
        stopReading();
        var state = sidebar.state();
        if (!state.aaForeground || state.factoryInterruption) {
            return;
        }
        if (observedEpoch !== state.epoch) {
            observedEpoch = state.epoch;
            epochStarted = Date.now();
        }
        timer = window.setTimeout(refresh, 250);
        var xhr = new window.XMLHttpRequest();
        var epoch = state.epoch;
        request = xhr;
        xhr.onreadystatechange = function () {
            if (request !== xhr || xhr.readyState !== 4) {
                return;
            }
            request = undefined;
            var timestamp = xhr.responseText;
            var written = /^\d{1,16}\n$/.test(timestamp) ? Number(timestamp) : 0;
            var age = Date.now() - written;
            var current = sidebar.state();
            if (current.epoch !== epoch || !current.aaForeground || current.factoryInterruption) {
                return;
            }
            if ((xhr.status === 0 || xhr.status === 200) &&
                written >= epochStarted && age >= 0 && age < leaseMs) {
                sidebar.apply(epoch, 1, leaseMs - age);
                appliedEpoch = epoch;
            } else if (appliedEpoch === epoch) {
                sidebar.apply(epoch, 0, 0);
                appliedEpoch = undefined;
            }
        };
        try {
            // The stock GUI loads its HTML from the local filesystem.
            xhr.open("GET", "file:///var/volatile/tmp/a90-projection-status/wide?" + Date.now() +
                "-" + (++requestNumber), true);
            xhr.send(null);
        } catch (error) {
            request = undefined;
        }
    }

    $(document).on("pageShown.a90SidebarFeed pageHidden.a90SidebarFeed", "#androidautoMain", refresh);
    $(document).on("cmGoTransparent.a90SidebarFeed cmGoVisible.a90SidebarFeed " +
        "cmPopupRequestStatus.a90SidebarFeed cmProjectionStatus.a90SidebarFeed " +
        "cmProjectionAvailability.a90SidebarFeed rvcShown.a90SidebarFeed " +
        "rvcDisclaimerShown.a90SidebarFeed rvcHidden.a90SidebarFeed " +
        "visibilitychange.a90SidebarFeed", refresh);
    $(window).on("pagehide.a90SidebarFeed", stopReading);
    var observer = new window.MutationObserver(refresh);
    observer.observe(container, { attributes: true, attributeFilter: ["class"] });
    var taskManager = document.getElementById("taskmanager");
    if (taskManager) {
        observer.observe(taskManager, { attributes: true, attributeFilter: ["class"] });
    }
    refresh();
}(window, document, window.jQuery));
