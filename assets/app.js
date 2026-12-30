"use strict";

// 读取 data/issues.json，按日期展示 FDE 行业观察，支持五类信号筛选与往期切换。
// 无构建依赖；本地用 python3 -m http.server 预览，GitHub Pages 可直接部署。

const CATEGORIES = ["招聘与薪资", "企业动态", "落地案例", "技能要求", "风险与质疑"];

const els = {
  status: document.getElementById("status"),
  issue: document.getElementById("issue"),
  date: document.getElementById("issue-date"),
  trend: document.getElementById("trend"),
  highlights: document.getElementById("highlights"),
  implication: document.getElementById("implication"),
  filters: document.getElementById("filters"),
  cards: document.getElementById("cards"),
  empty: document.getElementById("empty"),
  select: document.getElementById("date-select"),
  prev: document.getElementById("prev-btn"),
  next: document.getElementById("next-btn"),
};

let issues = []; // 按日期从新到旧
let currentIndex = 0;
let currentCategory = "全部";

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function renderFilters(items) {
  const present = new Set(items.map((item) => item.category));
  const categories = ["全部", ...CATEGORIES.filter((c) => present.has(c))];
  if (!categories.includes(currentCategory)) currentCategory = "全部";
  els.filters.replaceChildren(
    ...categories.map((category) => {
      const button = el("button", "", category);
      button.type = "button";
      button.setAttribute("aria-pressed", String(category === currentCategory));
      button.addEventListener("click", () => {
        currentCategory = category;
        render();
      });
      return button;
    })
  );
}

function renderCards(items) {
  const visible =
    currentCategory === "全部"
      ? items
      : items.filter((item) => item.category === currentCategory);
  els.empty.hidden = visible.length > 0;
  els.cards.replaceChildren(
    ...visible.map((item) => {
      const card = el("article", "card");
      card.append(el("span", "category", item.category));
      card.append(el("h4", "", item.title));
      card.append(el("p", "", item.summary));
      const signal = el("p", "why");
      signal.append(el("strong", "", "信号解读："), document.createTextNode(item.signal));
      card.append(signal);
      const link = el("a", "", `查看来源（${item.sourceName}）→`);
      link.href = item.sourceUrl;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      card.append(link);
      return card;
    })
  );
}

function render() {
  const issue = issues[currentIndex];
  if (!issue) return;
  els.status.hidden = true;
  els.issue.hidden = false;
  els.date.textContent = `${issue.date} · 共 ${issue.items.length} 条信号`;
  els.trend.textContent = issue.trend;
  els.highlights.textContent = issue.highlights;
  els.implication.textContent = issue.implication;
  els.select.value = issue.date;
  els.prev.disabled = currentIndex >= issues.length - 1;
  els.next.disabled = currentIndex <= 0;
  renderFilters(issue.items);
  renderCards(issue.items);
}

async function init() {
  try {
    const response = await fetch("data/issues.json");
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const store = await response.json();
    issues = (store.issues || [])
      .filter((i) => i && i.date && Array.isArray(i.items))
      .sort((a, b) => b.date.localeCompare(a.date));
    if (!issues.length) {
      els.status.textContent = "暂无观察数据。";
      return;
    }
    els.select.replaceChildren(
      ...issues.map((i) => {
        const option = el("option", "", `${i.date}（${i.items.length} 条）`);
        option.value = i.date;
        return option;
      })
    );
    els.select.addEventListener("change", () => {
      currentIndex = issues.findIndex((i) => i.date === els.select.value);
      currentCategory = "全部";
      render();
    });
    els.prev.addEventListener("click", () => {
      if (currentIndex < issues.length - 1) currentIndex += 1;
      currentCategory = "全部";
      render();
    });
    els.next.addEventListener("click", () => {
      if (currentIndex > 0) currentIndex -= 1;
      currentCategory = "全部";
      render();
    });
    render();
  } catch (error) {
    els.status.textContent =
      "加载数据失败。请通过本地服务器或 GitHub Pages 打开本页（直接双击 index.html 时浏览器会拦截读取 JSON）。";
    console.error(error);
  }
}

init();
