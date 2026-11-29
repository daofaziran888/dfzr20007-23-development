# 水域生态治理调度平台

环保专员、检测员和治理队长共同管理水体监测、排污溯源与生态修复，确保每一段水域从监测预警到治理验收全程闭环。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 水体登记 | `water_body` | 水域名录 | 水域名称、水域类型、所属流域 |
| 采样布点 | `sample_point` | 采样点位 | 点位坐标、采样深度、监测指标 |
| 水质检测 | `water_quality` | 检测记录 | 采样日期、pH值、溶解氧 |
| 预警规则 | `alert_rule` | 规则配置 | 指标名称、预警阈值、触发等级 |
| 预警事件 | `alert_event` | 预警通知 | 超标指标、实测数值、所属水域 |
| 排污溯源 | `pollution_src` | 污染源 | 污染源名称、排放口位置、主要污染物 |
| 排放记录 | `discharge_rec` | 排放档案 | 排放时段、排放总量、浓度均值 |
| 督办整改 | `rectify_order` | 督办单 | 污染问题、责任单位、整改期限 |
| 整改进展 | `rectify_prog` | 进展记录 | 对应督办、进展描述、附件材料 |
| 生态修复 | `eco_restore` | 修复项目 | 修复水域、修复方案、植被恢复 |
| 修复验收 | `restore_check` | 验收报告 | 验收日期、水质复测、植被覆盖率 |
| 巡河记录 | `river_patrol` | 巡河日志 | 巡河日期、巡查河段、发现问题 |
| 监测站点 | `monitor_stn` | 站点设备 | 站点名称、设备型号、安装日期 |
| 藻华防控 | `algae_ctrl` | 防控记录 | 爆发水域、藻类密度、打捞数量 |
| 底泥治理 | `sediment` | 清淤工程 | 清淤河段、淤泥厚度、清淤方量 |
| 湿地保护 | `wetland` | 湿地档案 | 湿地名称、湿地面积、保护等级 |
| 执法案件 | `justice_case` | 案件卷宗 | 案由描述、当事人、处罚依据 |
| 公众举报 | `public_report` | 举报记录 | 举报内容、举报人联系、受理日期 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，用于承载各模块的业务规则。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 排污溯源 → 督办关联申请

排污溯源新增「检索候选督办」入口：从污染源按**实际排口**与**发生时段**找
未关闭督办，并对确实覆盖线索的单提交督办关联申请。核心规则集中在
`backend/app/services/rectify_link.py`，接口在 `backend/app/routers/rectify_link.py`。

- **候选条件**：仅「本排口（排口编号优先，退化到排放口位置）+ 督办时段完整覆盖线索
  发生时段 + 已生效未关闭未合并」的督办能成为候选。同排口但时段不覆盖、非本排口、
  已关闭/已合并的督办只进入 `history`（只读追溯）或 `excluded`（附排除原因）。
- **看清承接事实**：每张候选返回 `调查环节`、覆盖时段、`可承接事实` 和 `承接说明`，
  让专员在两单同时覆盖时区分谁负责查来源、谁负责补证据。
- **单条有效关联**：同一污染线索至多一条有效（待受理/已受理）关联。重复提交同一督办
  返回旧记录（`duplicated`），另一张督办会被 `clue_locked` 拒绝；旧列表再次提交也不会
  并出第二条。
- **快照追溯**：受理时固化督办号、排口、时段、经办等快照；督办后续合并只追加
  `督办合并至`，不覆盖快照，因此旧关联仍按当时督办号与排口可追溯。
- **督办侧受理/转派**：`/api/biz/rectify-order/{id}/context` 提供按关联申请受理线索、
  转派与下一位处理人；转派中的督办仍通过关联快照回答「原污染口由谁继续」。
- **下一位处理人**：`/api/biz/rectify-order/{id}/next-handler` 与
  `/api/biz/pollution-source/{id}/next-handler` 分别沿单张督办和原污染源追踪真正的
  接手人（转派跟随转入人，合并跟随合并后督办）。

示例：污染源 `4`（华桥上游排口，HQ-01）在 `2026-11-28 10:10` 的巡河线索，候选为
`RECT-2026-HQ01`（9:30–10:30 查来源）与 `RECT-2026-HQ02`（10:00–11:00 补历史证据）；
同口的 `RECT-2026-HQ03`（11:30–12:30）和邻口 `RECT-2026-NB01` 均不入候选。
