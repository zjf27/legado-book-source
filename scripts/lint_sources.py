#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""legado 书源静态校验器。

用途：对一批 legado 书源 JSON 逐条做静态体检，找出「官方/目标分支不认的字段与语法」、
「模板/正则/JSON 选项的结构性错误」、「失效标记」、「疑似缺规则」等问题。
它不联网、不启动 App，只做静态判定，因此快、可批量、可重复。

退出码：0 = 全部源无 error；1 = 存在 error 级问题；2 = 输入无法解析/参数错误（我没查成）。

自检：
    python lint_sources.py --inputs <某个书源.json> --out /tmp/lint_out
    期望 stdout 末行为 `RESULT ... errors=` 且退出码 0/1 之一；2 表示输入坏了。
"""
import argparse
import json
import os
import re
import sys
import traceback

# ---- 白名单：来自官方 LegadoTeam/legado@master 的源码字段定义（2026-11-01 抓取，2026-11-22 复核 33 字段未变） ----
SOURCE_FIELDS = {
    "bookSourceName", "bookSourceGroup", "bookSourceType", "bookSourceUrl",
    "bookSourceComment", "bookUrlPattern", "concurrentRate", "coverDecodeJs",
    "customButton", "customOrder", "enabled", "enabledCookieJar", "enabledExplore",
    "eventListener", "exploreScreen", "exploreUrl", "header", "jsLib",
    "lastUpdateTime", "loginCheckJs", "loginUi", "loginUrl", "mainJs", "respondTime",
    "ruleBookInfo", "ruleContent", "ruleExplore", "ruleReview", "ruleSearch",
    "ruleToc", "searchUrl", "variableComment", "weight",
}

# 历史字段：真实语料里 66% 的源仍带着它，3.26.x 的 BookSource/BaseSource 已无此属性
# （App 忽略），但导出器会原样写回。保留无害、删掉也不影响，只提示不报错。
LEGACY_SOURCE_FIELDS = {"enabledReview"}
# MD3 独有顶层字段：官方 BookSource 没有，官方分支忽略；不算未知字段错误。
MD3_ONLY_SOURCE_FIELDS = {"homepageModules"}

RULE_FIELDS = {
    "ruleSearch": {"author", "bookList", "bookUrl", "checkKeyWord", "coverUrl", "intro",
                   "kind", "lastChapter", "name", "updateTime", "wordCount"},
    "ruleExplore": {"author", "bookList", "bookUrl", "coverUrl", "intro", "kind",
                    "lastChapter", "name", "updateTime", "wordCount"},
    "ruleBookInfo": {"author", "canReName", "coverUrl", "downloadUrls", "init", "intro",
                     "kind", "lastChapter", "name", "relatedBooks", "tocUrl", "updateTime",
                     "wordCount"},
    "ruleToc": {"chapterList", "chapterName", "chapterUrl", "formatJs", "isPay", "isVip",
                "isVolume", "nextTocUrl", "preUpdateJs", "updateTime"},
    "ruleContent": {"callBackJs", "content", "contentBatch", "imageDecode", "imageStyle",
                    "maxBatchSize", "nextContentUrl", "payAction", "replaceRegex",
                    "sourceRegex", "subContent", "title", "webJs"},
    "ruleReview": {"avatarRule", "contentRule", "deleteUrl", "detailAvatarRule",
                   "detailBadgeRule", "detailContentRule", "detailIdRule", "detailListRule",
                   "detailNameRule", "enabled", "postQuoteUrl", "postReviewUrl",
                   "postTimeRule", "replyAvatarRule", "replyBadgeRule", "replyContentRule",
                   "replyIdRule", "replyListRule", "replyNameRule", "reviewDetailNextPageUrl",
                   "reviewDetailUrl", "reviewQuoteUrl", "reviewSummaryUrl", "reviewUrl",
                   "summaryCountRule", "summaryListRule", "summaryParagraphDataRule",
                   "summaryParagraphIndexRule", "voteDownUrl", "voteUpUrl"},
}
# 段评规则分支差异（2026-11-22 源码核对）：MD3 的 ReviewRule 只有 10 字段，且 BookSource.Converters
# 里 stringToReviewRule 恒 return null、reviewRuleToString 恒返回 "null" —— 存进即丢。官方 30 字段可用。
REVIEW_OFFICIAL = RULE_FIELDS["ruleReview"]
REVIEW_MD3 = {"avatarRule", "contentRule", "deleteUrl", "postQuoteUrl", "postReviewUrl",
              "postTimeRule", "reviewQuoteUrl", "reviewUrl", "voteDownUrl", "voteUpUrl"}
# 首页模块枚举（HomepageModuleType）：注意没有 filter
HOME_TYPES = {"banner", "ranking", "card", "grid", "gridRanking", "infiniteGrid",
              "waterfall", "buttonGroup"}
# java.* API 白名单：优先读同目录 java_api_source.txt（从官方 JsExtensions/JsEncodeUtils/
# WebJsExtensions/SourceLoginJsExtensions 源码提取，2026-11-01 共 116 个）。
# 注意：官方 jsHelp.md 只写 86 个，是文档节选而非全集；拿文档当白名单会误报大量真实 API。
_API_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "java_api_source.txt")
JAVA_API_DOC = set("""ajax ajaxAll ajaxTestAll cacheContent cacheFile clearTtsCache close
connect copyText createAsymmetricCrypto createSign createSymmetricCrypto deleteFile
digestHex downloadFile get get7zByteArrayContent get7zStringContent getCookie
getElement getElements getHeaderMap getLoginHeaderMap getLoginInfoMap getRarByteArrayContent
getRarStringContent getReadBookConfig getReadBookConfigMap getStrResponse getString
getStringList getThemeConfig getThemeConfigMap getTxtInFolder getVerificationCode getZipByteArrayContent
getZipStringContent head importScript log md5Encode open openVideoPlayer post put
queryBase64TTF queryTTF readTxtFile reGetBook refreshBookInfo refreshBookToc refreshContent
refreshExplore refreshTocUrl reLoginView replaceCookie replaceFont setContent setRedirectUrl
showBrowser showPhoto singleFlight startBrowser startBrowserAwait strResponse t2s tick
timeFormat toast toNumChapter un7zFile unArchiveFile unrarFile unzipFile upLoginData
url webView""".split())
def _load(fn, fallback=None):
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), fn)
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return {ln.strip() for ln in f if ln.strip()}
    return set(fallback or [])

# 三类上下文（MD3 3.26.19 源码实测）：规则上下文 / 登录UI上下文 / RSS上下文
JAVA_API = _load("md3_api_rule.txt", JAVA_API_DOC)
API_LOGIN = _load("md3_api_login.txt")
API_RSS = _load("md3_api_rss.txt")
# 官方 LegadoTeam/legado 有、MD3 3.26.19 已删除的 11 个规则上下文 API（comm 比对源码所得）。
# 命中它们不是拼写错误，而是「只兼容官方、在 MD3 上报 Can't find method」。
API_OFFICIAL_ONLY = _load("official_only_api.txt")
# Rhino 里可直接引用的 Java 包/类前缀，不是 java.* API，不参与白名单判定
JAVA_PACKAGES = {"lang", "util", "io", "net", "nio", "security", "awt", "math", "text",
                 "time", "sql", "reflect", "concurrent", "annotation", "applet", "beans"}
# 仅官方文档「不承诺」或第三方分支专有的写法
# 「能用但不是唯一写法」的语法。@CSS: 曾是 error，实测 495 条真实源被误杀：
# MD3 AnalyzeRule.kt:612-617 的 SourceRule.init 第一优先级分支就是 startsWith("@CSS:", true)，
# AnalyzeByJSoup.getStringList:90-96 还有专门 isCss 分支。它是合法语法，只是不主流。
NON_STANDARD_SYNTAX = {
    "@css:": ("info", "@CSS: 合法（解析器第一优先级分支），但社区仅 1.2% 使用；"
                       "裸写 .class 更主流，功能等价时优先裸写"),
}
MAX_STR = 4000  # 超长字符串（jsLib）只扫头部，避免重复正则开销


def walk_strings(obj, path="", depth=0):
    """递归产出 (路径, 字符串值)。"""
    if depth > 12:
        return
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from walk_strings(v, f"{path}.{k}" if path else k, depth + 1)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk_strings(v, f"{path}[{i}]", depth + 1)


def check_template(s):
    """{{...}} 闭合、内部为空、内部纯空白的结构问题。"""
    out = []
    opens, closes = s.count("{{"), s.count("}}")
    if opens > closes:
        out.append(("error", f"{{{{ }}}} 未闭合：{{{{×{opens} vs }}}}×{closes}（缺 {opens-closes} 个 }}）"))
    for m in re.finditer(r"\{\{(.*?)\}\}", s, re.S):
        inner = m.group(1).strip()
        if not inner:
            out.append(("error", "存在空的 {{}} 模板"))
    return out


def check_regex(s):
    """##regex## 与 ##regex### 的形式检查；Java 正则与 Python 不完全兼容，故只做结构判断。"""
    out = []
    for m in re.finditer(r"##(.+?)##(#|replace)", s, re.S):
        pat = m.group(1)
        if not pat.strip():
            out.append(("error", "存在空的 ## ## 正则段"))
            continue
        try:
            re.compile(pat)
        except re.error as e:
            out.append(("warn", f"正则无法用 Python 编译（Java 可能可以）：{pat[:40]}… 原因 {e}"))
    return out


