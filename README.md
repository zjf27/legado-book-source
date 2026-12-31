# Legado 书源编写技能（legado-book-source）

面向 [Legado（阅读）](https://github.com/LegadoTeam/legado) 书源从零编写到交付的技能包：判据、语法、配方、流程与工具脚本一整套。
判定基准是 **HapeLee/legado-with-MD3**，同时要求写出的源在官方 **LegadoTeam/legado** 等分支可跑。
实机锚点：MD3 **3.26.34**（versionCode 19103，2026-12-31）；源码复核基线 3.26.30。

## 目录

```text
SKILL.md                技能主文件（判据 + 决策树 + 八阶段流程 + 验收）
NOTICE.md               内容来源、语料基线、许可与版本
references/
  01-分支兼容与字段.md    MD3 / 官方 / 社区 fork 的字段与 API 差异
  02-规则串语法.md        默认简写、@js:、JSONPath、XPath、##正则
  03-配方库.md            37 条可复制配方（按编号编排）
  04-验收与排错.md        13 条验收 + 故障对照表
  05-交付与模板.md        命名、分组、注释七段、落盘、骨架
  06-新版本能力.md        3.26.x 新能力与迁移
  07-真实语料基线.md      130 条社区真实源的字段使用率统计
  08-精读案例集.md        逐行精读的实战案例
  09-加密站实战流水线.md  加密站点的端到端流水线
  10-App算法源与Rhino兼容.md  App 私有接口源与 Rhino 兼容
  11-实测运维与多源优化.md  3.26.34 实测增量、升级回归、直链分享、多源优化判据
scripts/                校验、回放、调试、交付工具
```

## 快速开始

1. 先读 `SKILL.md` 的「三条铁律」与「五分钟决策树」，确定走哪条路。
2. 按八阶段流程写：通真机通道 → 侦察 → 落样本 → 写解析 → 本地回放 → 静态校验 → 真机调试 → 验收。
3. 交付前跑机检：

```bash
pip install beautifulsoup4 lxml
python scripts/lint_sources.py <书源.json>
python scripts/verify_delivery.py --deliver-dir <交付目录> --author yourname
```

## 脚本

| 脚本 | 用途 |
|---|---|
| `lint_sources.py` | 静态校验：字段白名单、规则语法、分支兼容 |
| `verify_rule.py` | 单条规则串的本地回放校验 |
| `mutation_test.py` / `mutation_meta_test.py` | 变异实验：验证校验脚本真能抓住缺陷 |
| `bench_corpus.py` | 语料统计基线 |
| `ws_debug.py` / `ws_search.py` / `ws_probe.py` | 真机 Web 服务调试与探测 |
| `gatekeeper_pow.py` | Gatekeeper PoW 挑战墙求解 |
| `rule_sim.cjs` | 规则串模拟器（Node） |
| `verify_delivery.py` | 交付验收（命名、注释、清单） |

> 说明：`gen_fontmap.py`（字体反爬映射表生成）与 `rhino_sandbox_run.mjs`（桌面 Rhino 离线验证）未随本仓库发布，文档中相关引用仅供自建参考；`scripts/aaawz_source.json` 为脱敏结构样例，不能直接运行。

## 依赖

- Python 3.10+（脚本用到较新语法）
- `beautifulsoup4`、`lxml`（`pip install beautifulsoup4 lxml`）
- Node 18+（仅 `rule_sim.cjs` 需要）

## 来源与许可

MIT。内容整理自作者自有笔记与公开语料统计，第三方项目与站点仅作对照，不含其代码。详见 `NOTICE.md`。

## 免责

本仓库仅供学习与技术研究。书源规则指向的内容版权归原站与原作者所有，请支持正版；请遵守目标站点的服务条款与当地法律。
