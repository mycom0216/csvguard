import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from csvguard.cli import main  # noqa: E402
from csvguard.mask import mask_value  # noqa: E402
from csvguard.report import render_json, render_md  # noqa: E402
from csvguard.schema import SchemaError, load_schema, parse_schema  # noqa: E402
from csvguard.validator import validate_file  # noqa: E402

SAMPLES = ROOT / "samples"
FAKE_SECRETS = ["minjun.kim@example.com", "seoyeon.lee@example.com", "doyun.park@example.com",
                "010-0000-0001", "010-0000-0002", "010-0000-0004", "010-0000-0005"]


def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class TmpCsv:
    """임시 CSV + 스키마를 만들어 검증 결과를 돌려주는 헬퍼."""

    def __init__(self, tc):
        self._dir = tempfile.TemporaryDirectory()
        tc.addCleanup(self._dir.cleanup)
        self.dir = Path(self._dir.name)

    def check(self, content, columns, **extra):
        data = content if isinstance(content, bytes) else content.encode("utf-8")
        p = self.dir / "t.csv"
        p.write_bytes(data)
        return validate_file(p, parse_schema({"columns": columns, **extra}))


def rules(report):
    return [(i.rule, i.line) for i in report.issues]


class TestSchema(unittest.TestCase):
    def bad(self, data):
        with self.assertRaises(SchemaError):
            parse_schema(data)

    def test_rejects_invalid_schemas(self):
        self.bad({})
        self.bad({"columns": []})
        self.bad({"columns": [{"name": "a", "type": "uuid"}]})
        self.bad({"columns": [{"name": "a", "type": "enum"}]})
        self.bad({"columns": [{"name": "a", "pattern": "("}]})
        self.bad({"columns": [{"name": "a"}, {"name": "a"}]})
        self.bad({"columns": [{"name": "a", "type": "int", "min": "x"}]})
        self.bad({"columns": [{"name": "a", "type": "string", "min": 1}]})
        self.bad({"columns": [{"name": "a"}], "unique_together": [["a", "zzz"]]})

    def test_loads_sample_schemas(self):
        for f in SAMPLES.glob("*.schema.json"):
            self.assertTrue(load_schema(f).columns, f.name)

    def test_invalid_json_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.json"
            p.write_text("{not json", encoding="utf-8")
            with self.assertRaises(SchemaError):
                load_schema(p)


class TestRules(unittest.TestCase):
    def setUp(self):
        self.t = TmpCsv(self)

    def test_clean_file_has_no_issues(self):
        r = self.t.check("id,name\n1,a\n2,b\n", [{"name": "id", "type": "int"}, {"name": "name"}])
        self.assertEqual(r.issues, [])
        self.assertEqual(r.rows, 2)

    def test_malformed_quote_is_an_input_error(self):
        csv_path = self.t.dir / "malformed.csv"
        schema_path = self.t.dir / "schema.json"
        schema_path.write_text('{"columns":[{"name":"name"}]}', encoding="utf-8")
        for malformed in ('name\n"unterminated\n', '"unterminated\n'):
            with self.subTest(csv=malformed):
                csv_path.write_text(malformed, encoding="utf-8")
                code, out, err = run_cli("validate", str(csv_path), "--schema", str(schema_path),
                                         "--format", "json", "--fail-on", "high")
                self.assertEqual(code, 2)
                self.assertEqual(out, "")
                self.assertIn("CSV 형식 오류", err)

    def test_valid_multiline_quoted_value_still_parses(self):
        report = self.t.check('name\n"two\nlines"\n', [{"name": "name"}])
        self.assertEqual(report.rows, 1)
        self.assertEqual(report.issues, [])

    def test_missing_and_extra_column(self):
        r = self.t.check("id,zzz\n1,x\n", [{"name": "id", "type": "int"}, {"name": "name"}])
        self.assertEqual(sorted(rules(r)), [("CV001", 1), ("CV002", 1)])

    def test_duplicate_header(self):
        r = self.t.check("id,id\n1,2\n", [{"name": "id", "type": "int"}])
        self.assertIn(("CV012", 1), rules(r))

    def test_row_length_mismatch_reports_line(self):
        r = self.t.check("a,b\n1,2\n3\n4,5,6\n", [{"name": "a"}, {"name": "b"}])
        self.assertEqual(rules(r), [("CV003", 3), ("CV003", 4)])

    def test_type_errors(self):
        cols = [{"name": "i", "type": "int"}, {"name": "f", "type": "float"}, {"name": "d", "type": "date"}]
        r = self.t.check("i,f,d\n1.5,x,2026-13-01\n2,nan,2026-01-01\n", cols)
        self.assertEqual(rules(r), [("CV004", 2), ("CV004", 2), ("CV004", 2), ("CV004", 3)])

    def test_null_violation_and_nullable(self):
        cols = [{"name": "a"}, {"name": "b", "nullable": True}]
        r = self.t.check("a,b\n,\nx,\n", cols)
        self.assertEqual(rules(r), [("CV005", 2)])

    def test_range_and_length(self):
        cols = [{"name": "n", "type": "int", "min": 1, "max": 10},
                {"name": "s", "min_length": 2, "max_length": 3},
                {"name": "d", "type": "date", "max": "2026-12-31"}]
        r = self.t.check("n,s,d\n0,ab,2026-01-01\n11,a,2027-01-01\n5,abcd,2026-12-31\n", cols)
        self.assertEqual(rules(r), [("CV006", 2), ("CV006", 3), ("CV006", 3), ("CV006", 3), ("CV006", 4)])

    def test_pattern_and_enum(self):
        cols = [{"name": "c", "pattern": "[A-Z]{2}\\d"}, {"name": "e", "type": "enum", "values": ["x", "y"]}]
        r = self.t.check("c,e\nAB1,x\nab1,z\n", cols)
        self.assertEqual(rules(r), [("CV007", 3), ("CV008", 3)])

    def test_pattern_is_full_match(self):
        r = self.t.check("c\nAB12\n", [{"name": "c", "pattern": "[A-Z]{2}\\d"}])
        self.assertEqual(rules(r), [("CV007", 2)])

    def test_unique_and_unique_together(self):
        cols = [{"name": "id", "type": "int", "unique": True}, {"name": "a"}, {"name": "b"}]
        r = self.t.check("id,a,b\n1,x,y\n2,x,y\n1,p,q\n", cols, unique_together=[["a", "b"]])
        self.assertEqual(rules(r), [("CV009", 3), ("CV009", 4)])
        self.assertIn("처음 2줄", r.issues[0].message)

    def test_empty_values_do_not_count_as_duplicates(self):
        r = self.t.check("id\n\n1\n", [{"name": "id", "type": "int", "nullable": True, "unique": True}])
        self.assertEqual(r.issues, [])

    # 한 CSV 레코드가 여러 물리 줄을 사용할 수 있다. 오류 번호는 가져온 레코드 순번이 아니라 원본에서 찾을 수 있어야 한다.
    def test_quoted_newline_keeps_line_numbers(self):
        r = self.t.check('a,b\n"x\ny",1\nbad,2\n', [{"name": "a", "pattern": "[xy\\n]+"}, {"name": "b"}])
        self.assertEqual(rules(r), [("CV007", 4)])

    def test_empty_file_is_error(self):
        with self.assertRaises(ValueError):
            self.t.check("", [{"name": "a"}])