def parse_lenient_json(raw):
    """按 Gson 宽松模式（单引号、裸键名、尾逗号）再解析一次，失败返回 None。

    Legado 的 GSON 是 GsonBuilder() 默认（宽松），只有 GSONStrict 显式 STRICT
    （AnalyzeUrl.kt:246-248 解析 UrlOption 正是先 Strict 再回落宽松），
    所以单引号 JSON 在 App 里可用——只能提示，不能判错。
    """
    t = raw.strip()
    try:
        return json.loads(t)
    except Exception:
        pass
    out, instr, q, i, n = [], False, "", 0, len(t)
    while i < n:
        c = t[i]
        if instr:
            if c == "\\":
                out.append(c)
                out.append(t[i + 1] if i + 1 < n else "")
                i += 2
                continue
            if c == q:
                instr = False
                out.append('"')
                i += 1
                continue
            out.append('\\"' if c == '"' else c)
            i += 1
            continue
        if c in "'\"":
            instr = True
            q = c
            out.append('"')
            i += 1
            continue
        out.append(c)
        i += 1
    s = "".join(out)
    s = re.sub(r"([{,]\s*)([A-Za-z_$][\w$.-]*)\s*:", r'\1"\2":', s)
    s = re.sub(r",\s*([}\]])", r"\1", s)
    try:
        return json.loads(s)
    except Exception:
        return None


