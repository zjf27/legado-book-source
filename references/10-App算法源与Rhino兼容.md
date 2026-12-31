# 10 · App 算法源与 Rhino 兼容

**什么时候读本文**：源要打的是**手机 App 的私有接口**（番茄、七猫、书旗这类），靠 `x-argus`/`x-gorgon`/`x-ladon`/`sign` 之类签名头过闸，或者手里拿到的是「网络流传的 App 算法版源」需要修。纯网页源不需要。

## 一、先做一次静态判定（30 秒）

```bash
grep -c "BigInt(" <jsLib.js>            # 期望 0
grep -oE "x-(argus|ladon|khronos|gorgon)|sign\(|_sign" <jsLib.js> | sort | uniq -c
```

- `BigInt(` **> 0 即在旧宿主崩**（`ReferenceError: "BigInt" is not defined`）。**宿主版本不可控**：Rhino 1.7.15 无 BigInt，1.8.0 有（实测 `typeof BigInt === "function"`）、Legado 各分支自带的 Rhino 版本各不相同——所以移植判据永远是「`BigInt(` = 0」，不能拿桌面 1.8.0 能跑当通过。
- 有签名头说明是 App 源，后续任何「接口 200 但 body 空」都先怀疑签名/设备，不要怀疑域名。

## 二、BigInt → java.math.BigInteger 移植（唯一可行的路）

| JS | Rhino |
|---|---|
| `BigInt("0x...") ` | `new BigInteger("...", 16)` |
| `+` `-` `*` `/` | `add` `subtract` `multiply` `divide` |
| `%` | `mod`（非负）/ `remainder`（可负） |
| `<<` `>>` `>>>` | `shiftLeft` / `shiftRight` / `shiftRight` |
| `&` `\|` `^` | `and` `or` `xor` |
| `a & ~b` | `andNot(b)` |
| `~a` | `not()` **后必须 `and(掩码)`** |
| `(a>>n)&1` / `a \|= 1n<<n` | `testBit(n)` / `setBit(n)`、`clearBit(n)` |
| `toString(16)` / `Number(a)` | 同名 / `intValue()`、`longValue()` |

三条必查（改完逐条 grep）：

1. **不可变**：`x.add(y);` 不赋值等于没写，且**不报错**——症状是签名永远对不上。
2. `not()` 缺 `and(mask)` 会让负号无限扩散，输出长度暴涨。
3. `BigInt` 字面量后缀 `n`（`1n`、`0xffffn`）语法直接报错，必须全部清掉。

## 三、App 源的必备件与失败形态

| 部件 | 作用 | 失败形态 |
|---|---|---|
| 设备池（device_id/install_id/secret_key） | 一切签名的主体 | 全部过期 → 换设备或降级网页链 |
| `device_register` | 补注册 | 响应缺 `install_id/device_id` 即失败 |
| `registerkey`（如 `/reading/crypt/registerkey`） | 换正文 AES 密钥 | 失败不报错，正文接口回空；真机会给 `verify fail` |
| 签名头（`x-khronos`/`x-ss-req-ticket`/`x-ladon`/`x-argus`） | 过闸 | **HTTP 200 + body 长度 0** |

**判据铁律**：App 接口「200 且空 body」= 签名或设备不对；域名失效会连 TCP 都不通。别把空 body 当「站点改版」写进注释。

**更狠的一种**：设备池全过期 + 自己注册的设备也被判 `verify fail`（番茄 2026-11-24 实测）。这时整条签名链作废，**重写算法没用**（算法没变，是设备/风控判废）——直接跳第五节换免签名通道。

## 四、正文链选型：能走网页就走网页

| 链 | 前提 | 建议 |
|---|---|---|
| App 正文（`reader/full`、`batch_full`） | 设备注册 + registerkey + AES 解密 + 响应整体加密 | 仅在网页链不可用时兜底 |
| 网页正文（`/{reader|chapter}/{id}`） | 只要 UA 像浏览器 | **首选**；正文在 HTML 的 `"chapterData":{...}` 里，是合法 JSON |

网页链的坑：`content` 是转义 HTML，图片占位 `{{image_domain}}{"image_type":1,...}` 必须整段丢弃（保留会显示成一串 JSON）。用 `JSON.parse` 解析 `chapterData`，**不要自己手写扫描器**——手写扫描器在转义分支多吃一个字符（`i += 2` 应为 `i += 1`），症状是「正文偶发缺字、字段名残缺」。