class TestEncoding(unittest.TestCase):
    def setUp(self):
        self.t = TmpCsv(self)

    def test_bom_is_low_and_header_still_matches(self):
        r = self.t.check(b"\xef\xbb\xbfid\n1\n", [{"name": "id", "type": "int"}])
        self.assertEqual([(i.rule, i.severity) for i in r.issues], [("CV010", "LOW")])

    def test_invalid_utf8_bytes_flagged_high(self):
        r = self.t.check(b"a\nok\n\xff\xfe\n", [{"name": "a", "nullable": True}])
        self.assertEqual([(i.rule, i.severity, i.line) for i in r.issues], [("CV010", "HIGH", 3)])

    def test_literal_replacement_char_flagged(self):
        r = self.t.check("a\n깨\ufffd짐\n", [{"name": "a"}])
        self.assertEqual(rules(r), [("CV010", 2)])


class TestMasking(unittest.TestCase):
    def setUp(self):
        self.t = TmpCsv(self)

    def test_mask_value_unit(self):
        self.assertNotIn("kim", mask_value("kim@example.com"))
        self.assertNotIn("1234", mask_value("call 010-1234-5678 now"))
        self.assertTrue(mask_value("010-1234-5678").endswith("78"))
        self.assertEqual(mask_value("secret", pii=True), "[MASKED len=6]")
        self.assertEqual(mask_value("hello"), "hello")

    def test_declared_pii_never_printed(self):
        cols = [{"name": "email", "pii": True, "pattern": "NOPE"}]
        r = self.t.check("email\nsecret.person@example.com\n", cols)
        self.assertEqual(rules(r), [("CV007", 2)])
        for out in (render_md(r), render_json(r)):
            self.assertNotIn("secret.person", out)
            self.assertNotIn("example.com", out)
            self.assertIn("MASKED", out)

    def test_undeclared_pii_in_value_is_masked_and_cv011_reported(self):
        cols = [{"name": "note", "type": "int"}]
        r = self.t.check("note\nreach me at a.b@example.com\n", cols)
        self.assertIn("CV004", [i.rule for i in r.issues])
        for out in (render_md(r), render_json(r)):
            self.assertNotIn("a.b@example.com", out)

    def test_cv011_for_undeclared_columns(self):
        r = self.t.check("id,contact\n1,x@example.com\n2,010-1111-2222\n3,plain\n",
                         [{"name": "id", "type": "int"}, {"name": "contact"}])
        cv11 = [i for i in r.issues if i.rule == "CV011"]
        self.assertEqual(len(cv11), 1)
        self.assertIn("2건", cv11[0].message)
        for out in (render_md(r), render_json(r)):
            self.assertNotIn("x@example.com", out)
            self.assertNotIn("1111-2222", out)

    def test_all_sample_reports_never_leak_fake_pii(self):
        for csv_name, schema in (("users.csv", "users"), ("orders_bad.csv", "orders"),
                                 ("members_encoding.csv", "members")):
            r = validate_file(SAMPLES / csv_name, load_schema(SAMPLES / f"{schema}.schema.json"))
            for out in (render_md(r), render_json(r)):
                for secret in FAKE_SECRETS:
                    self.assertNotIn(secret, out, f"{csv_name} leaked {secret}")