URL_OPTION_KEYS = (
    "method", "body", "charset", "headers", "retry", "type", "webView", "webJs",
    "js", "bodyJs", "dnsIp", "origin", "serverID", "webViewDelayTime",
    "followRedirects", "timeout",
)


def check_json_option(s, path=""):
    """URL 模板尾部 ,{"charset":"gbk"} 这类选项：严格 JSON 最优，宽松可解析只提示。

    只对 URL 字段（path 含 url）生效，且尾部对象必须含 UrlOption 已知键——
    否则规则串里的 {{$.a}}##正则、@js 片段会被误判成「URL 选项」。
    """
    out = []
    if looks_like_js(s):
        return out  # @js:/<js> 里的 {...} 是代码片段，不做 JSON 判定
    if "url" not in path.lower():
        return out
    st = s.strip()
    if not (st.startswith("http") or st.startswith("/") or "://" in st):
        return out
    for m in re.finditer(r",(\{.*?\})\s*$", st, re.S):
        raw = m.group(1)
        if not any(k in raw for k in URL_OPTION_KEYS):
            continue
        if "{{" in raw or "}}" in raw:
            continue  # 选项里含 {{}} 模板占位，静态无法判定，交给真机 */

        try:
            json.loads(raw)
            continue
        except Exception:
            pass
        if parse_lenient_json(raw) is not None:
            out.append(("info", f"URL 选项用了单引号/裸键（宽松 Gson 可解析，App 能跑）：{raw[:60]}；建议改标准 JSON"))
        else:
            out.append(("warn", f"URL 末尾选项不是合法 JSON：{raw[:60]}"))
    return out