## 五、签不动时的退路：免签名老 GET 接口（先试这个，别先啃签名）

一批**老 UGC / 阅读接口不验签名**，只认 `User-Agent: com.dragon.read`。签名链报废后，段评、书评、目录、详情全靠它们。

| 用途 | 接口 | 关键参数 |
|---|---|---|
| 段评计数（正文气泡） | `GET /reading/ugc/idea/list/v/` | `item_id`、`book_id`、`aid`、`app_name=novelapp`、`comment_source=3`、`server_channel=7`、**`item_version`（必带）** |
| 某段评论列表 | `GET /reading/ugc/idea/comment_list/v/` | 同上 + `para_index`、`count`、`offset` |
| 书评列表 | `GET /reading/ugc/novel_comment/book/v/` | `book_id`、`aid`、`app_name`、`cursor`、`count` |
| 目录（网页域） | `GET /api/reader/directory/detail?bookId=` | `data.allItemIds` |
| 详情（网页域） | `GET /api/book/info?bookId=` | 驼峰字段，要映射成下划线风格 |
| 正文（网页域） | `GET /reader/{itemId}` | `chapterData` |

推广到别的站点：**先找「段评/书评/榜单」这类老接口试免签名**，命中率远高于正文接口；正文一律先试网页链。

坑：`item_version` 缺了返回 `{"code":101003,"message":"操作失败，请稍后再试"}`，不是 404，极易误判成接口下线。`idea/list` 的 `data.idea_data` 是「段号 → {idea_count,…}」字典（`"0"` 章评、`"10000"` 章末）；`comment_list` 的 `data.comments` 是扁平结构，要自己拼分页对象。

## 六、桌面 Rhino 离线验证（不等真机、不用 adb）

说明：原配套脚本 `rhino_sandbox_run.mjs` 未随公开仓库发布；以下命令示例供自行搭建桌面 Rhino 离线验证时参考。

```bash
node rhino_sandbox_run.mjs --selftest --cp "rhino-1.8.0.jar;rhino-tools-1.8.0.jar"   # 期望 SELFTEST OK rhino=true bigint=function，退出码 0
node rhino_sandbox_run.mjs --jslib <jsLib> --code <测试.js> --cp "rhino-1.8.0.jar;rhino-tools-1.8.0.jar"
```

`--cp` 收多 jar，按系统分隔符拼（Windows 分号、POSIX 冒号），逐个校验、缺哪个报哪个；1.8 起 shell 工具从主 jar 拆到 `rhino-tools`，只给主 jar 会 `ClassNotFoundException: org.mozilla.javascript.tools.shell.Main`。

测试脚本里可以直接 `print(...)` 打关键中间量（签名长度、解密后前 40 字符、耗时）。**注意**：mock 的 `java.ajax` 会抛错、`getSource()` 返回 null，依赖它们的函数要在测试脚本里自行兜底。

**不适用**：`java.ajax` 专有行为、`source.getVariable` 持久化语义、UI 相关（toast/菜单）——这些只能真机 WS 验。

## 七、交付前验收清单

- [ ] `grep -c "BigInt("` = 0，且无 `\d+n` 字面量
- [ ] 桌面 Rhino 跑通五段（搜索/详情/目录/正文/发现），正文无 PUA、无 `{{image_domain}}` 残留、无字面 `\n`
- [ ] 设备失效已记忆（source 变量 + 跨日清空），二次调用耗时降到百毫秒级
- [ ] 详情/目录有进程内缓存（多字段共享一次请求），否则详情页会按字段数×300 ms 叠加
- [ ] 搜索/发现返回的 title 已剥 HTML 标签（`<em>` 高亮）
- [ ] 注释里不写「失效」「dp:」等会触发 lint 误报的词（见 SKILL §8）
- [ ] 有声书/音频版混排已在注释说明，判据是**目录首章标题**「第 N 集」（不是 author 里的「主播：」）

## 八、网页侧三块最容易漏的数据

**① 图片是占位符**：`src="{{image_domain}}{"image_type":1,...,"web_uri":"novel-static/xxx"}"`。页面里没有可替换的域名变量，实测 `https://p3-novel.byteimg.com/origin/{web_uri}` 返回 200 image/jpeg（无 `/origin/` 回 400、p9 回 403）。把含占位符的 `<img>…</img>` 整段删掉会丢正文插图，那是缺陷不是清理。

