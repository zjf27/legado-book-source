---
name: legado-book-source
description: 阅读（Legado）书源从零编写到交付的全流程技能，以 HapeLee/legado-with-MD3 为判定基准、同时保证在官方 LegadoTeam/legado 等其他分支可跑。覆盖站点侦察、五段规则（搜索/详情/目录/正文/发现）、规则串语法（默认简写/@js:/JSONPath/XPath/##正则）、java.* API 上下文与 MD3 禁写清单、反爬与动态签名、POST 全量目录、正文拼图、字体反爬、登录源、多站点聚合、Gatekeeper 挑战墙、静态校验与 HTTP 回放、真机 Web 服务调试、交付命名与注释规范。用于「写一个书源」「源在 MD3 上不能用」「搜索没结果/封面不显示/目录不全/正文空白」「导入书源崩溃」「兼容官方分支」「书源静态校验」「书源真机调试」等场景。
license: MIT（作者整理的五篇领域笔记 + 1848 条真实语料统计 + MD3/官方源码比对，见 NOTICE.md）
---

# 阅读书源编写（MD3 基准 · 多分支兼容）

> 目标：**在 MD3 分支完全可用，在官方等其他分支也能跑。**
> 判据优先级：**源码 > 实机 > 语料统计 > 文档**（文档实测有七处与代码不符）。
> 版本锚点：MD3 **3.26.34**（versionCode 19103，2026-12-31 实机升级）/ 源码字段复核基线 3.26.30（versionCode 32640）/ 官方 `LegadoTeam/legado` @ `330e606c`（核对日 2026-11-22）。3.26.19→3.26.30 规则实体只多 `ExploreRule.pageParam`；3.26.31→3.26.34 实机增量与升级回归见 `references/11-实测运维与多源优化.md`。

## 0. 三条铁律

1. **MD3 是基准，不是超集。** MD3 多 3 个字段（`homepageModules`/`pageParam`/`relatedBooks`），但少官方 11 个 JS API、2 个 UrlOption、3 个字段。**只写两分支交集**才是兼容写法。
2. **静默失败是常态。** 选择器打空、属性名写错、`###` 无匹配、未知 UrlOption 键、拼错 `layout_`——全部不报错、返回空串。**「没报错」≠「取到了」**。
3. **`@js:` 调 `java.*` 的源，本机 PASS 不算 PASS。** 真机 Rhino 的 `java.ajax` 返回 Java String 包装对象（`.length` 是方法、`.charAt()` 返回码点），本机 Node 测不出来。必须走真机通道。

## 1. 五分钟决策树

| 你看到的 | 走哪条路 | 详见 |
|---|---|---|
| JSON 响应（`Content-Type: application/json` 或首字符 `{`/`[`） | 纯 JSON 接口源，`$.data.list[*]` | §3.1 / 配方 1 |
| HTML 且结构简单 | 默认简写（裸写选择器） | §3.2 / 配方 2 |
| 详情页只渲染几十章，有「加载更多」接口 | `tocUrl` 返回「URL + JSON 选项」 | 配方 25 |
| 正文无 `<img>`，只有 `var num/pasd` 脚本 | `content` 用 `@js:` 拼图 | 配方 26 |
| 任何路径 403 + `{"challenge_url":...}` | Gatekeeper PoW 挑战墙 | 配方 22 |
| 站点每天改签名/变量名 | 结构提取（下载站点 JS 现算） | 配方 13.1 |
| 正文乱码/方块 | 字体反爬 `queryTTF`+`replaceFont` | 配方 18 |
| 多域名/多站聚合 | 假域名容器 + `route` 变量 | 配方 16 |
| 需要登录 | `loginUrl`+`loginUi`（MD3 只 5 种 type） | 配方 20 |
| 用户说「导入你的源后 App 崩了」 | 先看堆栈是不是 CME | 配方 24 |
| 正文要显示「段评数」小气泡 | 插 `<img src="dp:N">`（3.26.30+） | §3.6 / 参考 06 |
| 想加首页模块 / 相关推荐 | `homepageModules` / `relatedBooks`（仅 MD3，字段有坑） | 参考 06 |

**第一步永远是侦察**：

