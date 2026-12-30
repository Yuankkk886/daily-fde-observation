#!/usr/bin/env python3
"""校验一期 FDE 行业观察并按日期 upsert 到 data/issues.json。

用法：
    python3 scripts/publish_issue.py examples/issue.example.json
    cat issue.json | python3 scripts/publish_issue.py -
    python3 scripts/publish_issue.py issue.json --data data/issues.json

同日期再次发布会整期替换。只使用标准库。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA = ROOT / "data" / "issues.json"

CATEGORIES = ("招聘与薪资", "企业动态", "落地案例", "技能要求", "风险与质疑")
# 历史数据里「企业投入」与「企业动态」指同一类，发布时统一为「企业动态」。
CATEGORY_ALIASES = {"企业投入": "企业动态"}


class IssueError(RuntimeError):
    pass


def _require_text(obj: dict, field: str, where: str) -> str:
    value = obj.get(field)
    if not isinstance(value, str) or not value.strip():
        raise IssueError(f"{where} 缺少非空字符串字段：{field}")
    return value.strip()


def validate_issue(raw: object) -> dict:
    """校验并规范化一期数据，返回只含公开字段的新 dict。"""
    if not isinstance(raw, dict):
        raise IssueError("一期数据必须是 JSON 对象")
    day = _require_text(raw, "date", "issue")
    try:
        date.fromisoformat(day)
    except ValueError as exc:
        raise IssueError(f"date 不是有效的 YYYY-MM-DD：{day}") from exc

    issue = {
        "date": day,
        "trend": _require_text(raw, "trend", "issue"),
        "highlights": _require_text(raw, "highlights", "issue"),
        "implication": _require_text(raw, "implication", "issue"),
        "items": [],
    }

    items = raw.get("items")
    if not isinstance(items, list) or not items:
        raise IssueError("items 必须是非空数组")
    if len(items) > 20:
        raise IssueError("items 条数过多（上限 20）")

    seen_titles: set[str] = set()
    for index, item in enumerate(items):
        where = f"items[{index}]"
        if not isinstance(item, dict):
            raise IssueError(f"{where} 必须是对象")
        category = _require_text(item, "category", where)
        category = CATEGORY_ALIASES.get(category, category)
        if category not in CATEGORIES:
            raise IssueError(
                f"{where} category 不在五类信号内：{category}（应为 {'/'.join(CATEGORIES)}）"
            )
        title = _require_text(item, "title", where)
        if title.lower() in seen_titles:
            raise IssueError(f"{where} 标题与本期其他条目重复：{title}")
        seen_titles.add(title.lower())
        source_url = _require_text(item, "sourceUrl", where)
        parsed = urlparse(source_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise IssueError(f"{where} sourceUrl 不是有效的 http(s) 链接：{source_url}")
        issue["items"].append(
            {
                "category": category,
                "title": title,
                "summary": _require_text(item, "summary", where),
                "signal": _require_text(item, "signal", where),
                "sourceName": _require_text(item, "sourceName", where),
                "sourceUrl": source_url,
            }
        )
    return issue


def load_store(data_path: Path = DEFAULT_DATA) -> dict:
    if not data_path.exists():
        return {"issues": []}
    try:
        store = json.loads(data_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise IssueError(f"数据文件不是有效 JSON：{data_path}（{exc}）") from exc
    if not isinstance(store, dict) or not isinstance(store.get("issues"), list):
        raise IssueError(f"数据文件结构应为 {{\"issues\": [...]}}：{data_path}")
    return store


def publish(raw: object, data_path: Path = DEFAULT_DATA) -> tuple[dict, bool]:
    """校验并 upsert 一期，返回 (issue, 是否替换了同日期旧期)。原子写入。"""
    issue = validate_issue(raw)
    store = load_store(data_path)
    issues = [i for i in store["issues"] if isinstance(i, dict) and i.get("date") != issue["date"]]
    replaced = len(issues) != len(store["issues"])
    issues.append(issue)
    issues.sort(key=lambda i: i["date"], reverse=True)

    data_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(data_path.parent), suffix=".json.tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"issues": issues}, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp_name, data_path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return issue, replaced


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="发布一期 FDE 行业观察到 data/issues.json")
    parser.add_argument("source", help="一期 JSON 文件路径，或 - 表示从 stdin 读取")
    parser.add_argument("--data", default=str(DEFAULT_DATA), help="目标 issues.json 路径")
    args = parser.parse_args(argv)

    try:
        text = sys.stdin.read() if args.source == "-" else Path(args.source).read_text(encoding="utf-8")
        raw = json.loads(text)
        issue, replaced = publish(raw, Path(args.data))
    except (OSError, json.JSONDecodeError, IssueError) as exc:
        print(f"发布失败：{exc}", file=sys.stderr)
        return 1

    action = "替换" if replaced else "新增"
    print(f"已{action} {issue['date']} 期，共 {len(issue['items'])} 条信号 -> {args.data}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
