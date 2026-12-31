# -*- coding: utf-8 -*-
"""规则串回放验证器（原型）：不导入客户端，直接在 HTTP 层跑一条书源的搜索规则，
验证「searchUrl 能不能拿到数据 + bookList/name/bookUrl 选择器能不能打中」。

用法： python verify_rule.py <书源.json> [书名]
"""
import io, json, re, sys, urllib.request, urllib.error, ssl
from urllib.parse import quote
from bs4 import BeautifulSoup

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

TEXT_KEYS = {"text", "ownText", "textNodes", "all"}
ATTR_KEYS = {"href", "src", "html"}


def strip_hash(u):
    """bookSourceUrl 末尾的 #xxx 是发现页配置，不是 URL 的一部分。"""
    i = u.find("#")
    return u[:i] if i >= 0 else u


def split_options(u):
    """拆出 URL 尾部 ,{...} 选项。返回 (url, options)。"""
    i = u.rfind(",{")
    if i < 0:
        return u, {}
    try:
        return u[:i], json.loads(u[i + 1:])
    except Exception:
        return u, {}


def build_request(src, key, page=1):
    base = strip_hash(src.get("bookSourceUrl", "")).rstrip("/")
    raw = (src.get("searchUrl") or "").strip()
    url, opts = split_options(raw)
    url = url.replace("{{key}}", quote(key)).replace("{{page}}", str(page))
    url = url.replace("{{baseUrl}}", base)
    # 剩余 {{...}} 是书源里的 JS 副作用块（如清 cookie），本工具不执行，只剥离并提示
    if re.search(r"\{\{[^}]*\}\}", url):
        print("注意：searchUrl 含 JS 副作用块，已剥离不执行（legado 会执行）")
        url = re.sub(r"\{\{[^}]*\}\}", "", url)
    url = url.strip()
    if not url.startswith("http"):
        url = base + (url if url.startswith("/") else "/" + url)
    headers = {"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"}
    raw_h = (src.get("header") or "").strip()
    if raw_h.startswith("{"):
        try:
            for k, v in json.loads(raw_h).items():
                headers[str(k)] = str(v)
        except Exception:
            pass
    body = None
    method = str(opts.get("method", "GET")).upper()
    if "body" in opts:
        body = str(opts["body"]).replace("{{key}}", key).replace("{{page}}", str(page))
        body = body.encode(opts.get("charset") or "utf-8")
    return url, method, headers, body, opts.get("charset")


def fetch(url, method, headers, body, charset):
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=15, context=CTX) as r:
        raw = r.read()
        if charset:
            return raw.decode(charset, errors="replace"), r.status
        try:
            return raw.decode("utf-8"), r.status
        except UnicodeDecodeError:
            return raw.decode("gbk", errors="replace"), r.status


def legado_to_css(rule):
    """把 @@ 简写转成 CSS 选择器，返回 (css, extract, index)。"""
    r = rule
    if r.startswith("@@"):
        r = r[2:]
    extract, index = None, None
    segs = [s for s in r.split("@") if s != ""]
    if segs and segs[-1] in TEXT_KEYS | ATTR_KEYS:
        extract = segs[-1]
        segs = segs[:-1]
    if segs:
        last = segs[-1]
        # 位置语法
        if last.endswith("]") and "[" in last:
            p = last.rfind("[")
            sel, pos = last[:p], last[p + 1:-1]
            segs[-1] = sel
            if "," in pos:
                index = [int(x) for x in pos.split(",")]
            elif ":" in pos:
                a, b, c = (pos.split(":") + ["", ""])[:3]
                index = slice(int(a) if a else None, int(b) if b else None,
                              int(c) if c else None)
            else:
                index = int(pos)
    css_parts = []
    for s in segs:
        s = s.lstrip("-") if s.startswith("-") else s
        m = re.match(r"^([A-Za-z0-9_]+)\.(-?\d+)$", s)
        if m:  # 简写里的 tag.N / tag.-N 表示索引
            css_parts.append(m.group(1))
            index = int(m.group(2))
            continue
        if s.startswith("class."):
            css_parts.append("." + s[6:])
        elif s.startswith("tag."):
            css_parts.append(s[4:])
        elif s.startswith("id."):
            css_parts.append("#" + s[3:])
        else:
            css_parts.append(s)
    return " ".join(css_parts), extract, index, rule.startswith("-")