```bash
curl -s -A "Mozilla/5.0 (Windows NT 10.0; Win64; x64)" "https://站点/search?q=剑来" -o s.html
head -c 300 s.html; file s.html
grep -c "Just a moment\|_cf_chl_opt\|challenge-platform" s.html
grep -o '<p class="[^"]*">[^<]*</p>' s.html | head -5
grep -o "\.ttf\|\.woff2\?" s.html | sort -u
```

五问必答：**HTML 还是 JSON / 编码 / GET 还是 POST / 有无反爬 / 目录与正文是否分页**。落样本再调选择器。

**六问定层（有反爬时必答）**：换 IP 够不够？→ 换头够不够？→ 要不要真浏览器？→ 节奏要不要降？四问决定封在哪一层，再选工具：代理 / `header` / curl_cffi 指纹 / camoufox·nodriver 真浏览器 / 降速。**层没定就逆算法是最贵的错**；分层判别与加密站流水线见 `references/09-加密站实战流水线.md`。

## 2. 最小可跑骨架

```json
{
  "bookSourceName": "示例站(yourname)",
  "bookSourceUrl": "https://www.example.com",
  "bookSourceGroup": "小说",
  "bookSourceType": 0,
  "enabled": true,
  "concurrentRate": "",
  "header": "{\"User-Agent\":\"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36\"}",
  "searchUrl": "https://www.example.com/search?q={{encodeURIComponent(key)}}&page={{page}}",
  "ruleSearch": {
    "bookList": ".result-list li",
    "name": ".book-name@text||h3@text",
    "author": ".author@text||span.au@text",
    "bookUrl": "tag.a.0@href",
    "coverUrl": "@CSS:.cover > img@src",
    "kind": ".cat@text&&.status@text",
    "lastChapter": ".latest@text"
  },
  "ruleBookInfo": {
    "name": "h1@text",
    "author": ".author@text",
    "intro": "#intro@html",
    "coverUrl": "@CSS:.book-cover > img@src",
    "kind": ".tag@text",
    "tocUrl": "#catalog@href"
  },
  "ruleToc": { "chapterList": "#list dd a", "chapterName": "text", "chapterUrl": "@href" },
  "ruleContent": { "content": "#content@html", "replaceRegex": "##\\s*(本章未完|请收藏|最新网址).*?$" }
}
```

**顺序**：搜索 → 详情 → 目录 → 正文 → 发现页。倒着写是最贵的返工。
**最小字段**：搜索 `bookList/name/bookUrl/author`；详情 `name/author/intro/tocUrl`；目录 `chapterList/chapterName/chapterUrl`；正文 `content`。

## 3. 五段速查

### 3.1 搜索
- `{{key}}`/`{{page}}` 是模板：**`{{key}}` 原样替换、不编码**，关键词含 `&` `#` 会被截断；searchUrl 写 `q={{encodeURIComponent(key)}}`（实测只编码一次，不会再被二次编码）；不要在 searchUrl 里写 `java.encodeURI(key)`（那会变 `%25` 双重编码）。
- JSON 接口：`"bookList": "$.data.list[*]"`，子字段 `$.title`；不需要 `@Json:`。
- POST：`"https://site/api/search,{\"method\":\"POST\",\"body\":\"k={{key}}&p={{page}}\"}"`。
- 缺 `bookList` 或 `bookUrl` = 不可用源。`checkKeyWord`（398 条用）过滤「猜你喜欢」噪声。

### 3.2 详情
- `ruleBookInfo.init`（261 条用）在解析前执行；取值后用 `{{@get:{x}}}` 引用，**不能直接 `java.get('x')`**。
- `tocUrl` 支持 `"URL,{JSON 选项}"`（配方 25）。
- `ruleBookInfo.updateTime` 是**死字段**，日期要显示只能并进 `kind`（配方 27）。

### 3.3 目录
- 倒序规则前加 `-`，正序加 `+`。
- `nextTocUrl` 别直接返回所有分页链接（会把第 1 页抓两次），抠总页数生成 2..N（配方 8）。
- 终止 = 返回空串或 URL 已访问过（内建去环）。
- 条目不足一页的分组必须补 `bookUrlPattern`，否则翻到底报「无法从作品链接解析 ID」（配方 28）。

