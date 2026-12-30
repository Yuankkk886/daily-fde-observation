import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from publish_issue import IssueError, load_store, publish, validate_issue  # noqa: E402


def sample_issue(day="2026-12-31", title="示例信号"):
    return {
        "date": day,
        "trend": "趋势判断，含上调/下调条件。",
        "highlights": "今日要点。",
        "implication": "对实施从业者的启示。",
        "items": [
            {
                "category": "招聘与薪资",
                "title": title,
                "summary": "摘要。",
                "signal": "信号解读。",
                "sourceName": "example.com",
                "sourceUrl": "https://example.com/a",
            }
        ],
    }


class ValidateIssueTest(unittest.TestCase):
    def test_valid_issue_strips_unknown_fields(self):
        raw = sample_issue()
        raw["id"] = 99
        raw["updatedAt"] = "2026-12-31T00:00:00Z"
        raw["items"][0]["id"] = 1
        issue = validate_issue(raw)
        self.assertNotIn("id", issue)
        self.assertNotIn("updatedAt", issue)
        self.assertNotIn("id", issue["items"][0])
        self.assertEqual(issue["date"], "2026-12-31")

    def test_category_alias_normalized(self):
        raw = sample_issue()
        raw["items"][0]["category"] = "企业投入"
        self.assertEqual(validate_issue(raw)["items"][0]["category"], "企业动态")

    def test_rejects_bad_date(self):
        with self.assertRaises(IssueError):
            validate_issue(sample_issue(day="2026-13-01"))

    def test_rejects_unknown_category(self):
        raw = sample_issue()
        raw["items"][0]["category"] = "八卦"
        with self.assertRaises(IssueError):
            validate_issue(raw)

    def test_rejects_bad_source_url(self):
        raw = sample_issue()
        raw["items"][0]["sourceUrl"] = "ftp://example.com/a"
        with self.assertRaises(IssueError):
            validate_issue(raw)

    def test_rejects_missing_trend_and_empty_items(self):
        raw = sample_issue()
        raw["trend"] = "  "
        with self.assertRaises(IssueError):
            validate_issue(raw)
        raw = sample_issue()
        raw["items"] = []
        with self.assertRaises(IssueError):
            validate_issue(raw)

    def test_rejects_duplicate_titles(self):
        raw = sample_issue()
        raw["items"].append(dict(raw["items"][0], sourceUrl="https://example.com/b"))
        with self.assertRaises(IssueError):
            validate_issue(raw)


class PublishTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "issues.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_publish_new_then_replace_same_date(self):
        _, replaced = publish(sample_issue(), self.data)
        self.assertFalse(replaced)
        _, replaced = publish(sample_issue(title="修订后标题"), self.data)
        self.assertTrue(replaced)
        store = load_store(self.data)
        self.assertEqual(len(store["issues"]), 1)
        self.assertEqual(store["issues"][0]["items"][0]["title"], "修订后标题")

    def test_issues_sorted_newest_first(self):
        publish(sample_issue(day="2026-12-29"), self.data)
        publish(sample_issue(day="2026-12-31"), self.data)
        publish(sample_issue(day="2026-12-30"), self.data)
        dates = [i["date"] for i in load_store(self.data)["issues"]]
        self.assertEqual(dates, ["2026-12-31", "2026-12-30", "2026-12-29"])

    def test_load_store_missing_file_and_bad_json(self):
        self.assertEqual(load_store(self.data), {"issues": []})
        self.data.write_text("{not json", encoding="utf-8")
        with self.assertRaises(IssueError):
            load_store(self.data)

    def test_written_file_is_valid_json(self):
        publish(sample_issue(), self.data)
        parsed = json.loads(self.data.read_text(encoding="utf-8"))
        self.assertEqual(parsed["issues"][0]["items"][0]["category"], "招聘与薪资")


if __name__ == "__main__":
    unittest.main()
