# NOTICE · 来源、许可与版本

## 技能定位
本技能把「阅读（Legado）书源」的判据、语法、配方与验收流程固化成可执行步骤，判定基准是 **HapeLee/legado-with-MD3**，同时要求写出的源在 **LegadoTeam/legado** 等其他分支可跑。

## 内容来源（作者自有笔记与工具整理）
本技能包由作者整理的五篇领域笔记改写并公开呈现：
- 《Legado 书源写法总纲》
- 《Legado 书源编写工作流》
- 《Legado 书源规则串语法与 JS-API》
- 《Legado 书源配方集》
- 《番茄 App 签名链与 Rhino 兼容》

公开仓库只包含本仓库内的文档与脚本，不附原始知识库。随仓库分发的工具位于 `scripts/`（lint_sources.py / verify_rule.py / ws_*.py / verify_delivery.py / gatekeeper_pow.py / rule_sim.cjs 等）。

## 事实基础
- **语料**：1848 条去重真实书源、39072 条规则串；有 error 的源 38/1844 = 2.1%。
- **MD3 源码**：`HapeLee/legado-with-MD3` @ `main`，versionCode 32640（2026-11-21 现场核对 build.gradle.kts）。
- **官方源码**：`LegadoTeam/legado` @ `330e606c`（2026-11-01 clone）。
- **MD3 文档**：17 个 help md + VitePress 站（26 页）。文档实测有六处与代码不符，判据以源码为准。

## 许可
MIT。脚本与模板来自作者自有笔记与工具整理，可自由复用；引用请保留本 NOTICE。

## 版本
- 2026-12-31 v1.3：公开前脱敏——站点协议密钥与签名密钥改用占位符；移除内部知识库路径、私有笔记链接与未随仓库发布脚本的错误指向；功能说明不变。
- 2026-12-31 v1.2：实机锚点更新到 MD3 3.26.34；同步 API `data` 包装、Web 服务开关重置、`themeAware` 默认键、`concurrentRate` 按需与 `encodeURIComponent` 口径、直链分享入口、多源优化判据；新增 references/11。
- 2026-11-24 v1.1：配方库补到 37 条并按配方集编号编排；references/01 重复章节号归位；补登第五篇领域笔记与 references/10。
- 2026-11-21 v1.0：首版。SKILL.md + 5 篇 references + 18 个脚本/数据文件。