### 3.4 正文
- `content` 用 `@html` 保留段落；`@text` 丢换行。
- `nextContentUrl`（707 条用）返回空才停；多页自动并发。
- `replaceRegex`（479 条用）只需写「删什么」——客户端会先按行 trim、再套正则、再加两个全角空格。
- 图片解密 `imageDecode`/`coverDecodeJs` 必须返回 `ByteArray`，绑定 `book/result/src`（配方 14）。

### 3.5 发现页
- `exploreUrl` 是页面结构描述：`标题::URL` 文本行或 JSON 数组 `{title,url,style}`。
- `layout_flexBasisPercent` 是 **Float 0~1**（0.25 主流），拼错 `Persent` 静默失效。
- 翻页只能自己写 `{{page}}`（App 不会自动追加，`usePageParamFallback` 默认 false）。
- `ruleExplore.pageParam` 只在纯静态 URL + 非 page 参数名时生效，官方分支没有——不写。

### 3.6 段评气泡（3.26.30+）

- 正文里插 `<img src="dp:12">` 或 `<img src='dp:12,{"status":"emphasis","displayColor":"#FF0000"}'>`，渲染成本地 SVG 气泡，**不联网、不需要开关**。
- scheme 形态 `bubble://paragraph?num=12&status=emphasis&displayColor=%23FF0000`（颜色 `#` 要写 `%23`）。
- 键：`num`/`count`/`text`/`label`/`displayText`/`status`/`displayColor`/`type`/`style`；`type` 的 `comment`/`comments`/`review`/`paragraph`/`paragraphcomment` 都指向段评面板。
- 气泡自带 `click`/`pclick` 若含 `showCmt(`/`showComment(`/`paragraph` 会被客户端接管；`java.showBrowser(url, html)` 开半屏 WebView 弹窗。
- **段评规则本身在 MD3 是死字段**：`ruleReview` 存盘写 `"null"`，重启即丢——书源拉不到段评，只能给数字。
- 全文与气泡包格式：`references/06-新版本能力.md`。

## 4. 规则串速查

分发顺序（第一个匹配赢）：`@CSS:`（大小写不敏感）→ `@@` → `@XPath:` → `@Json:` → `isJSON`/`$.`/`$[` → `/` 开头 → 默认简写。

| 写法 | 语义 | 注意 |
|---|---|---|
| `.list li@tag.a@href` | 默认简写，`@` 分段 | 裸写与 `@@` 等价，84.3% 语料裸写 |
| `@CSS:div.x > img@src` | 整串交给 jsoup `select` | 唯一能用 `>`、选择器含 `@` 的写法 |
| `@text`/`@ownText`/`@html`/`@all` | 文本/不含子节点/去 script 的 HTML/原 HTML | 任意属性名静默空串；**属性列表自动去重** |
| `.x.0@text`/`.x[-1]@text`/`.x[1:3]@text` | 索引 0 基、负数、区间 | `!` 排除，`.`/`!` 是整体筛选方式 |
| `.a@text||.b@text` | 取第一个**非空结果集** | 救不了「匹配到多个」（配方 23） |
| `.a@text&&.b@text` | 多结果拼接 | 适合 kind |
| `.a%%.b` | 按索引交错合并 | 双语对行，不是交集 |
| `##正则##替换` | 全局替换 | `###` = 只替换第一个匹配，无匹配返回空串 |
| `{{expr}}` | 模板，`@`/`$.`/`//` 开头当规则否则当 JS | URL 里先于页码数组替换 |
| `@put:{k:$.id}`/`@get:{k}` | 规则变量 | 值必须是花括号 JSON，内部不能有 `}` |

## 5. JS 与 java.* API

三种形态：`@js:...` 整段、`.sel<js>result.trim()</js>` 内联加工、`{{...}}` 模板。

四个上下文（`java` 是继承树）：

| 上下文 | 独有成员 |
|---|---|
| 规则串 | `AnalyzeRule`：getString/getStringList/getElement/getElements/get/put/setContent… + `JsExtensions` 100 个 |
| URL / `{{}}` / `loginCheckJs` | `AnalyzeUrl`：ruleUrl/url/headerMap/getStrResponse/get/post/getByteArray… |
| 登录 `action`/`login()` | `SourceLoginJsExtensions` 12 个 |
| RSS | `RssJsExtensions` 3 个 |

