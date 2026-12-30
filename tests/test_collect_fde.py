import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import collect_fde  # noqa: E402
from publish_issue import publish  # noqa: E402


def llm_issue(day="2026-12-31", title="新信号", url="https://example.com/new"):
    return {
        "date": day,
        "trend": "判断不变；出现同口径岗位扩散证据时上调。",
        "highlights": "今日要点。",
        "implication": "启示。",
        "items": [
            {
                "category": "风险与质疑",
                "title": title,
                "summary": "摘要。",
                "signal": "解读。",
                "sourceName": "example.com",
                "sourceUrl": url,
            }
        ],
    }


class MissingEnvTest(unittest.TestCase):
    def test_reports_both_missing(self):
        self.assertEqual(collect_fde.missing_env({}), ["SEARCH_API_KEY", "LLM_API_KEY"])

    def test_blank_counts_as_missing(self):
        env = {"SEARCH_API_KEY": "  ", "LLM_API_KEY": "x"}
        self.assertEqual(collect_fde.missing_env(env), ["SEARCH_API_KEY"])

    def test_main_returns_2_without_env(self):
        import os
        from unittest import mock

        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(collect_fde.main(["--dry-run"]), 2)


class QueriesAndPromptTest(unittest.TestCase):
    def test_queries_cover_five_categories_and_skepticism(self):
        queries = collect_fde.build_queries("2026-12-31")
        self.assertGreaterEqual(len(queries), 8)
        regions = " ".join(q["region"] for q in queries)
        for keyword in ("招聘", "企业", "案例", "技能", "质疑"):
            self.assertIn(keyword, regions)
        self.assertTrue(all("2026-12-31" in q["query"] for q in queries))

    def test_prompt_has_anti_bubble_and_schema_rules(self):
        prompt = collect_fde.build_prompt(
            "2026-12-31",
            [{"title": "t", "url": "https://example.com", "content": "c", "region": "中国"}],
            ["旧标题"],
            "上一期判断",
        )
        for keyword in ("信息茧房", "反方", "待验证", "旧标题", "上一期判断",
                        "招聘与薪资", "风险与质疑", "不要编造"):
            self.assertIn(keyword, prompt)


class ParseLlmJsonTest(unittest.TestCase):
    def test_plain_and_fenced(self):
        payload = json.dumps(llm_issue(), ensure_ascii=False)
        self.assertEqual(collect_fde.parse_llm_json(payload)["date"], "2026-12-31")
        self.assertEqual(
            collect_fde.parse_llm_json(f"```json\n{payload}\n```")["date"], "2026-12-31"
        )

    def test_rejects_garbage(self):
        for bad in ("", "没有 JSON", "[1,2]"):
            with self.assertRaises(collect_fde.CollectError):
                collect_fde.parse_llm_json(bad)


class CollectTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "issues.json"

    def tearDown(self):
        self.tmp.cleanup()

    def fake_search(self, query):
        return [{"title": "来源", "url": "https://example.com/new", "content": "内容"}]

    def test_collect_with_mocks(self):
        issue = collect_fde.collect(
            "2026-12-31",
            search_fn=self.fake_search,
            llm_fn=lambda prompt: json.dumps(llm_issue(), ensure_ascii=False),
            data_path=self.data,
        )
        self.assertEqual(issue["date"], "2026-12-31")
        self.assertEqual(len(issue["items"]), 1)

    def test_collect_dedupes_against_past_issues(self):
        publish(llm_issue(day="2026-12-30"), self.data)  # 往期已有同标题/同链接
        with self.assertRaises(Exception):  # 去重后无条目，校验应失败而不是发布空期
            collect_fde.collect(
                "2026-12-31",
                search_fn=self.fake_search,
                llm_fn=lambda prompt: json.dumps(llm_issue(), ensure_ascii=False),
                data_path=self.data,
            )

    def test_collect_raises_when_search_empty(self):
        with self.assertRaises(collect_fde.CollectError):
            collect_fde.collect(
                "2026-12-31",
                search_fn=lambda query: [],
                llm_fn=lambda prompt: "{}",
                data_path=self.data,
            )

    def test_filter_seen_by_title_and_url(self):
        issue = llm_issue()
        filtered = collect_fde.filter_seen(issue, ["新信号"], [])
        self.assertEqual(filtered["items"], [])
        filtered = collect_fde.filter_seen(issue, [], ["https://example.com/new"])
        self.assertEqual(filtered["items"], [])


if __name__ == "__main__":
    unittest.main()