def looks_like_js(s):
    t = s.lstrip()
    return t.startswith("@js:") or t.startswith("<js>") or t.startswith("@")


def check_header(s, path):
    if not s or not s.strip():
        return []
    t = s.strip()
    if looks_like_js(t):
        return []
    try:
        v = json.loads(t)
        if not isinstance(v, dict):
            return [("warn", f"{path} 是合法 JSON 但不是对象")]
        return []
    except Exception:
        v = parse_lenient_json(t)
        if isinstance(v, dict):
            return [("info", f"{path} 用了单引号/裸键（宽松 Gson 可解析，App 能跑），建议改标准 JSON")]
        return [("warn", f"{path} 既不是合法 JSON 也没有 @js:/<js> 前缀")]


def check_homepage_modules(src):
    """homepageModules：结构、枚举、以及两处「文档有、代码没有」的字段。"""
    out = []
    raw = src.get("homepageModules")
    if raw is None:
        return out
    if not isinstance(raw, str) or not raw.strip():
        out.append(("error", "homepageModules 必须是非空 JSON 字符串（不能写成对象/数组）"))
        return out
    try:
        mods = json.loads(raw)
    except Exception as e:
        out.append(("error", f"homepageModules 不是合法 JSON：{e}"))
        return out
    if not isinstance(mods, list):
        out.append(("error", "homepageModules 必须是 JSON 数组"))
        return out
    seen = set()
    for i, m in enumerate(mods):
        tag = f"第 {i + 1} 个模块"
        if not isinstance(m, dict):
            out.append(("error", f"{tag}不是对象"))
            continue
        for need in ("key", "type", "title"):
            if not m.get(need):
                out.append(("error", f"{tag}缺必填字段 {need}"))
        mt = m.get("type")
        if mt and mt not in HOME_TYPES:
            out.append(("error", f"{tag} type={mt!r} 不在 8 种枚举内（filter 不存在）"))
        mk = m.get("key")
        if mk:
            if not re.fullmatch(r"[a-z0-9_]+", str(mk)):
                out.append(("warn", f"{tag} key={mk!r} 建议只用 [a-z0-9_]"))
            if mk in seen:
                out.append(("error", f"模块 key 重复：{mk}"))
            seen.add(mk)
        if "kindTitle" in m:
            out.append(("warn", f"{tag}的 kindTitle 在 MD3 3.26.x 无解析（ModuleDef 无此字段），写了不生效"))
        if "layoutConfig" in m:
            out.append(("warn", f"{tag}的 layoutConfig 同步入库时会丢失（syncModulesFromSource 未写入），只有手动加模块才保留"))
    return out


