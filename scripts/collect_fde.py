#!/usr/bin/env python3
"""自动采集一期 FDE 行业观察并发布到 data/issues.json。

流程：多地区/多语言/多类型来源搜索 -> 交给 OpenAI 兼容的 LLM 交叉核对、
按五类信号筛选并生成符合 schema 的一期 JSON -> 校验 -> 按日期 upsert。

密钥只从环境变量读取，绝不硬编码：
    SEARCH_API_KEY   搜索 API 密钥（必填）
    SEARCH_API_URL   搜索 API 地址（可选，默认 Tavily 风格接口）
    LLM_API_KEY      LLM API 密钥（必填，如 DeepSeek 的 API Key）
    LLM_BASE_URL     OpenAI 兼容接口地址（可选，默认 https://api.deepseek.com）
    LLM_MODEL        模型名（可选，默认 deepseek-flash，按你的服务商修改）

搜索接口约定（Tavily 风格）：POST {"query": ..., "max_results": n}，
请求头 Authorization: Bearer <SEARCH_API_KEY>，
响应含 results 数组，每项至少有 title / url / content（或 snippet）。
换用其他搜索服务时，改 search_web() 一处即可。

用法：
    export SEARCH_API_KEY=... LLM_API_KEY=...
    python3 scripts/collect_fde.py --dry-run   # 只打印生成的一期，不写入
    python3 scripts/collect_fde.py --date 2026-12-31

只使用标准库。真实运行会产生搜索与 LLM 的 API 费用，见 README。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from publish_issue import (  # noqa: E402
    CATEGORIES,
    DEFAULT_DATA,
    IssueError,
    load_store,
    publish,
    validate_issue,
)

DEFAULT_SEARCH_API_URL = "https://api.tavily.com/search"
DEFAULT_LLM_BASE_URL = "https://api.deepseek.com"
DEFAULT_LLM_MODEL = "deepseek-flash"

REQUIRED_ENV = ("SEARCH_API_KEY", "LLM_API_KEY")


class CollectError(RuntimeError):
    pass


def missing_env(env: dict | None = None) -> list[str]:
    env = os.environ if env is None else env
    return [name for name in REQUIRED_ENV if not env.get(name, "").strip()]


def build_queries(day: str) -> list[dict]:
    """多地区、多语言、多类型来源的搜索词，覆盖五类信号并主动跳出信息茧房。"""
    return [
        {"region": "中国/招聘与薪资", "query": f"FDE 前线部署工程师 招聘 薪资 {day}"},
        {"region": "中国/企业动态与政策", "query": f"前线部署工程师 FDE 企业 政策 成熟度 {day}"},
        {"region": "中国/落地案例", "query": f"FDE 落地案例 AI 智能体 企业 流程 {day}"},
        {"region": "中国/技能要求", "query": f"Forward Deployed Engineer 技能要求 评测 部署 {day}"},
        {"region": "北美/官方与媒体", "query": f"forward deployed engineer hiring OpenAI Anthropic Palantir {day}"},
        {"region": "欧洲/学术与媒体", "query": f"forward deployed engineer enterprise AI Europe {day}"},
        {"region": "韩国/日本产业", "query": f"포워드 디플로이드 엔지니어 OR フォワードデプロイドエンジニア {day}"},
        {"region": "风险与质疑/独立验证", "query": f"FDE washing forward deployed engineer criticism ROI skepticism {day}"},
    ]


def build_prompt(day: str, results: list[dict], seen_titles: list[str], prev_trend: str = "") -> str:
    seen = "\n".join(f"- {t}" for t in seen_titles) or "（无）"
    sources = json.dumps(results, ensure_ascii=False, indent=2)
    categories = "、".join(CATEGORIES)
    return f"""你是中国 FDE（Forward Deployed Engineer，前线部署工程师）行业观察编辑。日期：{day}。
下面是多地区、多语言、多类型来源的搜索结果。上一期趋势判断：{prev_trend or "（无）"}

要求：
1. 按五类信号筛选真正重要的 5-8 条：{categories}。没有新信号的类别可以缺席，不要凑数；
   如果当天没有足够重要的新信号，就如实说明并只选值得看的。
2. 跳出信息茧房：不要只依赖单一地区、语言、雇主或立场；对重要或有争议的宣称
   （尤其薪资、岗位量、ROI、案例效果），查找可信的反方、质疑或独立验证并交叉核对。
   区分事实、宣称与观点，标注样本口径和证据强弱；未验证的宣称明确写“待验证”，
   不要把招聘标价写成实际薪酬，不要把政策目标写成已实现结果，不要把入选案例写成普遍 ROI。
3. trend 必须给出明确判断，并写清什么证据出现时上调或下调判断；与上一期相比没有
   足以改变方向的新信号时，如实说明，不要为了显得有新意而改口。
4. implication 面向实施/交付从业者，给可核查的行动和岗位识别方法，不做转岗或薪资承诺。
5. 与往期标题重复的不要再选。往期标题：
{seen}
6. 语气中肯、就事论事，不夸张、不捧场。用中文写作。
7. 每条必须给出真实来源 sourceName 与 sourceUrl，只能用搜索结果里出现过的 URL，不要编造。