class TestSamples(unittest.TestCase):
    def run_sample(self, csv_name, schema):
        return validate_file(SAMPLES / csv_name, load_schema(SAMPLES / f"{schema}.schema.json"))

    def test_users_clean(self):
        r = self.run_sample("users.csv", "users")
        self.assertEqual((r.rows, r.issues), (6, []))

    def test_orders_bad(self):
        r = self.run_sample("orders_bad.csv", "orders")
        self.assertEqual(rules(r), [("CV004", 3), ("CV006", 4), ("CV007", 4), ("CV008", 5), ("CV009", 5),
                                    ("CV004", 6), ("CV005", 7), ("CV003", 8), ("CV009", 9)])

    def test_members_encoding(self):
        r = self.run_sample("members_encoding.csv", "members")
        self.assertEqual(sorted(i.rule for i in r.issues),
                         ["CV001", "CV002", "CV006", "CV008", "CV010", "CV010", "CV011"])
        bom = [i for i in r.issues if i.rule == "CV010" and i.line == 1][0]
        self.assertEqual(bom.severity, "LOW")


class TestCli(unittest.TestCase):
    ARGS = (str(SAMPLES / "orders_bad.csv"), "--schema", str(SAMPLES / "orders.schema.json"))

    def test_md_and_json_output(self):
        code, out, _ = run_cli("validate", *self.ARGS)
        self.assertEqual(code, 0)
        self.assertIn("# CsvGuard 리포트", out)
        code, out, _ = run_cli("validate", *self.ARGS, "--format", "json")
        data = json.loads(out)
        self.assertEqual(data["total_issues"], 9)
        self.assertEqual(data["by_severity"], {"HIGH": 6, "MEDIUM": 3})

    def test_fail_on_thresholds(self):
        self.assertEqual(run_cli("validate", *self.ARGS, "--fail-on", "high")[0], 1)
        clean = (str(SAMPLES / "users.csv"), "--schema", str(SAMPLES / "users.schema.json"))
        self.assertEqual(run_cli("validate", *clean, "--fail-on", "low")[0], 0)

    def test_fail_on_respects_severity(self):
        with tempfile.TemporaryDirectory() as d:
            c, s = Path(d) / "a.csv", Path(d) / "s.json"
            c.write_bytes(b"\xef\xbb\xbfid\n1\n")
            s.write_text(json.dumps({"columns": [{"name": "id", "type": "int"}]}), encoding="utf-8")
            self.assertEqual(run_cli("validate", str(c), "--schema", str(s), "--fail-on", "high")[0], 0)
            self.assertEqual(run_cli("validate", str(c), "--schema", str(s), "--fail-on", "low")[0], 1)

    # 출력 상한은 표시할 상세 건수만 줄인다. 전체 집계와 정책 판단에 필요한 발견 건수는 줄이면 안 된다.
    def test_max_errors_truncates_list_but_keeps_totals(self):
        _, out, _ = run_cli("validate", *self.ARGS, "--format", "json", "--max-errors", "3")
        data = json.loads(out)
        self.assertEqual((data["total_issues"], data["shown"], len(data["issues"])), (9, 3, 3))
        self.assertTrue(data["truncated"])
        _, md, _ = run_cli("validate", *self.ARGS, "--max-errors", "3")
        self.assertIn("생략됨", md)

    def test_exit_code_2_on_bad_input(self):
        code, _, err = run_cli("validate", "nope.csv", "--schema", str(SAMPLES / "orders.schema.json"))
        self.assertEqual(code, 2)
        self.assertIn("오류", err)
        with tempfile.TemporaryDirectory() as d:
            s = Path(d) / "s.json"
            s.write_text("{}", encoding="utf-8")
            self.assertEqual(run_cli("validate", self.ARGS[0], "--schema", str(s))[0], 2)

    def test_invalid_max_errors_is_rejected(self):
        with self.assertRaises(SystemExit):
            run_cli("validate", *self.ARGS, "--max-errors", "0")

    def test_module_entrypoint(self):
        p = subprocess.run([sys.executable, "-m", "csvguard", "validate", *self.ARGS, "--format", "json"],
                           cwd=ROOT, capture_output=True, env={"PYTHONPATH": str(ROOT / "src"), "SYSTEMROOT": "C:\\Windows"})
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf-8", "replace"))
        self.assertEqual(json.loads(p.stdout.decode("utf-8"))["total_issues"], 9)


if __name__ == "__main__":
    unittest.main()