**MD3 规则上下文没有的 11 个**（官方有）：showBrowser / openVideoPlayer / refreshBookInfo / refreshBookToc / refreshContent / cacheContent / getBatchContext / getSourceNavigationContext / singleFlight / lock / tick。前 5 个只在登录上下文可用。

硬约束：
- `jsLib` 一律 `var`，不用 `const`/`let`（Rhino 无块级作用域）。
- `@js:` 顶层不能写 `return`（SyntaxError 被吞，字段回退原文）——用三元或 IIFE。
- `java.ajax` 失败**不抛异常**、返回堆栈字符串；判活只能用 `java.get`（有 `statusCode()`/`body()`）。
- `java.ajax`/`.body()`/`.attr()` 返回值先 `""+` 强转（Java String 包装）。
- `loginCheckJs` 必须返回 `Packages.io.legado.app.help.http.StrResponse(url, body)`；返回 `true` 直接 ClassCastException。
- `source.getVariable()` 无参、`setVariable(String)` 单参，多值自己 JSON 序列化。
- `ruleReview`（段评）在 MD3 是死字段：`stringToReviewRule` 恒 `return null`、`reviewRuleToString` 返回 `"null"`，写段评规则只对官方有意义。

## 6. 八阶段与验收

| 阶段 | 做什么 | 出口判据 |
|---|---|---|
| 0 通道 | 打通真机调试 | `ws_debug.py` 出完整事件流 |
| `scripts/rule_sim.cjs` | 离线规则模拟器：本地样本目录跑五段规则，0.3s 一轮，不碰真站 | `node rule_sim.cjs --source x.json --dir 样本目录 --key 词` |
| 1 侦察 | 形态/接口/反爬 | 能贴出真实 curl 响应 |
| 2 落样本 | 响应存本地 | 有原文可离线试选择器 |
| 3 写解析 | 五段 | 每段取到非空值 |
| 4 本地回放 | `verify_rule.py` | 打印书名/作者/链接（不含 `@js:` 调 java 才作数） |
| 5 静态校验 | `lint_sources.py` | 退出码 0 |
| 6 真机调试 | `ws_debug.py` | 四段全「解析完成」 |
| 7 验收 | 逐条清单 | 用**没打开过的书**、连续 3 本 |

**验收 13 条**：3 关键词出书名 / 详情五字段非空 / 目录首章第 1 章末章最新 / 正文非空非乱码非 HTML 源码 / 正文分页 / 目录分页 / 未打开过的书 / 连续 3 本 / 并发限速按需（`concurrentRate` 不是必填） / 桌面 UA / `bookSourceUrl` 唯一 / group 只写门类 / 注释首段【来源】且「版权」只在免责句。

**验收补一条（2026-11-22 教训）**：截一张详情页图，逐行核对「分类 / 最新 / 共 N 章 / 简介」四个位置——WS 日志只证明字段取到了值，不证明显示在对的行（字段落位见 references/01 第七节、坑 73）。

## 7. 失败对照表