def check_related_books(src):
    """ruleBookInfo.relatedBooks：JSON 数组，title/url 必填。"""
    out = []
    rbi = src.get("ruleBookInfo")
    if not isinstance(rbi, dict):
        return out
    raw = rbi.get("relatedBooks")
    if raw is None:
        return out
    if not isinstance(raw, str):
        out.append(("error", "relatedBooks 必须是 JSON 数组字符串"))
        return out
    try:
        arr = json.loads(raw)
    except Exception as e:
        out.append(("error", f"relatedBooks 不是合法 JSON：{e}"))
        return out
    if not isinstance(arr, list):
        out.append(("error", "relatedBooks 必须是 JSON 数组"))
        return out
    for i, it in enumerate(arr):
        if not isinstance(it, dict):
            out.append(("error", f"relatedBooks 第 {i + 1} 项不是对象"))
            continue
        if not it.get("title") or not it.get("url"):
            out.append(("error", f"relatedBooks 第 {i + 1} 项缺 title 或 url（两者必填）"))
    return out


def check_bubble_syntax(s):
    """段评气泡：dp:<数字> / bubble://paragraph 必须带 num；命中即提示版本要求。"""
    out = []
    if '"dp:"' in s or "'dp:'" in s or '"bubble://' in s:
        return out  # JS 里拼接的情况，静态看不清
    ok = False
    for m in re.finditer(r"dp:([^\"'\s,>]*)", s):
        v = m.group(1)
        if v.isdigit():
            ok = True
        else:
            out.append(("warn", f"dp:{v[:12]} 不是数字（原生气泡只认 dp:<数字> 或 dp:<数字>,{{JSON}}）"))
    for m in re.finditer(r"bubble://paragraph\?([^\"'\s)]*)", s):
        q = m.group(1)
        if "num=" in q:
            ok = True
        else:
            out.append(("warn", f"bubble://paragraph 缺 num= 参数：{q[:40]}"))
    if ok:
        out.append(("info", "段评气泡需 MD3 3.26.30+：3.26.29 及更早会把 dp: 当远程图片下载，整章误判缓存失败（#2593）"))
    return out