**② 搜索分页只能靠 offset**：`searchUrl` 写死 `offset=0` 时 Legado 翻页无效。写 `offset={{(page-1)*10}}`；`{{}}` 按 JS 表达式求值，真机日志里 page=1 显示 `offset=0` 而非字面量即可验证。

**③ 有声书详情六字段全空**：网页 `/api/book/info` 对音频书回 `{"data":{},"code":-1,"message":"查无此书"}`，APP 链又不可用时详情全空。解法：搜索/发现解析时把 `book_id → {书名,作者,分类,简介,封面,字数}` 落到 source 变量（带 200 条上限的索引清理），详情拿不到就回读。

## 九、三个假 API 与两处静默错数据（v53）

| 现象 | 根因 | 改法 |
|---|---|---|
| 发现页按钮点了报 `Can't find method` | `java.searchBook` 只在 RSS 上下文存在 | 换 `java.startBrowser('https://fanqienovel.com/search/'+encodeURIComponent(k),'番茄搜索')`（该路由 200，`/search?q=` 是 404） |
| 同上，但只看到 toast 提示 | `java.refreshExplore` 只在登录 UI 上下文，异常被 `try/catch` 吞掉 | 删掉该调用，只用 toast 说明「重开未读章节生效」 |
| 打开任何一本书都是同一本的目录 | `ruleToc` 写了固定书 ID 兜底 | 解析不出 ID 时返回 `[]` 并 `java.log` |
| 搜「斗破&苍穹」只搜到「斗破」 | `{{key}}` 原样替换，不编码 | `q={{encodeURIComponent(key)}}` |
| 搜任何词都回 10 条无关书 | 接口本身对任意词都做模糊召回 | 别指望 `checkKeyWord`（写错字即失效），在 bookList 的 @js 里按书名含关键词做稳定排序 |

## 十、书评/段评：表情是文本、图在回复里、排序参数多半是假的（v54/v55）

App 类书源的评论区有三件事必须先在接口层确认，否则渲染层写多漂亮都是空转。

**1. 表情不是图片，是方括号占位。** 实测某站的 174 条书评里只有 `[送心][赞][微笑][捂脸][吃瓜][笑哭][奸笑][思考]` 这类纯文本，既无 `<img>` 富文本也无表情图 URL。做法：渲染时把 `[xx]` 逐个替换成 emoji 字符，映射表留「未命中就原样显示」的口子——用户会自造梗（实测出现过 `[雀食神作]`，那是文字）。

**2. 图片字段不一定在主评论上。** 同一个站点：主评论 29 条，所有非头像 URL 全部落在 `reply_list[].image_url[]` / `image_data[]` / `expand_image_url[]`；加 `need_image=1` 也没用。看主评论「有图」的截图不代表接口给得到——App 新版评论体系（`/novel/commentapi/comment/list/{gid}/v1/`）要签名+登录，免签一律 `Code:110001`。判据：把响应里所有 `^https?://` 字符串按字段路径聚合计数，看它们到底挂在谁身上。

**3. 排序参数先验证再写 UI。** `sort / comment_sort / sort_type / order / order_type / filter_type / comment_type` 逐个试，若返回的 id 序列完全一致，就是服务端全忽略——不要做「热门 / 最新」双 tab，做了就是两个 tab 内容一样，还白耗一次请求（实测首开 3.1s → 单请求 1.7s）。这类坑常写成「注释里已经写对了、后来的重写又走回去」，审计时优先搜注释里的旧结论。

**4. 回复详情接口通常是另一套权限。** `/reading/ugc/reply/book_detail/v/`、`/reading/ugc/novel_comment/book_detail/v/` 这类在免签上下文普遍 101003；主列表只内嵌 3 条 `reply_outshow_row`。与其留一个点了必失败的「查看 N 条回复」按钮，不如把文案改成「其余 N 条回复需在 App 内查看」。

**5. 评论图是带签名临时 URL**（`?x-expires=&x-signature=`）：WebView 能直接加载，但签名会过期，缓存整页 HTML 长期不刷会裂图；实时拉列表则每次都是新签名。