| 症状 | 最可能原因 | 修法 |
|---|---|---|
| 发现页按钮点了报 `Can't find method` | `java.searchBook` 只在 RSS 上下文、`java.refreshExplore` 只在登录 UI 上下文 | 换 `java.startBrowser` 或删调用，见 references/10 第九节 |
| 搜索关键词含 `&` `#` 只搜到前半截 | `{{key}}` 原样替换不编码 | searchUrl 写 `q={{encodeURIComponent(key)}}` |
| 打开任何书都显示同一本的目录 | ruleToc 写了固定书 ID 兜底 | 解析不出 ID 时返回 `[]` + `java.log`，见 references/10 第九节 |
| 搜索 0 结果无报错 | 模板错 / bookList 打空 / 双重编码 | 样本跑选择器；去掉规则里的 `java.encodeURI`，改用 `{{encodeURIComponent(key)}}` |
| 只有封面不显示 | 单值字段多值，被 `\n` 拼成一个 URL | `@CSS:容器 > img@src` 锁唯一；真机看「获取封面链接」是否 1 行 |
| 目录只有几十章 | 全量在 POST 接口 | `tocUrl` 返回 `"URL,{...}"`（配方 25） |
| 翻到底报「无法从作品链接解析 ID」 | 空列表 + 无 bookUrlPattern | 补 `bookUrlPattern`（配方 28） |
| 正文空白 | 空标签/CSS 伪元素/JS 渲染 | 看原始 HTML；找接口或 webView |
| 正文有 HTML 标签 | 用了 `@text`/`@all` | 用 `@html` |
| 字段值变原始 HTML/JSON | `@js:` 顶层 return | 三元或 IIFE（配方 32） |
| 昨天好今天崩 | 每日随机签名 | 结构提取四步（配方 13.1） |
| 全路径 403 | 挑战墙不是封站 | `gatekeeper_pow.py` 先验；四入口内联（配方 22） |
| 全站 403/5xx、换了 IP 也没变 | 不是封 IP，是协议/浏览器指纹层 | 先用 curl_cffi impersonate 或 camoufox 复测；别先逆签名（见 `references/09-加密站实战流水线.md`） |
| 搜不到但 curl 通 | 过墙 GET 带了 Origin | GET 只带空 header |
| 导入后崩（CME） | App 并发缺陷不是源 | 配方 24 三步定性，别改源 |
| 详情改规则无变化 | 详情页缓存 | 换没打开过的书验收 |
| 真机报 `ReferenceError: "BigInt" is not defined` | 宿主 Rhino 没有 BigInt | 把 BigInt 全量改成 `java.math.BigInteger`（references/10 对照表）；`grep -c "BigInt("` 必须为 0 |
| APP 接口 HTTP 200 但 body 长度 0 | 签名头/设备/registerkey 不对，不是域名失效 | references/10 第三节逐件查；别写进注释说站点改版 |
| registerkey 回 `verify fail`、全 APP 接口同时空体 | 设备被判废，签名链不能自愈，重写算法无用 | 转免签名老 GET 接口（references/10 第五节）：段评 `idea/list`、书评 `novel_comment/book`、正文/目录/详情走网页链 |
| 段评接口返回 `{"code":101003}` | 缺 `item_version` 参数（不是接口下线） | 补 `&item_version=0` |
| 搜索只能翻出第一页 | `searchUrl` 里 offset 写死 | 改 `offset={{(page-1)*10}}`；`{{}}` 是 JS 表达式求值（真机日志 page=1 显示 `offset=0` 即证） |
| 正文插图整段消失 | 图 src 是 `{{image_domain}}{...}` 占位符，被当坏图删了 | 提 `web_uri` 拼 `https://p3-novel.byteimg.com/origin/{web_uri}`（references/10 第八节） |
| 有声书详情六字段全空 | 网页 `/api/book/info` 回 `code:-1 查无此书` | 搜索时把元数据落 source 变量，详情回读兜底 |
| 正文偶发缺字、字段名残缺（`{"image_type"` 变 `"mage_type"`） | 手写 JSON 扫描器转义分支 `i += 2` 多吃一字符 | 改用 `JSON.parse`；必须手写时改 `i += 1` |
| 书评面板恒为空、日志只有章评 | 评论接口只走需登录签名的 POST（`/novel/commentapi/...` 回 `Code:110001`） | 改走免签 GET，先验证响应形状再渲染（references/10 第十节） |
| 评论表情显示成 `[微笑]` 文本 | 接口只给方括号占位，App 内由表情资源渲染 | 渲染层做方括号→emoji 映射，未命中保留原文（用户会自造梗） |
| 「热门/最新」两 tab 内容一样 | 排序参数服务端全忽略 | 逐个试 `sort/comment_sort/sort_type/order...` 比对 id 序列，无效就砍单 tab（references/10 第十节） |
| 「查看 N 条回复」点了必失败 | 回复详情接口免签上下文一律 101003 | 只显示主列表内嵌 3 条，按钮改「其余需在 App 内查看」 |
| 正文只有约 200 字、末尾停在 `<p` | 网页对锁定章只给试读（`isChapterLock=true`），不是解析 bug | 全文靠设备凭证：cached 设备要排在所有判死逻辑之前（references/10 第十一节） |
| APP 正文接口 200 + body 空、`registerkey` 回 `verify fail` | 设备未注册或 secret_key 失效，签名链不能自愈 | 别重写签名；保住源变量 `fq_device`（同 bookSourceUrl 升级会沿用），见 references/10 第十一节 |
| 段评气泡全是 99+ | 渲染层封顶写死 `n > 99 ? "99+" : n`，不是计数错 | 改千/万缩写，先用 comment_list 的 `count` 与 idea_count 交叉验证计数本身（references/10 第十二节） |
| 注册 `verify fail`、锁章只剩 200 字 | `revHex` 里对 `BigInteger.toString(16)` 的返回值当 JS 字符串用，抛错被吞 | `Packages.java.*` 返回值一律先 `String()`；`BigInt` 优先、`bi()` 兜底（references/10 第十二节） |
| 同一张表情包显示成两张（上面动下面不动） | `image_data[].dynamic_url` 是 .gif 真动图，`image_url` 是同一 hash 的 cover.png 静态封面 | 去重键取 32 位 hex hash，`.gif/.awebp/.webp` 优先 | references/10 第十五节 |
| 回复一次展开一百条、越点越乱 | 初始渲染条数与每次展开步长都用同一个上限 | 初始 3 条，每次 `offset=已显示数&count=10`，按钮显示剩余数（references/10 第十六节） |
| 评论配图太大 / 同一张图两遍 / 动图不动 | 动图是 `.awebp` WebP，`image_url[]` 只有 jpeg 缩略图，两数组各含一份 | `image_data.dynamic_url` 优先 + 按 `/tos-cn-`~`~` 前缀去重，上限 3 张（references/10 第十三节） |
| 短章节被插「网页只返回 N 字试读」红字 | 试读阈值写死字数，正常短章也命中 | 用 `chapterWordNumber` 比例判（<50%），布尔字段 `fqJsonStr` 取不到（references/10 第十四节） |
| 评论图桌面能看到、真机一片空白 | `loading="lazy"` 在 Legado 的 WebView 里不触发 | 评论图去掉 `loading`，补 `referrerpolicy='no-referrer'` + `alt` + `onerror` 占位（references/10 第十七节） |
| 子回复只显示昵称、没有「回复 @某人」 | 初始 3 条与展开的 10 条走两段不同的拼接模板，只改一处另一处照旧光秃 | 三处同时改：`fqCmMapC` 的 `reps[].to` + 主 return 的 `to`（`fqReplies` 吃到的是单条回复对象）+ `moreRep` 模板的 `L[i].to`；`reply_to_user_info` 只在 `reply_to_reply_id != 0` 的条目上，且常在第 4 条之后（references/10 第二十六节） |
| 段评面板看不到「追评」 | 段评/章评接口根本没有 `addition_comment` | 追评只在书评接口（29 条里 8 条有），段评 12 条实测 0 条，不要凭空补 UI（references/10 第二十七节） |
| 颜文字末尾显示成方框 | 孤立组合符 U+0300–U+036F 前面没有基字 | `emo()` 丢弃行首/空白后的组合符，跟在实字后的（如 `·͈` 的 U+0348）保留（references/10 第十七节） |
| 正文每章 4–5 秒、段评面板 2 秒 | ①池设备逐台重试 ②注册后 2 秒 CPU 忙等 ③缓存写在书源变量（MD3 上 put 后 get 为 null，等于没缓存） | 注册优先 + 删忙等 + 改模块级 `__FQC2`/`__FQCONTENT`（references/10 第十八节） |
| 面板内容区全空、tab 点了没反应 | 面板 HTML 里的 script 语法错，整段 `<script>` 编译失败 | 在 `</head>` 前注入独立 script 注册 `window.onerror` 拿行列号；空串用 `q("")` 生成（references/10 第十九节） |
| 面板结构正常、点开某个 tab 报 `ReferenceError: "xxx" 未定义` | 整段替换旧函数时把紧随其后的另一个函数一起截掉了 | 改完跑函数名集合 diff；`ask("JSON.stringify(NAME(...)")` 的 NAME 必须在集合里（references/10 第二十节） |
| 看几十章后内存涨、越读越卡 | 模块级缓存对象没人清 | 清理内联在写入函数体里，别只留一个单独的 cap 函数等人调（references/10 第二十二节） |
| 书评/段评面板打不开、报 `no device` | 免签 GET 出口里先调了设备注册，注册失败就整体返回 err | 免签接口不传设备参数也回 200，去掉依赖（references/10 第二十一节） |
| 书评看不到「追评」、回复串里看不出在跟谁说话 | `addition_comment.text` 与 `reply_to_user_info.user_name` 两个字段没渲染 | 追评独立块渲染；回复写成「昵称 回复 @对方：内容」（references/10 第二十三节） |
| 书评点「还有 N 条回复，点击展开」必报错 | 书评评论没有 item_id，回复详情接口只服务段评/章评 | 按 `c.iid` 是否为空分流：空则静态提示，非空才可点（references/10 第二十三节） |
| 每读一章正文都卡约 1 秒 | `fqContent` 第一步就新注册设备，没用上一章存下的凭证 | 顺序改为 cached 设备 → 注册 → 设备池 → 网页（references/10 第二十四节） |
| 关键词带 `&`/`#` 只出前半截（升级回归先查） | searchUrl 仍是裸 `{{key}}` | 改 `q={{encodeURIComponent(key)}}`，用 `魔法&少女` 真机回归 |
| 升级 3.26.34 后对账所有源都「多一个字段」 | 新版给 `ruleContent` 自动补 `themeAware:false` | 比对前规范化 pop 该默认键；别把它写回旧版 final |
| 升级后 Web 服务连不上 | 开关被重置为关；adb forward 还在但不监听 | 「我的」页第一张卡片开「Web 服务」；再 `curl 21122/getBookSources` |
| 升级后 `/getBookSources` 解析报类型错 | 响应由数组变为 `{data:[...],errorMsg,isSuccess}` | 先取 `data`（`/getBookshelf` 同） |
| @js 报「字符串文字没有限制」或字段突然空 | @js 字符串字面量里出现 `##`，被 Legado 当规则分隔符截断 | 诊断标记改用 `' ~~ '` 等不含 `##` 的串 |
| 想要「阅读分享里的直链」却找不到分享按钮 | 入口在多选模式的导出里 | 长按书源→只勾目标（别带番茄）→底部 ⋮ 上滑→导出→上传 URL；结果 `https://shuyuan.mgz6.com/shuyuan/<32hex>.json`，详见 `references/11` |
| 上传直链截到旧成功提示 / 报 `stream was reset: PROTOCOL_ERROR` | Snackbar 常驻旧消息；服务偶发 HTTP/2 重置 | 轮询截图等新 Snackbar；失败重试；下载核对 200/字节数/书源归属 |

