(function (window, document, $) {
    "use strict";

    var container = document.getElementById("container");
    var taskManager = document.getElementById("taskmanager");
    if (!$ || !window.MutationObserver || !container || !taskManager) {
        return;
    }

    var hidden;
    var expiry;
    var epoch = 1;
    var hiddenClass = "a90FullscreenProjection";

    function restore() {
        if (expiry !== undefined) {
            window.clearTimeout(expiry);
            expiry = undefined;
        }
        if (hidden) {
            $(hidden).removeClass(hiddenClass);
            hidden = undefined;
        }
    }

    function invalidate() {
        ++epoch;
        restore();
    }

    function factoryState() {
        var pages = window.PM;
        var desktop = window.CM && window.CM.Desktop;
        var cameraClear = pages && pages.rvcManager &&
            pages.rvcManager.isDuringDisclaimer === false;
        var desktopClear = desktop && desktop.shouldBeVisible === false &&
            desktop.rvcActive === false &&
            typeof desktop.popupIsShown === "function" &&
            typeof desktop.sefetyPopupIsShown === "function" &&
            !desktop.popupIsShown() && !desktop.sefetyPopupIsShown();
        return {
            epoch: epoch,
            aaForeground: !!(pages && typeof pages.getCurrentPage === "function" &&
                pages.getCurrentPage() === "androidautoMain" &&
                $(container).hasClass("prjActive")),
            factoryInterruption: !!(document.hidden || !cameraClear || !desktopClear ||
                $(taskManager).hasClass("tmShown"))
        };
    }

    $(document).on("pageHidden.a90Sidebar", "#androidautoMain", invalidate);
    $(document).on("cmGoVisible.a90Sidebar cmPopupRequestStatus.a90Sidebar " +
        "cmProjectionAvailability.a90Sidebar rvcShown.a90Sidebar " +
        "rvcDisclaimerShown.a90Sidebar rvcHidden.a90Sidebar", invalidate);
    $(document).on("cmProjectionStatus.a90Sidebar", function (event) {
        var status = event.params;
        if (status && status.prjType === 0 && status.prjStatus !== 10 && status.prjStatus !== 15) {
            invalidate();
        }
    });
    $(document).on("visibilitychange.a90Sidebar", invalidate);
    $(window).on("pagehide.a90Sidebar", invalidate);

    var observer = new window.MutationObserver(function () {
        var state = factoryState();
        if (!state.aaForeground || state.factoryInterruption) {
            invalidate();
        }
    });
    observer.observe(container, { attributes: true, attributeFilter: ["class"] });
    observer.observe(taskManager, { attributes: true, attributeFilter: ["class"] });

    // The local bridge reads the state before querying a90_owner_sidebar_policy.
    // A delayed reply cannot hide the placeholder after a factory interruption.
    window.a90ProjectionSidebar = {
        state: factoryState,
        apply: function (replyEpoch, policy, remainingMs) {
            if (replyEpoch !== epoch) {
                return;
            }
            var placeholder = document.getElementById("androidautoRightPlaceholder");
            var state = factoryState();
            if (policy !== 1 || typeof remainingMs !== "number" ||
                !(remainingMs >= 1 && remainingMs <= 1000) ||
                !placeholder || !state.aaForeground || state.factoryInterruption) {
                invalidate();
                return;
            }
            if (hidden !== placeholder) {
                restore();
                hidden = placeholder;
                $(hidden).addClass(hiddenClass);
            }
            if (expiry !== undefined) {
                window.clearTimeout(expiry);
            }
            expiry = window.setTimeout(invalidate, remainingMs);
        }
    };
}(window, document, window.jQuery));