**离线验收（不占真机）**：把面板 HTML 写到临时文件，`msedge --headless=new --dump-dom file:///...` 取渲染后 DOM，数卡片数、emoji 码点数、`<img src="https://` 数量、以及 `.tx` 里残留的 `[xx]`——残留集合应只剩用户自制梗。

## 十一、正文只剩 200 字：先判锁章，再看设备凭证（v56/v57）

| 观察 | 含义 | 做法 |
| --- | --- | --- |
| 正文约 200 字、末尾停在未闭合 `<p` | 网页对锁定章只给试读 | 读 `chapterData.isChapterLock`；true 就是试读，不是解析 bug |
| 同书第 1 章全文、后面章只有 200 字 | 锁章按章控制，不是全书控制 | 不要拿首章通过就当整本通过 |
| APP `batch_full` 回 200 + body 空 | 设备未注册，或 secret_key 失效 | 正文全靠 `registerkey` 协商出的 secret_key，未注册设备一律空 |
| 旧版能看全文、新版不能 | 旧版 APP 优先、新版网页优先 | 网页锁章返回的 200 字也算成功，会把 APP 链短路 |
| 设备「当天判死」后整天无全文 | `fq_app_day` / `fq_dead_ids` 把有效设备排除了 | cached 设备要无条件优先，dead 与节流只作用于设备池和自注册 |

**关键**：`registerkey` 一旦对未授权设备普遍 `verify fail`（2026-11 实测本项目 jsLib、开源参考实现、上游 APK 三方同时不通），就别再重写签名——**唯一有价值的是保住用户设备上那份已注册凭证**。源变量按 `bookSourceUrl` 存，同 URL 升级能沿用，所以 `fqContent` 里 cached 必须排在所有判死逻辑之前。

**读者登录**：`/login`、`/user/login` 都 404 回首页，`/main/writer/login` 是作家专区，读者登录只有首页弹窗；`loginUrl` 写 `https://fanqienovel.com/`，登录后 `java.getCookie('https://fanqienovel.com')` 取 Cookie 拼进网页正文请求头。网页对锁定章即便登录也只给试读（要 SVIP），登录主要服务书评互动。

**真机读回内部状态**：诊断代码挂 `ruleSearch.name`（`@js:` 开头）返回 `[DIAG]...`，跑 `ws_debug.py --tag <源URL> --key a`，日志「获取书名」那行即诊断输出，不必操作 UI。实测 `[DIAG]cached=none src=web len=200 partial=true appErr=register:no key: verify fail`。

## 十二、revHex / Java 对象 / 注册失败（v60→v62）

| 现象 | 真因 | 修法 |
|---|---|---|
| 注册返回 `verify fail`，锁章只剩 200 字 | `revHex` 里 `bi(String(id),10)` 返回 java.lang.String，对它调 `.substr` 抛 TypeError | 恢复 `BigInt(id)`，兜底分支用 `String(bi(...).toString(16))` |
| 池设备一律 `content="Invalid"` | 预置设备已过期，只能靠自注册 | 保证注册链可用，别指望池设备 |

**通用规则**：`Packages.java.*` 的返回值不是 JS 原始值，任何字符串方法调用前先 `String()`；`BigInteger.toString(16)` 给的是 Java String。
**判据**：真机挂 `ruleSearch.name` 诊断，输出 `reg=OK/FAIL + src=app/web + len`，一次看清是注册坏还是正文链坏。

## 十三、评论配图：动图是 WebP、同图会重复（v63）

- 番茄评论的动图不是 GIF，是 `.awebp` WebP 动画；`image_url[]` 只有 `.jpeg` 静态缩略图，动图在 `image_data[].dynamic_url`（与 `web_url` 同值）。
- 同一张图在 `image_url[]` 与 `image_data[]` 各出现一次 → 不去重就渲染两遍。去重键取 URL 中 `/tos-cn-` 后第一个 `~` 之前的部分。
- 取图顺序：`image_data` 的 dynamic_url/web_url/expand_web_url → `image_url[]` → `expand_image_url[]`，上限 3 张（多图评论常见）。
- 面板尺寸：主评论图 `max-width:56%;max-height:300px`，回复图 `max-width:130px;max-height:130px`；WebView 原生播 WebP 动画，无需额外处理。

## 十四、章评接口与试读判定（v64）

