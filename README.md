# 每日 FDE 行业观察

每日跟踪 FDE（Forward Deployed Engineer，前线部署工程师）在中国的发展趋势与未来前景：招聘与薪资、企业动态、落地案例、技能要求、风险与质疑五类信号，附趋势判断、对实施从业者的启示和原始来源链接。

这是一个无构建依赖的静态站点 + Python 标准库脚本的项目，可以直接部署到 GitHub Pages，并用 GitHub Actions 每天自动采集更新。

## 功能

- 趋势判断（含上调/下调条件）、今日要点、五类信号卡片、对实施从业者的启示
- 按信号类别筛选、往期切换（上一期/下一期 + 日期下拉）
- 数据与页面分离：所有期数都在 `data/issues.json`，页面只负责渲染
- 手动发布脚本：校验一期 JSON 后按日期 upsert，同日期重发整期替换
- 自动采集脚本：多地区/多语言/多类型来源搜索，提示词要求反信息茧房、交叉核对、区分事实/宣称/观点，并与往期标题和链接去重
- GitHub Actions：每天北京时间 08:45 自动采集提交；push 到 `main` 后自动部署 GitHub Pages

## 项目结构

```
index.html                     静态页面
assets/style.css               样式
assets/app.js                  渲染逻辑（读 data/issues.json）
data/issues.json               全部期数数据（种子数据为真实已发布期数）
examples/issue.example.json    一期数据的示例格式
scripts/publish_issue.py       校验并按日期发布一期
scripts/collect_fde.py         自动采集一期（搜索 + LLM）
tests/                         单元测试（全部 mock，不调用外部 API）
.github/workflows/
  daily-collect.yml            每日采集（UTC 00:45 = 北京时间 08:45）
  pages.yml                    部署 GitHub Pages
```

## 本地预览

```bash
python3 -m http.server 8000
# 打开 http://localhost:8000
```

不要直接双击 `index.html`：浏览器会拦截页面读取本地 JSON，数据加载不出来。

## 手动发布一期

按 `examples/issue.example.json` 的格式写好一期 JSON，然后：

```bash
python3 scripts/publish_issue.py path/to/issue.json
# 或从 stdin 读入
cat issue.json | python3 scripts/publish_issue.py -
```

字段要求：

- `date`：`YYYY-MM-DD`，同日期再次发布会整期替换
- `trend` / `highlights` / `implication`：非空字符串
- `items`：非空数组，每条含 `category`（五类信号之一：招聘与薪资、企业动态、落地案例、技能要求、风险与质疑；历史别名「企业投入」会自动统一为「企业动态」）、`title`、`summary`、`signal`、`sourceName`、`sourceUrl`（http/https 链接）

## 自动采集

`scripts/collect_fde.py` 的流程：8 组多地区/多语言搜索（覆盖五类信号，并专门包含风险与质疑、独立验证角度）→ 交给 OpenAI 兼容的 LLM 交叉核对、筛选并生成一期 JSON → 校验 → 按日期 upsert。提示词明确要求：不把招聘标价写成实际薪酬、不把政策目标写成已实现结果、不把入选案例写成普遍 ROI，未验证的宣称标注「待验证」，来源链接只能来自搜索结果。

密钥只从环境变量读取，绝不写进代码或仓库：

| 环境变量 | 必填 | 说明 |
| --- | --- | --- |
| `SEARCH_API_KEY` | 是 | 搜索 API 密钥（默认 Tavily 风格接口） |
| `LLM_API_KEY` | 是 | LLM API 密钥（如 DeepSeek 的 API Key） |
| `SEARCH_API_URL` | 否 | 搜索 API 地址，默认 `https://api.tavily.com/search` |
| `LLM_BASE_URL` | 否 | OpenAI 兼容接口地址，默认 `https://api.deepseek.com` |
| `LLM_MODEL` | 否 | 模型名，默认 `deepseek-flash`，按你的服务商修改 |

本地试跑：

```bash
export SEARCH_API_KEY=你的搜索API密钥
export LLM_API_KEY=你的LLM密钥
python3 scripts/collect_fde.py --dry-run          # 只打印生成的一期，不写入
python3 scripts/collect_fde.py --date 2026-12-31  # 指定日期并写入
```

缺少必填环境变量时脚本会清晰报错并以退出码 2 结束，不会产生任何请求。

### 密钥获取与成本

- 搜索：可用 [Tavily](https://tavily.com) 的免费额度（注册后在控制台复制 API Key）。脚本每天跑 8 次搜索，每月约 240 次，一般在免费额度内；超出后按服务商定价计费。
- LLM：可用 [DeepSeek 开放平台](https://platform.deepseek.com/api_keys) 创建一个专用 Key。每天一次调用，输入是 8 组搜索结果，成本通常在几分钱人民币量级，具体以服务商账单为准。建议为这个项目单独建 Key，方便限额、查账和撤销。
- 换其他搜索/LLM 服务商时，搜索接口需兼容 Tavily 风格的请求/响应，或修改 `collect_fde.py` 里的 `search_web()` 一处；LLM 需提供 OpenAI 兼容的 `/chat/completions` 接口。

### 在 GitHub Actions 中启用

1. 仓库 **Settings → Secrets and variables → Actions**，添加仓库 Secrets：`SEARCH_API_KEY`、`LLM_API_KEY`（不要把密钥发到聊天或写进代码，直接粘贴到 GitHub 的 Secret 输入框）。
2. 如需改接口地址或模型，在同一页的 **Variables** 里添加 `SEARCH_API_URL`、`LLM_BASE_URL`、`LLM_MODEL`。
3. 先在 **Actions** 页手动运行一次「每日采集 FDE 行业观察」验证；之后每天北京时间 08:45 自动运行（GitHub 定时任务可能延迟几分钟）。
4. 未配置 Secrets 时，定时采集会失败并可能发失败通知邮件，但已部署的 Pages 页面不受影响，仍显示已有数据。

## 部署 GitHub Pages

1. 仓库 **Settings → Pages → Build and deployment → Source** 选择 **GitHub Actions**。
2. push 到 `main` 后，`.github/workflows/pages.yml` 会自动部署；也可以在 Actions 页手动触发。
3. 部署完成后访问 `https://<你的用户名>.github.io/<仓库名>/`。

Pages 只能托管静态文件，不能运行后端或保存密钥；采集在 Actions 里完成，结果以数据提交的形式更新页面。

## 与 Muse 内部版的区别

本项目是从 Muse 内部的「每日 FDE 行业观察」网页导出重建的独立版本，种子数据为内部版已发布的真实期数。区别：

- 内部版由 Muse 的定时任务在云端生成并推送聊天预览；本项目靠 GitHub Actions + 你自己的搜索/LLM API Key 采集，没有聊天推送。
- 内部版数据存在 Muse 内部存储；本项目数据是仓库里的 `data/issues.json`，公开可查、可版本管理。
- 两边数据不会自动同步：在 Muse 内部版新发布的期数不会自动出现在本仓库，反之亦然；需要同步时可用 `publish_issue.py` 手动导入。

## 测试

```bash
python3 -m unittest discover -s tests -v
```

测试全部使用 mock，不调用任何外部 API，也不产生费用。

## 许可证

本仓库未添加开源许可证，保留所有权利。公开可见不等于授予复制、修改或再分发许可；各期内容所引来源的版权归原作者所有。