## 8. 交付规范

- 一源一文件，文件名 = `bookSourceName` + `.json`，只留最新版。
- 完全自建/换站重写加半角 `(yourname)`；局部改不加，改者写进注释【来源】。
- `bookSourceGroup` **只写门类**（小说/漫画），不写作者标识（会变垃圾 Tab）。
- 注释七段式，首段标题只能【来源】；「版权」二字只许出现在免责句 `<内容类型>内容版权归原站与原作者所有，请支持正版`。
- `concurrentRate` **不是必填**：留空 = 不限速；`"N"` = 每 N 毫秒 1 次（`"1000"` = 1 秒 1 次）；`"N/M"` = M 毫秒窗口内最多 N 次（`"8/1000"` = 限并发 8）。普通小说/接口源留空，只有站点明确限频或图片源全量并发易被封时才写 `N/M`，别默认填 `"1000"`。
- `bookSourceUrl` 唯一且稳定（主键，改了就变新源，不能塞多域名）。

## 9. 随技能脚本

```bash
python scripts/lint_sources.py --inputs my.json --out ./lint_out     # 0 干净 / 1 有错 / 2 没查成
python scripts/verify_rule.py my.json 剑来                            # HTTP 回放
python scripts/ws_debug.py --tag https://my-site.com --key 剑来        # 真机单源全链路
python scripts/ws_search.py 剑来 --limit 80 --json-out ws.jsonl        # 真机全源
python scripts/ws_probe.py --tag https://my-site.com --key 剑来 --js-file diag.js
python scripts/verify_delivery.py --deliver-dir ./deliver --author yourname # 交付验收
```