- 章评：`/reading/ugc/novel_comment/item/v/?book_id=&item_id=&count=&offset=&aid=1967&app_name=novelapp`，顶层 `comment[]`/`comment_cnt`/`has_more`/`next_offset`，单条结构与书评同，可共用映射函数。
- 多数章节 `comment_cnt=0` 是正常的（抽查 9 章仅 2 章有数据），别把空结果当接口失效。
- 段评 `idea_data` 里没有 `"0"`/`"10000"` 键，旧代码据它算的「章评数/章末数」恒 0，是死字段；章评数只能取 `comment_cnt`。
- 试读判定用 `chapterWordNumber` 比例（`plain.length < wordNum*0.5`），不要写死 300 字——短章会被误判。`isChapterLock` 是布尔，`fqJsonStr` 取不到。

## 十五、评论表情包：cover.png 与同名 GIF 是同一张图（v66/v67）

| 现象 | 真相 | 修法 |
|---|---|---|
| 同一张表情包显示成两张，上面动、下面不动 | `image_data[].dynamic_url` 是 `.gif` 真动图；`image_url[]`/`web_url`/`expand_web_url` 是同一 hash 的 `fanqieCustomize_frame/<hash>/cover.png` 静态封面 | 去重键优先取 URL 里的 32 位 hex hash；rank 让 `.gif/.awebp/.webp` 优先于 `cover.png` |
| 图片是 `http://p3.douyinpic.com` | 明文 http，WebView 可能拦 | 统一 `http://` → `https://`（实测同字节） |

## 十六、回复展开的粒度（v67）

默认渲染 3 条，剩余显示「还有 N 条回复，点击展开」，每次 `offset=已显示数&count=10`，放完自动移除按钮。一次性渲染 100 条会显得「展开过头」。

## 十七、评论图懒加载与颜文字方框（v68）

**A. 评论图在真机不显示、桌面 Edge 正常**：数据层与 HTML 都对（真机诊断 imgs 长度=1、DOM 里有真实 img 标签指向 p3-reading-sign.fqnovelpic.com），但 Legado 的 WebView 遇到 loading="lazy" 时图片没触发加载。修法：评论图一律不要 loading 属性，直接全量加载（评论图最多 3 张，代价可忽略），并补 referrerpolicy='no-referrer' 与 alt / onerror 降透明度占位。

**B. 颜文字尾巴显示成方框**：`₍˄·͈༝·͈˄*₎◞ ̑̑` 末尾是两个 U+0311（组合用上倒短音符），前面只有空格没有基字，Android 与官方 App 都渲染成方框。修法：emo() 里先扫一遍，U+0300–U+036F 区间的组合符若位于行首或紧跟空白就丢弃；跟在实字后的（如 `·͈` 的 U+0348）必须保留，否则会改变原意。

**C. 展开到底要能收起**：moreRep 追加的回复加 .xr 标记；当 tot <= now 时不删按钮，改 data-mode='expanded' + 文字「收起 ^」，再点就 querySelectorAll('.xr') 逆序移除、恢复「还有 N 条回复，点击展开」。

| 症状 | 真因 | 修法 |
|---|---|---|
| 评论图桌面有、真机没有 | loading="lazy" 未触发 | 去掉 loading，加 referrerpolicy='no-referrer' |
| 颜文字末尾两坨方框 | 孤立组合符 U+0311 | emo() 删掉行首/空白后的 U+0300–U+036F |
| 展开完回不去 | 按钮放完就移除 | 改「收起 ^」+ .xr 标记整批移除 |
## 十八、正文与段评的加载速度：三个真凶（v69/v70）

真机（MuMu + Legado MD3 3.26.30）单章正文 7,685 ms、段评面板约 2 s。三个真凶都不是算法问题：

1. **书源变量写后读为 null**：`java.getSource().put/get` 实测 `put` 后立刻 `get` 得 null，所以所有基于 `fqDget/fqDput` 的缓存**从未生效**。改用模块级对象 `__FQC2`（模块级变量在同一次阅读会话里能跨调用保持，实测二次调用 0 ms）。
2. **注册后的 2 秒 CPU 忙等**：`while(nowMs()-start<2000){}`。四步直调（devReg/alertCheck/activate/regKey）合计只要 645 ms，**不忙等照样拿得到 secret_key**。删掉后 `fqRegister` 4,617 ms → 766 ms。
3. **正文链先轮询 5 台过期池设备**：每台 171 ms × 5 = 855 ms 白等。改**注册优先**（成功 0.77 s 直接取文）→ cached → 池 → 网页，加 `__FQCONTENT` 模块缓存（**只缓存 APP 全文，不缓存网页试读**），单章 7,685 ms → 1,142 ms、二次 0 ms。

