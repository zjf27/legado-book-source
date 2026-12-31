# -*- coding: utf-8 -*-
"""lint_sources.py 变异实验：证明校验器真能抓住它宣称能抓的缺陷，且不误报干净源。

做法：取一条基准书源的深拷贝（先断言基准 0 error），再逐条注入单个缺陷，
断言期望的 issue kind 与 severity 都出现。任何一条断言失败则退出码 1。

用法：
    python mutation_test.py                   # 基准来自同目录 sample_qidian.json
    python mutation_test.py --corpus xxx.json # 基准从指定语料 JSON 里挑（数组或单对象）

退出码：0 = 全部变异都被抓住；1 = 有变异没被抓住（校验器失效）；2 = 基准源本身有问题/读不到。
"""
import argparse
import copy
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lint_sources as L  # noqa: E402

# 同目录、随库走的样本源；priority 靠前优先
LOCAL_SAMPLES = ("sample_qidian.json", "recipe1_example.json")


def _iter_sources(obj):
    if isinstance(obj, list):
        for x in obj:
            yield x
    elif isinstance(obj, dict):
        yield obj


def load_candidates(corpus):
    """产出候选基准源：先本地样本，再（可选）外部语料。"""
    for fn in LOCAL_SAMPLES:
        p = os.path.join(HERE, fn)
        if not os.path.exists(p):
            continue
        with io.open(p, encoding="utf-8") as f:
            for s in _iter_sources(json.load(f)):
                yield "%s" % fn, s
    if corpus:
        p = os.path.abspath(corpus)
        if not os.path.exists(p):
            raise SystemExit(2)
        with io.open(p, encoding="utf-8") as f:
            for i, s in enumerate(_iter_sources(json.load(f))):
                yield "%s#%d" % (os.path.basename(p), i), s


def _is_usable(s):
    return (
        isinstance(s, dict)
        and s.get("ruleSearch", {}).get("bookList")
        and s.get("ruleBookInfo", {}).get("intro")
        and s.get("ruleToc", {}).get("chapterList")
        and s.get("ruleContent", {}).get("content")
        and not L.lint_one(s, 0)["error_count"]
    )


def pick_base(corpus):
    for tag, s in load_candidates(corpus):
        if _is_usable(s):
            return tag, copy.deepcopy(s)
    return None, None


def kinds(src, idx=0):
    return [i["kind"] for i in L.lint_one(src, idx)["issues"]]