检查项：未知顶层/规则字段、必备字段缺失、能力缺失、失效标记、`{{` 未闭合、URL 尾选项、`<js>` 配对、`java.*` 归类；3.26.30 起另有四类——`homepageModules` 结构（`type` 8 种，无 `filter`）、`kindTitle`/`layoutConfig`（文档有代码无，warn）、`relatedBooks` 必填（error）、段评气泡写法（warn）；`ruleReview` 只报 info（MD3 存盘即丢）。severity 含义：error=源写错，warn=可能不生效或分支差异，info=记录事实。

自检（改脚本后必跑，三条缺一不可）：

1. 正例：`python scripts/lint_sources.py --inputs scripts/recipe1_example.json scripts/compat_skeleton.json --out ./lint_out` → 末行 `clean=2 errors=0 warns=0`，退出码 0。
2. 变异：`python scripts/mutation_test.py` → `RESULT fail=0/27`（27 = 17 正例 + 5 反例 + 1 干净副本 + 4 条新增宽严用例），退出码 0；它证明每条新检查都真的能抓到缺陷、且不误杀。
3. 真实语料回归：`python scripts/lint_sources.py --inputs <语料> --out /tmp/lint_real`，130 条社区源应维持 `clean≥128 errors≤2`，且 2 条 error 必须是已知真错（见 `references/07-真实语料基线.md`）；clean 掉了即说明新检查在误杀真实源。