def pick(nodes, index):
    if not isinstance(nodes, list):
        nodes = [nodes]
    if index is None:
        return nodes
    if isinstance(index, slice):
        return nodes[index]
    if isinstance(index, int):
        try:
            return [nodes[index]]
        except IndexError:
            return []
    return [nodes[i] for i in index if -len(nodes) <= i < len(nodes)]


def text_of(node, extract):
    if extract is None:
        return node
    if extract in ("text", "all"):
        return node.get_text(strip=True)
    if extract == "ownText":
        return node.get_text()
    if extract == "html":
        return str(node)
    return node.get(extract, "")


def eval_html(scope, rule):
    css, extract, index, reverse = legado_to_css(rule)
    nodes = scope.select(css) if css else [scope]
    nodes = pick(nodes, index)
    if reverse:
        nodes = list(reversed(nodes))
    return [text_of(n, extract) for n in nodes]


def eval_json(data, rule):
    """极简 JSONPath：支持 $.a.b、$.a[*]、$.a[0]。"""
    r = rule
    for pre in ("@Json:",):
        if r.startswith(pre):
            r = r[len(pre):]
    if r.startswith("$"):
        r = r[1:]
    cur = [data]
    for part in [p for p in r.split(".") if p]:
        nxt = []
        if part.endswith("[*]"):
            name = part[:-3]
            for c in cur:
                v = c.get(name) if isinstance(c, dict) else None
                if isinstance(v, list):
                    nxt.extend(v)
        elif "[" in part and part.endswith("]"):
            name, idx = part[:-1].split("[")
            idx = int(idx)
            for c in cur:
                v = c.get(name) if isinstance(c, dict) else None
                if isinstance(v, list) and -len(v) <= idx < len(v):
                    nxt.append(v[idx])
        else:
            for c in cur:
                if isinstance(c, dict) and part in c:
                    nxt.append(c[part])
        cur = nxt
    out = []
    for c in cur:
        if isinstance(c, str):
            out.append(c)
        elif isinstance(c, (int, float)):
            out.append(str(c))
    return out


def apply(scope, rule, is_json=False):
    """支持 ## 正则替换；含 JS 的规则本工具不执行，返回空并说明。"""
    if not rule:
        return []
    rule = rule.strip()
    # 形如 {{@@a.0@href}}##正则##替换：模板里是规则，模板外是替换
    if rule.startswith("{{") and "}}" in rule:
        j = rule.index("}}")
        inner, rest = rule[2:j], rule[j + 2:]
        vals = apply(scope, inner, is_json)
        if rest.startswith("##"):
            parts = rest.split("##")
            i = 1
            while i < len(parts):
                pat = parts[i]
                rep = parts[i + 1] if i + 1 < len(parts) else ""
                try:
                    vals = [re.sub(pat, rep, v) if isinstance(v, str) else v for v in vals]
                except re.error:
                    pass
                i += 2
        return vals
    parts = rule.split("##")
    base = parts[0].strip()
    if not base:
        return []
    if base.startswith("@js:") or "<js>" in base or base.startswith("{{"):
        return []
    if is_json or base.startswith("@Json:") or base.startswith("$"):
        vals = eval_json(scope, base)
    else:
        vals = eval_html(scope, base)
    i = 1
    while i < len(parts):
        pat = parts[i]
        rep = parts[i + 1] if i + 1 < len(parts) else ""
        try:
            vals = [re.sub(pat, rep, v) if isinstance(v, str) else v for v in vals]
        except re.error:
            pass
        i += 2
    return vals