段评面板另有两条：章评改懒加载（切 tab 才请求，省 87 ms）；面板 HTML 整页缓存 `__FQPUI`（key = itemId|pi，TTL 5 分钟，上限 12 条）→ 2,046 ms → 636 ms、二次 0 ms。

| 指标 | 前 | 后 |
| --- | --- | --- |
| 单章正文首次 | 7,685 ms | 1,142 ms |
| 单章正文二次 | 7,685 ms | 0 ms |
| 段评面板首次 | 约 2,046 ms | 636 ms |
| 段评面板二次 | 约 2,046 ms | 0 ms |
| fqRegister | 4,617 ms | 766 ms |

判据：真机上跑 `fqDput('x','1'); fqDget('x')`，返回 null 就说明变量层不可用，别再往上叠缓存；注册慢就把四步分别计时，正常合计 600–700 ms。

## 十九、面板 HTML 里的 script 语法错（v70→v71）

面板是「一整条 HTML 字符串（style + div + script）」，**script 语法错 = 整页内容不渲染**：骨架在、内容区全空、tab 点了没反应。

错法样本：`a.push('…+q(PACK.bid)+",\"\",20))"…')` 里 `\"` 在单引号字符串中退化成裸 `"`，拼出 `","",20`，两个字符串字面量相邻 → `SyntaxError: missing ) after argument list`。**空串一律用 `q("")` 生成**。

四级定位，只有最后一级能给行列号：

| 手段 | 结果 |
| --- | --- |
| Rhino 量 `h.length` | 正常，查不出来 |
| `node --check` 抽出的 script | 语法 OK（抽错段就白测） |
| Edge `--dump-dom` | `cmt=0`，只证明坏了 |
| **`</head>` 前注入独立 script 注册 `window.onerror`** | `SyntaxError: missing ) after argument list\|line12\|col3170` |

**onerror 必须独立注册**：写进同一个大 script 里，编译失败时它自己也没注册上。

验收判据：`--dump-dom` 后数 `class="cmt"` 个数，必须等于该段评论数；0 就是 script 挂了。

## 二十、「整段替换」会连带删掉后面的函数（v72）

按「旧版函数共 N 字符 → 整段替换」改巨型 jsLib 时，很容易把紧随其后的**另一个函数**一起截掉。v69 就这么丢了 `fqChapterComments`，症状是 UI 结构正常、点开数据 tab 报 `ReferenceError: "xxx" 未定义`。

改完必跑函数名集合 diff（`function NAME(` 与 `NAME = function` 两种形态都算），丢名字就是真删了。

另一条：面板里 `ask("JSON.stringify(NAME(...)")` 的 NAME 必须都在函数集合里 —— `ask` 走独立求值上下文，缺函数只在运行期报错。

## 二十一、免签接口不该依赖设备（v74）

`fqUgcGet` 是所有书评/段评/章评/回复的公共出口，原先第一句 `fqEnsureDev()` 失败就 `{err:'no device'}`，等于设备注册挂了评论区全废，且每次首次开面板都要等注册。

实测 api3b / api5a / api5b 三个域名带不带 `device_id` 都回 HTTP200 + 同样的 5 条评论。**给免签接口加设备参数前先测一次不带参数的响应**；需要设备的只有 APP 签名链。

## 二十二、模块级缓存必须自己管上限（v73）

书源变量不可用后缓存改模块级对象，但模块级对象没有生命周期：v69 定义的 `fqCapContent` 只在定义后空跑一次，之后每次写 `__FQCONTENT` 都不调，整本 1496 章正文常驻内存。v73 在写入点补调用并改成「超 80 删到剩 40」。

正确写法是把清理内联在写入函数体里（`__FQC2` 判 80、`__FQPUI` 判 12），不可能漏调。grep 清理函数的**调用点**，只有定义处一处就是没接上。

## 二十三、评论面板漏渲染的两类内容（v75）

