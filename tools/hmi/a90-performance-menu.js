(function ($) {
    "use strict";

    $(document).on("a90PerformanceSelected", function () {
        $("#appMenuLabel").removeAttr("i18n").text("Performance");
    });

    $(document).on("pageShown pageHidden", "#a90PerformancePage", function (event) {
        var frame = document.getElementById("a90PerformanceFrame");
        if (event.type === "pageShown") {
            if (!frame.hasAttribute("src")) {
                frame.setAttribute("src", frame.getAttribute("data-src"));
            }
        } else {
            frame.removeAttribute("src");
        }
    });
}(window.jQuery));