def sev_of(src, kind, idx=0):
    return [i["severity"] for i in L.lint_one(src, idx)["issues"] if i["kind"] == kind]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default=None, help="可选：额外语料 JSON（数组或单对象）")
    args = ap.parse_args()

    tag, base = pick_base(args.corpus)
    if base is None:
        print("FAIL: 找不到可作为基准的干净源（同目录样本均不可用）")
        return 2
    b0 = L.lint_one(base, 0)
    if b0["error_count"]:
        print("FAIL: 基准源本身有 error:", b0["issues"])
        return 2
    print("基准源: %s (%s) | error = %d | warn = %d"
          % (base.get("bookSourceName"), tag, b0["error_count"], b0["warn_count"]))

    cases = []

    def case(name, mutate, expect_kind, expect_sev=None):
        cases.append((name, mutate, expect_kind, expect_sev))

    # ---- 1) 顶层未知字段 ----
    case("注入未知顶层字段 hasMoreRule",
         lambda s: s.__setitem__("hasMoreRule", "x"),
         "unknown_source_field", "error")

    # ---- 2) 规则组未知字段 ----
    case("注入 ruleContent 未知字段 contentBatchX",
         lambda s: s["ruleContent"].__setitem__("contentBatchX", "1"),
         "unknown_rule_field", "error")

    # ---- 3) 未知 java API（两分支源码都没有） ----
    case("在 ruleContent.content 注入 java.deviceID",
         lambda s: s["ruleContent"].__setitem__("content", "@js:java.deviceID();result"),
         "unknown_java_api", "error")

    # ---- 4) 官方独有 API（MD3 已删）应为 warn 而非 error ----
    case("在 ruleContent.content 注入 java.showBrowser",
         lambda s: s["ruleContent"].__setitem__("content", "@js:java.showBrowser('u');result"),
         "official_only_api", "warn")

    # ---- 5) 登录上下文 API 用在规则上下文，应为 info ----
    case("在 ruleContent.content 注入 java.reLoginView",
         lambda s: s["ruleContent"].__setitem__("content", "@js:java.reLoginView();result"),
         "only_login_or_rss_context", "info")

    # ---- 6) 模板未闭合 ----
    case("searchUrl 尾加未闭合 {{",
         lambda s: s.__setitem__("searchUrl", (s.get("searchUrl") or "http://x/") + "?k={{key"),
         "template", "error")

    # ---- 7) <js> 未闭合（非注释字段要报） ----
    case("ruleToc.chapterList 注入未闭合 <js>",
         lambda s: s["ruleToc"].__setitem__("chapterList", "<js>var a=1;return a;"),
         "js_tag", "error")

    # ---- 8) @css: 必须是 info 而不是 error（曾误杀 495 条真实源） ----
    case("ruleBookInfo.intro 用 @css: 应为 info",
         lambda s: s["ruleBookInfo"].__setitem__("intro", "@css:.intro@text"),
         "nonstandard_syntax", "info")

    # ---- 9) 空 @js: ----
    case("ruleSearch.name 写空 @js:",
         lambda s: s["ruleSearch"].__setitem__("name", "@js:"),
         "empty_js", "warn")

    # ---- 10) header 非 JSON 非 JS ----
    case("header 写裸文本",
         lambda s: s.__setitem__("header", "User-Agent: Mozilla/5.0"),
         "header", "warn")

    # ---- 11) 搜索缺 bookList ----
    case("保留 searchUrl 但清空 bookList",
         lambda s: s["ruleSearch"].__setitem__("bookList", ""),
         "no_search_list", "error")

    # ---- 12~16) 3.26.30 复核新增的检查（首页模块 / 相关推荐 / 段评气泡） ----
    case("homepageModules 里 type 写 filter",
         lambda s: s.__setitem__("homepageModules", json.dumps(
             [{"key": "top", "type": "filter", "title": "分类"}], ensure_ascii=False)),
         "homepage_modules", "error")

    case("homepageModules 里写 kindTitle",
         lambda s: s.__setitem__("homepageModules", json.dumps(
             [{"key": "top", "type": "card", "title": "推荐", "kindTitle": "都市"}], ensure_ascii=False)),
         "homepage_modules", "warn")

    case("ruleBookInfo.relatedBooks 项缺 url",
         lambda s: s["ruleBookInfo"].__setitem__("relatedBooks", json.dumps(
             [{"title": "只有标题"}], ensure_ascii=False)),
         "related_books", "error")

    case("ruleContent.content 里 dp: 不是数字",
         lambda s: s["ruleContent"].__setitem__("content", s["ruleContent"]["content"] + '<img src="dp:abc">'),
         "bubble", "warn")

    case("ruleContent.content 注入合法 dp:12 气泡（只报版本 info）",
         lambda s: s["ruleContent"].__setitem__("content", s["ruleContent"]["content"] + '<img src="dp:12">'),
         "bubble", "info")

    case("ruleReview 写官方独有的 enabled",
         lambda s: s.__setitem__("ruleReview", {"reviewUrl": "http://x/r", "enabled": True}),
         "review_field_official_only", "warn")

    # 反例：注释里提到 <js> 不该报
    # ---- 22) 单引号/裸键 JSON：Legado 宽松 Gson 可解析，只能 info ----
    case("searchUrl 选项用单引号 JSON（宽松可解析）应为 info",
         lambda s: s.__setitem__("searchUrl", (s.get("bookSourceUrl") or "http://x") + "/search,{'method':'POST','body':'a=1'}"),
         "url_option", "info")

    case("header 用单引号 JSON 应为 info",
         lambda s: s.__setitem__("header", "{'User-Agent':'Mozilla/5.0'}"),
         "header", "info")

    # ---- 23) 历史字段：真实语料 66% 带 enabledReview，只能 info ----
    case("enabledReview 历史字段应为 info",
         lambda s: s.__setitem__("enabledReview", True),
         "legacy_field", "info")

    case("真坏 URL 选项 {method:} 仍应为 warn",
         lambda s: s.__setitem__("searchUrl", (s.get("bookSourceUrl") or "http://x") + "/s,{method:}"),
         "url_option", "warn")

    def neg_comment(s):
        s["bookSourceComment"] = "用 <js> 解码后转纯文本"

    # 反例：<js> 开在前 MAX_STR 字符内、闭合在其外，整串配平，不该报。
    # 这条对应真实语料里 41 条假报警的成因（长 exploreUrl / 长 jsLib）。
    # 必须让开标签落在截断点内、闭标签落在截断点外，才能区分「整串判定」与「截断串判定」；
    # 若校验器误退回按前 MAX_STR 字符判定，这里就会假报，从而被元测试抓住。
    LONG_BODY = "<js>var pad = '" + ("x" * 4200) + "';\nreturn pad;</js>"

    def neg_long(s):
        s["ruleToc"]["chapterList"] = LONG_BODY

    def neg_home_ok(s):
        s["homepageModules"] = json.dumps([{"key": "top", "type": "card", "title": "推荐"}],
                                         ensure_ascii=False)

    def neg_dp_js(s):
        s["ruleContent"]["content"] = '@js:"<img src=\"dp:"+n+"\">";result'

    def neg_rule_brace(s):
        s["ruleExplore"]["kind"] = "{{$.new_tag[*].tab}}"

    failed = 0
    for name, mutate, expect_kind, expect_sev in cases:
        s = copy.deepcopy(base)
        mutate(s)
        ks = kinds(s)
        ok = expect_kind in ks
        sevs = sev_of(s, expect_kind)
        if ok and expect_sev is not None:
            ok = expect_sev in sevs
        print(("  OK   " if ok else "  FAIL ") + name
              + " -> 期望 " + expect_kind + (("/" + expect_sev) if expect_sev else "")
              + "，实际命中 " + repr(sevs))
        if not ok:
            failed += 1

    negs = (
        ("bookSourceComment 里提 <js> 不该报 js_tag", neg_comment, "js_tag"),
        ("超长串里 <js> 开在 4000 内、闭合在 4000 外，不该报 js_tag", neg_long, "js_tag"),
        ("合法 homepageModules（card 无 kindTitle/layoutConfig）不该有 error", neg_home_ok, "homepage_modules"),
        ("@js: 里拼 \"dp:\" 不该报 bubble", neg_dp_js, "bubble"),
        ("规则串 {{...}} 在非 URL 字段里不该报 url_option", neg_rule_brace, "url_option"),
    )
    for neg_name, neg, bad in negs:
        s = copy.deepcopy(base)
        neg(s)
        neg_ok = bad not in kinds(s)
        print(("  OK   " if neg_ok else "  FAIL ") + neg_name)
        if not neg_ok:
            failed += 1

    # 反例：基准源只改注释后仍应 0 error
    s = copy.deepcopy(base)
    s["bookSourceComment"] = "变异实验用副本"
    clean_ok = L.lint_one(s, 0)["error_count"] == 0
    print(("  OK   " if clean_ok else "  FAIL ") + "干净副本仍 0 error")
    if not clean_ok:
        failed += 1

    total = len(cases) + len(negs) + 1
    print("")
    if failed:
        print("RESULT fail=%d/%d" % (failed, total))
        return 1
    print("RESULT fail=0/%d" % total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