def lint_one(src, idx):
    issues = []

    def add(sev, kind, detail):
        issues.append({"severity": sev, "kind": kind, "detail": detail})

    # 1) 顶层未知字段
    for k in src:
        if k in MD3_ONLY_SOURCE_FIELDS:
            add("info", "md3_only_field", f"顶层字段 {k} 只有 MD3 有，官方分支忽略")
            continue
        if k in LEGACY_SOURCE_FIELDS:
            add("info", "legacy_field", f"顶层字段 {k} 是历史字段（3.26.x 实体已无此属性，App 忽略；导出器仍会写），保留无害")
            continue
        if k not in SOURCE_FIELDS:
            add("error", "unknown_source_field", f"顶层字段 {k} 不在官方 BookSource 定义中（App 会忽略）")

    # 2) 规则子对象的未知字段
    for rk, allowed in RULE_FIELDS.items():
        if rk == "ruleReview":
            continue  # 段评单独判（见下），避免重复报
        rule = src.get(rk)
        if isinstance(rule, dict):
            for k in rule:
                if k not in allowed:
                    add("error", "unknown_rule_field", f"{rk}.{k} 不在官方规则定义中（App 会忽略）")

    # 段评规则：官方 30 字段白名单 + MD3 只有 10 字段且整体存不住
    rreview = src.get("ruleReview")
    if isinstance(rreview, dict) and rreview:
        add("info", "rule_review_dead_on_md3",
            "ruleReview 在 MD3 3.26.x 存盘即丢（Converters 恒写 \"null\"）：只有官方分支有效，段评气泡请用 dp:N")
        for k in rreview:
            if k not in REVIEW_OFFICIAL:
                add("error", "unknown_rule_field", f"ruleReview.{k} 不在官方规则定义中（App 会忽略）")
            elif k not in REVIEW_MD3:
                add("warn", "review_field_official_only", f"ruleReview.{k} 只有官方分支有，MD3 不认")

    # MD3 独有结构：首页模块 / 相关推荐
    for sev, msg in check_homepage_modules(src):
        add(sev, "homepage_modules", msg)
    for sev, msg in check_related_books(src):
        add(sev, "related_books", msg)

    # 3) 必备项
    if not src.get("bookSourceUrl"):
        add("error", "missing_key", "bookSourceUrl 为空（这是主键）")
    if not src.get("bookSourceName"):
        add("error", "missing_key", "bookSourceName 为空")
    t = src.get("bookSourceType", 0)
    if t not in (0, 1, 2, 3, 4):
        add("warn", "bad_type", f"bookSourceType={t} 不在 0-4")

    # 4) 搜索能力
    surl = src.get("searchUrl") or ""
    rsearch = src.get("ruleSearch") or {}
    if surl and not rsearch.get("bookList"):
        add("error", "no_search_list", "填了 searchUrl 但 ruleSearch.bookList 为空，搜索结果必然为空")
    if rsearch.get("bookList") and not surl:
        add("error", "no_search_url", "填了 ruleSearch.bookList 但 searchUrl 为空")
    if surl and "{{" not in surl and "key" not in surl:
        add("info", "fixed_search_url", "searchUrl 不含模板变量，可能是固定地址或纯 JS")

    # 5) 发现能力
    eurl = src.get("exploreUrl") or ""
    rexplore = src.get("ruleExplore") or {}
    if eurl and not rexplore.get("bookList"):
        eu = eurl.strip() if isinstance(eurl, str) else ""
        is_arr = False
        if eu.startswith("["):
            try:
                is_arr = isinstance(json.loads(eu), list)
            except Exception:
                is_arr = False
        # exploreUrl 直接给 JSON 数组（多入口）或 @js: 返回数组时，本来就不需要 bookList
        if not is_arr and not eu.startswith("@js:"):
            add("warn", "no_explore_list", "填了 exploreUrl 但 ruleExplore.bookList 为空")

    # 6) 类型相关的规则要求
    rcontent = src.get("ruleContent") or {}
    if t == 1 and not (rcontent.get("content") or ""):
        add("error", "audio_no_content", "音频源（type=1）必须有 ruleContent.content 把正文转成音频链接")
    if t == 2 and not (rcontent.get("imageDecode") or rcontent.get("imageStyle") or rcontent.get("content")):
        add("warn", "image_no_decode", "图片源（type=2）通常需要 ruleContent.imageDecode 或 content")

    # 7) 失效标记
    comment = src.get("bookSourceComment") or ""
    if re.search(r"//\s*Error|失效|Unsupported|Exception", comment, re.I):
        add("warn", "dead_marker", "bookSourceComment 里有报错/失效记录")

    # 8) 遍历所有字符串：模板/正则/JSON选项/header/JS语法/API 白名单
    for path, s in walk_strings(src):
        if not isinstance(s, str) or not s:
            continue
        head = s[:MAX_STR]
        for sev, msg in check_template(head):
            add(sev, "template", f"{path}: {msg}")
        for sev, msg in check_regex(head):
            add(sev, "regex", f"{path}: {msg}")
        for sev, msg in check_json_option(head, path):
            add(sev, "url_option", f"{path}: {msg}")
        low = head.lower()
        for marker, (sev, hint) in NON_STANDARD_SYNTAX.items():
            if marker in low:
                add(sev, "nonstandard_syntax", f"{path}: {hint}")
        if path == "header":
            for sev, msg in check_header(s, path):
                add(sev, "header", msg)
        for sev, msg in check_bubble_syntax(head):
            add(sev, "bubble", f"{path}: {msg}")
        # java.* API 四类判定（白名单来自 MD3 源码，不是 jsHelp.md 节选）：
        #   JAVA_API 规则上下文 / API_LOGIN 登录上下文 / API_RSS 订阅上下文 / API_OFFICIAL_ONLY 官方独有
        for m in set(re.findall(r"\bjava\.([A-Za-z][A-Za-z0-9_]*)", head)):
            if m in JAVA_PACKAGES or m in JAVA_API:
                continue
            if m in API_OFFICIAL_ONLY:
                add("warn", "official_only_api",
                    f"{path}: java.{m} 只有官方分支有，MD3 已删（规则上下文调用报 Can't find method）")
                continue
            if m in API_LOGIN or m in API_RSS:
                ctx = "登录UI" if m in API_LOGIN else "RSS"
                add("info", "only_login_or_rss_context",
                    f"{path}: java.{m} 仅在{ctx}上下文可用，普通规则里调用会报 Can't find method")
                continue
            add("error", "unknown_java_api",
                f"{path}: java.{m} 不在 MD3 源码的 java.* 白名单内（拼写错误、魔改 API 或别的 fork 专有）")
        # <js> 配对：按整串判（截断到 MAX_STR 会把长 jsLib/exploreUrl 的收尾切掉，41 条假报警即由此而来）
        # bookSourceComment 是说明文字，提到 <js> 属正常书写，不参与配对判定
        if path != "bookSourceComment" and s.count("<js>") != s.count("</js>"):
            add("error", "js_tag",
                f"{path}: <js> 与 </js> 数量不匹配（{s.count(chr(60)+chr(106)+chr(115)+chr(62))} vs {s.count(chr(60)+chr(47)+chr(106)+chr(115)+chr(62))}）")
        # @js: 之后为空
        if re.search(r"@js:\s*$", head):
            add("warn", "empty_js", f"{path}: @js: 后没有代码")

    return {
        "index": idx,
        "name": src.get("bookSourceName"),
        "url": src.get("bookSourceUrl"),
        "type": src.get("bookSourceType", 0),
        "enabled": src.get("enabled"),
        "error_count": sum(1 for i in issues if i["severity"] == "error"),
        "warn_count": sum(1 for i in issues if i["severity"] == "warn"),
        "issues": issues,
    }


