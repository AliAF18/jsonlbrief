import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from jsonlbrief import main, profile_jsonl


class JsonlBriefTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="jsonlbrief-test-")
        self.base = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, text, name="data.jsonl", encoding="utf-8"):
        path = self.base / name
        path.write_text(text, encoding=encoding)
        return path

    def run_cli(self, *args):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(list(args))
        return code, stdout.getvalue(), stderr.getvalue()

    def fields(self, profile):
        return {item.path: item for item in profile.fields}

    def test_nested_fields_and_missing(self):
        path = self.write(
            '{"id":"a","meta":{"source":"web","tokens":10},"tags":[1,2],"score":0.9,"ok":true}\n'
            '{"id":"b","meta":{"source":"api"},"tags":[],"score":null,"ok":false}\n'
            '{"id":"c","meta":null,"tags":[1],"ok":true}\n'
        )
        profile = profile_jsonl(str(path))
        fields = self.fields(profile)

        self.assertEqual(profile.records, 3)
        self.assertEqual(fields["id"].present, 3)
        self.assertEqual(fields["meta"].present, 3)
        self.assertEqual(fields["meta"].nulls, 1)
        self.assertEqual(fields["meta"].kind, "object")
        self.assertEqual(fields["meta.source"].present, 2)
        self.assertEqual(fields["meta.source"].missing, 1)
        self.assertEqual(fields["meta.tokens"].present, 1)
        self.assertEqual(fields["meta.tokens"].missing, 2)
        self.assertEqual(fields["score"].present, 2)
        self.assertEqual(fields["score"].missing, 1)
        self.assertEqual(fields["score"].nulls, 1)
        self.assertEqual(fields["score"].kind, "number")
        self.assertEqual(fields["tags"].kind, "array")
        self.assertEqual(fields["tags"].array_len_min, 0)
        self.assertEqual(fields["tags"].array_len_max, 2)
        self.assertEqual(fields["ok"].kind, "boolean")

    def test_bad_non_object_and_empty_lines(self):
        path = self.write('{"a":1}\nnot json\n[1,2]\n\n{"a":2}\n')
        profile = profile_jsonl(str(path))

        self.assertEqual(profile.records, 2)
        self.assertEqual(profile.bad_lines, 1)
        self.assertEqual(profile.non_object_lines, 1)
        self.assertEqual(profile.empty_lines, 1)
        self.assertEqual(profile.errors[0][0], 2)
        self.assertEqual(self.fields(profile)["a"].present, 2)

    def test_max_depth(self):
        path = self.write('{"a":{"b":{"c":1}}}\n')
        shallow = profile_jsonl(str(path), max_depth=2)
        deep = profile_jsonl(str(path), max_depth=3)

        self.assertEqual([item.path for item in shallow.fields], ["a", "a.b"])
        self.assertEqual([item.path for item in deep.fields], ["a", "a.b", "a.b.c"])

    def test_max_records(self):
        path = self.write(
            '{"id":1}\n{"id":2}\n{"id":3}\n{"id":4}\n{"id":5}\n'
        )
        profile = profile_jsonl(str(path), max_records=2)

        self.assertEqual(profile.records, 2)
        self.assertTrue(profile.limited)
        self.assertEqual(self.fields(profile)["id"].present, 2)

    def test_mixed_types(self):
        path = self.write('{"v":1}\n{"v":2}\n{"v":"x"}\n{"v":null}\n')
        profile = profile_jsonl(str(path))
        value = self.fields(profile)["v"]

        self.assertEqual(value.kind, "integer")
        self.assertTrue(value.mixed)
        self.assertEqual(value.types["integer"], 2)
        self.assertEqual(value.types["string"], 1)
        self.assertEqual(value.nulls, 1)
        self.assertEqual(value.unique_count, 3)

    def test_string_and_array_stats(self):
        path = self.write(
            '{"name":"a","tags":[]}\n'
            '{"name":"abcd","tags":[1]}\n'
            '{"name":"xy","tags":[1,2,3]}\n'
        )
        profile = profile_jsonl(str(path))
        fields = self.fields(profile)

        self.assertEqual(fields["name"].kind, "string")
        self.assertEqual(fields["name"].length_min, 1)
        self.assertEqual(fields["name"].length_max, 4)
        self.assertEqual(fields["tags"].array_len_min, 0)
        self.assertEqual(fields["tags"].array_len_max, 3)
        self.assertEqual(fields["tags"].range_text(), "len 0..3")

    def test_numeric_and_boolean_stats(self):
        path = self.write(
            '{"score":1.5,"ok":true}\n'
            '{"score":3,"ok":false}\n'
            '{"score":2,"ok":true}\n'
        )
        profile = profile_jsonl(str(path))
        fields = self.fields(profile)

        self.assertEqual(fields["score"].min_num, 1.5)
        self.assertEqual(fields["score"].max_num, 3.0)
        self.assertAlmostEqual(fields["score"].sum_num / fields["score"].num_count, 2.1666666666666665)
        self.assertEqual(fields["ok"].kind, "boolean")
        self.assertEqual(fields["ok"].top[0], ("true", 2))

    def test_json_output(self):
        path = self.write('{"id":1,"meta":{"source":"web"}}\n')
        code, stdout, stderr = self.run_cli(str(path), "--json")

        self.assertEqual(code, 0, stderr)
        payload = json.loads(stdout)
        self.assertEqual(payload["records"], 1)
        self.assertEqual(payload["summary"]["fields"], 3)
        self.assertEqual(payload["fields"][0]["path"], "id")
        self.assertEqual(payload["fields"][0]["type"], "integer")

    def test_markdown_output(self):
        path = self.write('{"id":1,"meta":{"source":"web"}}\n')
        code, stdout, stderr = self.run_cli(str(path), "--markdown")

        self.assertEqual(code, 0, stderr)
        self.assertIn("| Path | Type | Present | Missing | Null | Unique |", stdout)
        self.assertIn("| id | integer |", stdout)

    def test_human_output(self):
        path = self.write('{"id":1,"meta":{"source":"web"}}\n')
        code, stdout, stderr = self.run_cli(str(path))

        self.assertEqual(code, 0, stderr)
        self.assertIn("Records: 1", stdout)
        self.assertIn("Bad lines: 0", stdout)
        self.assertIn("meta.source", stdout)

    def test_empty_file(self):
        path = self.write("")
        code, stdout, stderr = self.run_cli(str(path))

        self.assertEqual(code, 0, stderr)
        self.assertIn("Records: 0", stdout)
        self.assertIn("No object records or fields found.", stdout)

    def test_invalid_path(self):
        code, stdout, stderr = self.run_cli(str(self.base / "missing.jsonl"))

        self.assertEqual(code, 2)
        self.assertIn("jsonlbrief:", stderr)

    def test_bom(self):
        path = self.write('\ufeff{"id":1}\n', encoding="utf-8")
        profile = profile_jsonl(str(path))

        self.assertEqual(profile.records, 1)
        self.assertEqual(self.fields(profile)["id"].kind, "integer")

    def test_markdown_escapes_pipes(self):
        path = self.write('{"a|b":1}\n')
        code, stdout, stderr = self.run_cli(str(path), "--markdown")

        self.assertEqual(code, 0, stderr)
        self.assertIn("a\\|b", stdout)


if __name__ == "__main__":
    unittest.main()
