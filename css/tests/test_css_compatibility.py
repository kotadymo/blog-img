from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))
import validate_css_compatibility as validator


ROOT = Path(__file__).resolve().parents[1]


class CssCompatibilityTests(unittest.TestCase):
    def test_css_class_inventory_ignores_comments(self):
        names = validator.css_classes("/* .fake */ .article .dialogue-line:hover { color: red }")
        self.assertEqual(names, {"article", "dialogue-line"})

    def test_fixture_parses_and_has_one_target_wrapper(self):
        tree, errors = validator.parse_html_file(ROOT / "tests" / "fixtures" / "valid-article.html")
        self.assertIsNotNone(tree)
        self.assertEqual(errors, [])
        wrappers = [node for node in tree.xpath("//*[@class]") if validator.has_class(node, "babok-series-article")]
        self.assertEqual(len(wrappers), 1)

    def test_dialogue_table_and_disclosure_fixture_shape(self):
        tree, _ = validator.parse_html_file(ROOT / "tests" / "fixtures" / "valid-article.html")
        rows = [node for node in tree.xpath("//*[@class]") if validator.has_class(node, "dialogue-line")]
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(rows[0].xpath('.//*[@class and contains(concat(" ",normalize-space(@class)," ")," dialogue-avatar ")]')), 1)
        self.assertEqual(len(tree.xpath('//table/ancestor::*[contains(concat(" ",normalize-space(@class)," ")," table-scroll ")]')), 1)
        self.assertEqual(len(tree.xpath("//details/summary")), 1)

    def test_index_rules_are_scoped_to_target_roots(self):
        css = (ROOT / "series-common.css").read_text(encoding="utf-8")
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        self.assertNotRegex(css, r"(?<![\w-])\.series-index(?!\.(?:babok|dmbok|cissp|togaf)-series-index)")


if __name__ == "__main__":
    unittest.main()