def load_sources(paths):
    out = []
    for p in paths:
        if not os.path.exists(p):
            raise FileNotFoundError(p)
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            out.extend(data)
        elif isinstance(data, dict):
            out.append(data)
        else:
            raise ValueError(f"{p} 既不是书源数组也不是单个书源对象")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs", nargs="+", required=True, help="书源 JSON 文件（数组或单对象）")
    ap.add_argument("--out", required=True, help="输出目录")
    ap.add_argument("--top", type=int, default=15, help="汇总打印的问题种类数")
    args = ap.parse_args()

    try:
        sources = load_sources(args.inputs)
    except Exception as e:
        print(f"INPUT_ERROR {e}", file=sys.stderr)
        traceback.print_exc()
        return 2

    results = [lint_one(s, i) for i, s in enumerate(sources)]
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "lint_result.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)

    kind_counter, source_counter = {}, {}
    total_err = total_warn = 0
    for r in results:
        total_err += r["error_count"]
        total_warn += r["warn_count"]
        for i in r["issues"]:
            kind_counter[(i["severity"], i["kind"])] = kind_counter.get((i["severity"], i["kind"]), 0) + 1
            if i["severity"] == "error":
                source_counter[r["name"]] = source_counter.get(r["name"], 0) + 1

    clean = sum(1 for r in results if r["error_count"] == 0)
    print(f"源数量={len(results)} 无error={clean} 有error={len(results)-clean} "
          f"error合计={total_err} warn合计={total_warn}")
    print("---- 问题种类排行 ----")
    for (sev, kind), c in sorted(kind_counter.items(), key=lambda x: -x[1])[: args.top]:
        print(f"  {sev:5s} {kind:22s} {c:5d}")
    print("---- error 最多的源 ----")
    for name, c in sorted(source_counter.items(), key=lambda x: -x[1])[:10]:
        print(f"  {c:3d}  {name}")
    print(f"RESULT sources={len(results)} clean={clean} errors={total_err} warns={total_warn} "
          f"out={os.path.join(args.out,'lint_result.json')}")
    return 0 if total_err == 0 else 1


if __name__ == "__main__":
    sys.exit(main())