现成骨架：`scripts/compat_skeleton.json`（18 字段，只用两分支交集，`lint` 已 clean）——新源从它改，别从零写。

依赖：`lint_sources.py` 纯标准库且必须与 `java_api_source.txt` 同目录；`verify_rule.py` 所需的 `beautifulsoup4 4.15.0` 与 `lxml 6.1.3` 已随 `scripts/` 一并安装（同目录 `bs4/`、`lxml/`），开箱即可跑；WS 脚本纯标准库。

## 10. 参考索引

| 文件 | 内容 |
|---|---|
| `references/01-分支兼容与字段.md` | 分支事实表、逐项差异、禁写清单、字段全表、MD3 独有字段 |
| `references/02-规则串语法.md` | 解析器、简写、索引、组合符、正则、模板、@put/@get、JS 三形态、java 继承树、loginCheckJs、source/cookie/cache |
| `references/03-配方库.md` | 37 个配方全文（按 01–37 编号编排） |
| `references/04-验收与排错.md` | 八阶段细节、真机通道、事件流判读、内省、变异验证、73 条坑 |
| `references/05-交付与模板.md` | 命名分组、七段注释模板、交付清单、源骨架 |
| `references/06-新版本能力.md` | 3.26.20–3.26.30 增量、段评气泡 `dp:`/`bubble://` 全表、`homepageModules` 文档与代码差异、`proxy` 键、升级复核 SOP |
| `references/07-真实语料基线.md` | 130 条社区源实测：字段/子字段使用率、写法分布（`@css:` 仅 14 处）、java API 频次、单引号 JSON 真相、分支独有字段普及率 0、lint 真实语料判据 |
| `references/08-精读案例集.md` | 精读 130 条社区源的 9 个完整案例（API 源/登录签名/Cookie 取签/Cloudflare/GBK 两步搜索/表单批量/OSS 直链/文件源 @put 链/图片源/LZ压缩+字形混淆+loginCheckJs 三合一）+ 10 条横向判据 + 机制使用率速查 |
| `references/09-加密站实战流水线.md` | 八步流水线（CDP 侦察→契约表→解压链验证→字体静态/动态判定→写源→mock 回放→真机验收）、工具表、五个反直觉坑、交付清单 |
| `references/10-App算法源与Rhino兼容.md` | App 私有接口源（番茄类）：BigInt 判定与 `java.math.BigInteger` 移植表、签名头与空 body 判据、网页正文链优先、桌面 Rhino 离线验证、六条验收、正文与段评的加载速度（注册优先/去忙等/模块级缓存） |
| `references/11-实测运维与多源优化.md` | 3.26.34 实测增量（API 多包 data、themeAware 默认键、Web 服务开关、MainActivity）、升级回归顺序、阅读直链分享（多选→⋮→导出→上传 URL）与上传验真、多源优化通用判据、ws_debug 回归关键词设计 |

**溯源**：作者整理的 5 篇领域笔记 + 配套校验/样本资产；语料 1848 条 / 39072 条规则串；MD3 源码复核基线 **3.26.30**（versionCode 32640，2026-11-22）；实机运行 **3.26.34**（versionCode 19103，2026-12-31）；官方 @ 330e606c（2026-11-01）。详见 `NOTICE.md`。
