from contextlib import redirect_stdout
import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools.hmi import stage_a90_sidebar


class A90HmiStageTest(unittest.TestCase):
    def test_performance_overlay_preserves_factory_menu_and_stages_assets(self):
        stock = (b'<html>\r\n<head></head>\r\n<body>\r\n'
                 b'<section id="apps">\r\n\t\t\t\t\t<div id="appsMain">\r\n'
                 b'\t\t\t\t\t\t<ul><li id="appCompass"></li>\r\n'
                 b'\t\t\t\t\t\t</ul>\r\n\t\t\t\t\t</div>\r\n'
                 b'\t\t\t\t\t<section id="ecoDrive"></section>\r\n'
                 b'</section>\r\n</body>\r\n</html>\r\n')
        with tempfile.TemporaryDirectory() as work:
            original = Path(work) / "stock.html"
            original.write_bytes(stock)
            output = Path(work) / "overlay"
            arguments = ["stage_a90_sidebar", str(original), str(output),
                         "--with-performance", "--with-runtime-sidebar"]
            with redirect_stdout(io.StringIO()), patch.object(sys, "argv", arguments), patch.object(
                    stage_a90_sidebar, "STOCK_INDEX_SHA256", hashlib.sha256(stock).hexdigest()):
                stage_a90_sidebar.main()
                stage_a90_sidebar.main()
            index = (output / "index.html").read_bytes()
            self.assertEqual(original.read_bytes(), stock)
            self.assertNotIn(b"\n", index.replace(b"\r\n", b""))
            self.assertLess(index.index(b'id="appCompass"'), index.index(b'id="appA90Performance"'))
            self.assertIn(b'moveTo="a90PerformancePage"', index)
            self.assertIn(b'id="a90PerformancePage" class="emptyTemplate" parent="appsMain"', index)
            self.assertIn(b'data-src="html/apps/performance/performance.html"', index)
            self.assertLess(index.index(stage_a90_sidebar.SCRIPT.encode()),
                            index.index(stage_a90_sidebar.RUNTIME_FEED.encode()))
            for relative, source in (
                ("html/apps/performance/performance.html", "performance.html"),
                ("html/apps/performance/performance.js", "performance.js"),
                ("html/apps/performance/performance.css", "performance.css"),
                (stage_a90_sidebar.PERFORMANCE_MENU_JS, "a90-performance-menu.js"),
                (stage_a90_sidebar.PERFORMANCE_MENU_CSS, "a90-performance-menu.css"),
                (stage_a90_sidebar.SCRIPT, "a90-sidebar.js"),
                (stage_a90_sidebar.RUNTIME_FEED, "a90-sidebar-feed.js"),
                (stage_a90_sidebar.STYLESHEET, "a90-sidebar.css"),
            ):
                self.assertEqual((output / relative).read_bytes(),
                                 (stage_a90_sidebar.ASSETS / source).read_bytes())