只输出一个 JSON 对象，不要输出其他文字，结构如下：
{{"date": "{day}", "trend": "趋势判断，含上调/下调条件", "highlights": "今日要点，一段话",
 "implication": "对实施从业者的启示",
 "items": [{{"category": "五类信号之一", "title": "标题", "summary": "摘要，含口径与证据边界",
             "signal": "这条信号说明什么、对趋势意味着什么",
             "sourceName": "来源名", "sourceUrl": "https://..."}}]}}

搜索结果：
{sources}
"""


def parse_llm_json(text: str) -> dict:
    """解析 LLM 输出的 JSON，容忍 ```json 代码围栏和前后杂字。"""
    if not isinstance(text, str) or not text.strip():
        raise CollectError("LLM 返回为空")
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
        cleaned = cleaned.strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        raise CollectError("LLM 输出中找不到 JSON 对象")
    try:
        parsed = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise CollectError(f"LLM 输出不是有效 JSON：{exc}") from exc
    if not isinstance(parsed, dict):
        raise CollectError("LLM 输出的 JSON 不是对象")
    return parsed


def filter_seen(issue: dict, seen_titles: list[str], seen_urls: list[str]) -> dict:
    """去掉与往期标题/链接重复的条目（同日期重跑时由 upsert 整期替换）。"""
    titles = {t.strip().lower() for t in seen_titles}
    urls = {u.strip() for u in seen_urls}
    issue = dict(issue)
    issue["items"] = [
        item
        for item in issue.get("items", [])
        if item.get("title", "").strip().lower() not in titles
        and item.get("sourceUrl", "").strip() not in urls
    ]
    return issue


def _post_json(url: str, payload: dict, api_key: str, timeout: int = 60) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise CollectError(f"请求 {url} 失败：HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise CollectError(f"请求 {url} 失败：{exc}") from exc


def search_web(query: str, env: dict | None = None) -> list[dict]:
    env = os.environ if env is None else env
    url = env.get("SEARCH_API_URL") or DEFAULT_SEARCH_API_URL
    data = _post_json(url, {"query": query, "max_results": 5}, env["SEARCH_API_KEY"])
    results = []
    for item in data.get("results", []):
        if isinstance(item, dict) and item.get("url"):
            results.append(
                {
                    "title": item.get("title", ""),
                    "url": item["url"],
                    "content": item.get("content") or item.get("snippet") or "",
                }
            )
    return results


def call_llm(prompt: str, env: dict | None = None) -> str:
    env = os.environ if env is None else env
    base = (env.get("LLM_BASE_URL") or DEFAULT_LLM_BASE_URL).rstrip("/")
    data = _post_json(
        f"{base}/chat/completions",
        {
            "model": env.get("LLM_MODEL") or DEFAULT_LLM_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.2,
        },
        env["LLM_API_KEY"],
        timeout=180,
    )
    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise CollectError("LLM 响应结构不符合 OpenAI 兼容格式") from exc


def collect(day: str, search_fn=search_web, llm_fn=call_llm, data_path: Path = DEFAULT_DATA) -> dict:
    """采集并返回校验通过的一期（不写入）。search_fn/llm_fn 可注入以便测试。"""
    store = load_store(data_path)
    past = [i for i in store["issues"] if i.get("date") != day]
    seen_titles = [it["title"] for i in past for it in i.get("items", [])]
    seen_urls = [it["sourceUrl"] for i in past for it in i.get("items", [])]
    prev_trend = past[0].get("trend", "") if past else ""

    results: list[dict] = []
    seen_result_urls: set[str] = set()
    for entry in build_queries(day):
        for result in search_fn(entry["query"]):
            if result["url"] not in seen_result_urls:
                seen_result_urls.add(result["url"])
                results.append({**result, "region": entry["region"]})
    if not results:
        raise CollectError("搜索没有返回任何结果，未生成本期")

    raw = parse_llm_json(llm_fn(build_prompt(day, results, seen_titles, prev_trend)))
    raw["date"] = day
    return validate_issue(filter_seen(raw, seen_titles, seen_urls))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="自动采集并发布一期 FDE 行业观察")
    parser.add_argument("--date", help="本期日期 YYYY-MM-DD，默认 Asia/Shanghai 今天")
    parser.add_argument("--dry-run", action="store_true", help="只打印生成的一期，不写入数据文件")
    parser.add_argument("--data", default=str(DEFAULT_DATA), help="目标 issues.json 路径")
    args = parser.parse_args(argv)

    missing = missing_env()
    if missing:
        print(
            "缺少环境变量：" + "、".join(missing) + "。\n"
            "本地运行前先设置，例如：\n"
            "  export SEARCH_API_KEY=你的搜索API密钥\n"
            "  export LLM_API_KEY=你的LLM密钥\n"
            "在 GitHub Actions 中请把它们配置为仓库 Secrets（见 README）。",
            file=sys.stderr,
        )
        return 2

    day = args.date or datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
    try:
        date.fromisoformat(day)
        issue = collect(day, data_path=Path(args.data))
        if args.dry_run:
            print(json.dumps(issue, ensure_ascii=False, indent=2))
            return 0
        _, replaced = publish(issue, Path(args.data))
    except (CollectError, IssueError, ValueError) as exc:
        print(f"采集失败：{exc}", file=sys.stderr)
        return 1

    action = "替换" if replaced else "新增"
    print(f"已{action} {issue['date']} 期，共 {len(issue['items'])} 条信号")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