def selftest():
    """不联网的自检：证明规则引擎本身能按 legado 语义取值。"""
    html = ('<div class="list"><div class="item"><a href="/book/1">书名A</a>'
            '<p class="au">作者A</p><span>1</span><span>2</span><span>3</span></div>'
            '<div class="item"><a href="/book/2">书名B</a>'
            '<p class="au">作者B</p></div></div>')
    soup = BeautifulSoup(html, "lxml")
    items = apply(soup, "@@class.list@class.item", False)
    assert len(items) == 2, "bookList 应命中 2 个，实际 %d" % len(items)
    name = apply(items[0], "a@text", False)
    assert name == ["书名A"], "name 取值错误：%r" % (name,)
    href = apply(items[0], "a@href", False)
    assert href == ["/book/1"], "href 取值错误：%r" % (href,)
    au = apply(items[0], "p.au@text", False)
    assert au == ["作者A"], "作者取值错误：%r" % (au,)
    idx = apply(items[0], "span.1@text", False)
    assert idx == ["2"], "tag.N 索引错误：%r" % (idx,)
    last = apply(items[0], "span[-1]@text", False)
    assert last == ["3"], "位置语法 [-1] 错误：%r" % (last,)
    rep = apply(items[0], "a@href##/book/##http://x/", False)
    assert rep == ["http://x/1"], "## 替换错误：%r" % (rep,)
    print("SELFTEST OK：bookList/name/href/tag.N/[-1]/## 六项全部通过")
    sys.exit(0)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        selftest()
    if len(sys.argv) < 2:
        print("用法: python verify_rule.py <书源.json> [书名] | --selftest")
        sys.exit(2)
    srcs = json.load(io.open(sys.argv[1], encoding="utf-8"))
    src = srcs[0] if isinstance(srcs, list) else srcs
    key = sys.argv[2] if len(sys.argv) > 2 else "剑来"
    print("源：%s  类型：%s" % (src.get("bookSourceName"), src.get("bookSourceType")))
    try:
        url, method, headers, body, charset = build_request(src, key)
    except Exception as e:
        print("构造请求失败：%s" % e)
        sys.exit(2)
    print("请求：%s %s  (charset=%s)" % (method, url, charset))
    try:
        text, status = fetch(url, method, headers, body, charset)
    except Exception as e:
        print("请求失败：%s: %s" % (type(e).__name__, e))
        sys.exit(1)
    print("响应：HTTP %s, %d 字符" % (status, len(text)))
    is_json = text.lstrip().startswith(("{", "["))
    print("内容形态：%s" % ("JSON" if is_json else "HTML"))
    scope = json.loads(text) if is_json else BeautifulSoup(text, "lxml")
    rule_search = src.get("ruleSearch") or {}
    bl = rule_search.get("bookList")
    if not bl:
        print("没有 ruleSearch.bookList，无法取列表")
        sys.exit(1)
    items = apply(scope, bl, is_json)
    print("bookList 命中：%d 个元素" % len(items))
    if not items:
        print("=> 列表为空：searchUrl 或 bookList 选择器有问题")
        sys.exit(1)
    for i, it in enumerate(items[:5]):
        if is_json:
            name = apply(it, rule_search.get("name", ""), True)
            burl = apply(it, rule_search.get("bookUrl", ""), True)
            author = apply(it, rule_search.get("author", ""), True)
        else:
            name = apply(it, rule_search.get("name", ""), False)
            burl = apply(it, rule_search.get("bookUrl", ""), False)
            author = apply(it, rule_search.get("author", ""), False)
        print("  %d) 名称=%s | 作者=%s | 链接=%s" % (
            i + 1, name[0] if name else "(空)", author[0] if author else "(空)",
            burl[0] if burl else "(空)"))


main()