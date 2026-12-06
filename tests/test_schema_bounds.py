import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from csvguard.schema import SchemaError, parse_schema


class TestSchemaBounds(unittest.TestCase):
    def test_reversed_bounds_raise_before_csv_is_read(self):
        for rule in (
            {"type": "int", "min": 10, "max": 2},
            {"type": "float", "min": 1.5, "max": 1.4},
            {"type": "date", "format": "%d/%m/%Y", "min": "01/02/2026", "max": "31/01/2026"},
            {"min_length": 4, "max_length": 2},
        ):
            with self.subTest(rule=rule):
                with self.assertRaisesRegex(SchemaError, "컬럼 'value'.*클 수 없습니다"):
                    parse_schema({"columns": [{"name": "value", **rule}]})

    def test_equal_ordered_and_one_sided_bounds_are_valid(self):
        for rule in (
            {"type": "int", "min": 2, "max": 2},
            {"type": "float", "min": 1.4, "max": 1.5},
            {"type": "date", "format": "%d/%m/%Y", "min": "31/01/2026", "max": "01/02/2026"},
            {"min_length": 2, "max_length": 2},
            {"type": "int", "min": 10},
        ):
            with self.subTest(rule=rule):
                result = parse_schema({"columns": [{"name": "value", **rule}]})
                self.assertEqual(result.columns[0].name, "value")
