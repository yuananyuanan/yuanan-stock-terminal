# 隔夜持股 · 开发计划（自主推进用）

> 目标：日进斗金。通过「资讯题材星链 + 隔夜持股选股」工具链支撑实盘决策。
> 本文件供**自动化代理**读取并自主推进；也供人工接手时快速对齐。
> 自动化只负责**工程推进**（写代码/修 bug/审查/测试）；收益靠人在工具支撑下执行策略。

## 技术栈与关键路径
- 前端：React18 + Vite + TS + Tailwind；`frontend/src/components/NewsFlowPanel.tsx`（星链主组件）、`frontend/src/index.css`（样式）、`frontend/src/services/api.ts`（接口）。
- 后端：FastAPI `:8800`；`backend/main.py`（路由）、`backend/services/news_pipeline.py`（读缓存→构图）、`backend/scripts/sync_news.py`（拉新浪滚动新闻→聚类落盘）、`backend/scripts/topic_stocks.py`（题材→A股）。
- 数据：`backend/data/news_cache/YYYY-MM-DD.json`；状态 `backend/data/news_cache/_last_sync_status.json`。
- 自动化启动器：`start_v2_detached.py`（写 `/tmp/overnight_v2.pid`、日志 `/tmp/overnight_v2.log`）。

## 命令（必须用托管运行时）
- 前端构建：`cd /Users/jianggangqiang/WorkBuddy/隔夜持股/frontend && /Users/jianggangqiang/.workbuddy/binaries/node/versions/22.22.2/bin/npm run build`（要求 `tsc -b` 0 错误）。
- 后端重启：`kill $(cat /tmp/overnight_v2.pid) 2>/dev/null; sleep 1; /Users/jianggangqiang/.workbuddy/binaries/python/versions/3.13.12/bin/python3 /Users/jianggangqiang/WorkBuddy/隔夜持股/start_v2_detached.py`；等 3s。
- 接口自测：`curl -s -m 10 http://localhost:8800/api/news/topics` / `/api/news/sync?num=100`（expect 200，JSON 含 `dates`/`topics`/`edges` 或 `ok`）。

## 领域约定（改动前必读）
- 题材 id：`tMMDD_<slug>`，`slug` 用**确定性哈希**（重跑 id 稳定，勿改随机盐）。
- 跨日连线：`sync_news.prev_id_for` 向后回溯最多 7 天、在存在的前序日期按题材名匹配（`_title_key` 取斜杠前主干）。新增题材名要保持与历史可对齐。
- 补全数据：文件 `source` 含「补全/complement/manual」的日期为人工补全；`news_pipeline` 产出 `dateMeta.complemented`，前端日期标签显示灰色虚线「补全」徽标。**真实数据不要标补全**。
- `news_pipeline._load_all` 只扫描 `YYYY-MM-DD.json`，**勿把 `_last_sync_status.json` 当数据读**（其 `topics` 是 int，会崩）。

## 当前状态（已完成）
- #73 逐条浏览 ↔ 时间轴联动
- #74 资讯题材 → 关联 A 股个股（弹窗「相关个股」卡）
- #75 聚类提质（单归属/专名强信号/聚合摘要/去重）
- #76 同步加固（落盘校验+异常告警状态文件 / 自动化 16:05 硬化 / UI 区分补全数据）
- #77 跨日星链连通（`prev_id_for` 回溯修复，8/11↔8/13 已连线）
- #78 跨日题材别名映射（新建 `backend/services/topic_alias.py` 归一表 + `news_pipeline._build_edges` 兜底）：8/1–8/11 短名与 8/13 kw 哈希两套命名体系经「题材名+板块」归一后跨日接通；8/13 现 5 题材、8/14 现 9 题材 `prev_topic_id` 非空；全量跨日连线 53→80。
- #79 补全日期视觉弱化：`NewsFlowPanel` 把 `dateMeta.complemented` 透传到 Node，补全日期的泡泡 `dim` 再降一档 + 加 `comp` 类（去饱和+压暗，呈「历史弱脉络」观感），日期标签整列 `opacity:.62`；真实日期保持满亮。纯前端改动，无后端依赖。

## Backlog（按优先级，自动化取下一个未完成项）
1. ~~**跨日题材别名映射**~~ ✅ 已完成（见 #78）：8/1–8/11 短名与 8/13 kw 哈希 id 不同导致大面积断链；已建 `topic_alias.canonical_concept` 归一表（题材名+板块双维度），`prev_id_for` 与 `news_pipeline._build_edges` 双路接通。验收达标：跨日连线 53→80（>54），8/13 五题材、8/14 九题材 `prev_topic_id` 非空，港股/中概/消费无历史匹配故留空（无错连）。
2. ~~**补全日期视觉弱化**~~ ✅ 已完成（见 #79）：把 `dateMeta.complemented` 透传到 Node，补全泡泡 `dim` 再降 + `comp` 类（去饱和/压暗）+ 日期标签整列 `opacity:.62`；真实日期满亮。验收：构建通过、`dist` 含 `.nf-bubble.comp`/`.nf-date-label.complemented` 新类、API 确认 8/1–8/9 `complemented=true`。
3. **题材→个股 联动隔夜候选**：弹窗「相关个股」若出现在隔夜候选池（`state.candidates`）则高亮/标注「已入选」，打通星链与选股。
   - 验收：点击含候选的题材出现高亮标记；需确认候选池接口可用。
4. **历史按日回填评估**：评估 westock `data_hot` / 东财接口能否按日期取数回填 8/1–8/9；可行则回填并去掉「补全」标记。
   - 验收：8/1–8/9 `source` 变为真实拉取；否则在已知问题记录「不可行 + 原因」。
5. **错误边界与可观测**：前端全局错误提示；后端 `/api/health` + 同步失败告警（写状态文件已实现，补展示）。
   - 验收：构造故障能看到明确错误而非白屏/500 裸奔。

## 自动化安全约束（必须遵守）
- 绝不删除用户文件；不改动 `.workbuddy` 配置以外的系统文件。
- 构建连续 2 次失败即停止并报告，不无限重试。
- 遇到需产品决策的分叉（交互方案二选一）记录到 Backlog 交回用户，不在自动化里擅自定夺。
- 取数失败（`_last_sync_status.json` 的 `ok=false`）**不要伪造数据**，如实记录。

## 已知限制（自动化要诚实面对）
- 对新浪接口的连通性依赖运行环境网络；连通不稳时同步会失败，属正常降级。
- 无头环境下**无法做像素级视觉目检**；自动化以「构建通过 + API 契约 + 构建产物 grep 预期类名/文案」替代，视觉最终靠用户目检（或显式调用浏览器自动化工具时再截图）。
- 题材聚类为启发式，偶有误分类属已知，不要求 100% 准确。