| 字段 | 在哪 | 含义 | 修法 |
|---|---|---|---|
| `addition_comment.text` | 书评单条评论 | 追评（作者/读者后续补充） | `fqCmMapC` 返回 `add`，`cardHtml` 用独立块渲染 |
| `reply_to_user_info.user_name` | `reply_list[]` 每条 | 被回复者的昵称 | 每条回复渲染成 `昵称 回复 @对方：内容` |

**书评的回复永远只能看内嵌那几条**：`/reading/ugc/reply/item_detail/v/` 必须同时带 `comment_id + item_id + book_id`，而书评评论没有 item_id（只带 comment_id 返回 101002）。所以书评的「还有 N 条回复」只能是静态提示，段评/章评才能点击展开。判断代码里 `c.iid` 是否为空即可分流。

## 二十四、正文链要先用手上的设备，不要每章重注册（v76）

v69 把 `fqRegister()` 放到 `fqContent` 最前，理由是「注册 766ms 比轮询 5 台过期设备 855ms 快」。代价是每读一章都新注册一台设备。

正确顺序：模块级正文缓存 → **上一章存下的设备** → 注册新设备 → 预置设备池 → 网页兜底。

真机实测（同一本书两章）：

```
[V76]c1=1204ms src=app | c2=234ms src=app | c3=0ms（缓存）
```

首次含注册 766ms；换章只走 cached 取文 234ms。改造前每章约 1000ms。

**判据**：只要 `fqGetDev()` 能拿到带 `secret_key` 的设备，就直接 `fqTryContent` 试一次，失败再走注册。不要因为「上次注册很快」就把注册提成第一步。

## 二十六、「回复 @某人」两条渲染路径，只修一条等于没修（v78）

子回复分两批、走两段代码：初始 3 条走 `cardHtml`（取 `fqCmMapC` 的 `reps[].to`），点击展开的 10 条走 `moreRep` 的回调（取 `fqReplies()` 返回的 `list[].to`）。v75 只改了前者，展开那批既无字段也无模板 → 用户视角就是「没修好」。

三个必须同时成立的点：

1. `fqCmMapC` 的 `reps.push` 带 `to`（初始 3 条用）；
2. `fqCmMapC` 的主 return 也带 `to`（`fqReplies` 传进来的是单条回复对象，`reps` 恒空，不加这条模板取不到值）；
3. `moreRep` 的拼接模板写 `(L[i].to?" 回复 @"+esc(L[i].to):"")`。

判据：`reply_to_user_info` 只出现在 `reply_to_reply_id != 0` 的条目上，且常排在第 4 条之后（实测 10 条里只有 [8][9] 有）→ 初始 3 条天然看不到，只能靠展开验。

## 二十七、追评只在书评接口里

`addition_comment` 实测：书评 29 条里 8 条有；章评（4 章抽查）0 条；段评（第69段 12 条）0 条。段评面板没有「追评」标签不是渲染漏了，是数据里没有。

## 二十八、坑速查

| 症状 | 根因 | 解 |
|---|---|---|
| `ReferenceError: "BigInt" is not defined` | 旧宿主 Rhino 无 BigInt | 按第二节移植 |
| 段评气泡全是 `99+` | 渲染层把 >99 一律压平，热门书整章都超 99 | 先比 `idea/list` 的 `idea_count` 与 `comment_list` 的 `count`（实测一致，计数没错），再把封顶换成千/万缩写 |
| 接口 200 但 body 空 | 签名/设备不对 | 查签名头与 registerkey；整链判废就转第五节 |
| registerkey 回 `verify fail` | 设备被判废，链不能自愈 | 转第五节免签名接口，别再重写签名 |
| `{"code":101003}` 在段评接口 | 缺 `item_version` 参数 | 加 `&item_version=0` |
| 正文偶发缺字、字段名残缺 | 手写 JSON 扫描器多吃字符 | 改用 `JSON.parse` 或修 `i += 1` |
| 正文出现可见 `\n` | 写成 `'\\n'` | 改 `'\n'` |
| 每章 4–5 秒 | 设备池逐台重试 + 注册后 2 秒忙等 | 注册优先 + 删忙等 + 模块级正文缓存（见第十八节） |
| 详情页 3 秒 | 每个字段各调一次详情接口 | 加内存缓存 |
| 搜索结果标题带 `<em>` | 高亮标签 | `String(t).replace(/<[^>]+>/g,'')` |
| 音频书正文恒 404 | 有声书没有文本正文 | 目录首章「第 N 集」即判有声书，给可读提示 |
