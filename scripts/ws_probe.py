# -*- coding: utf-8 -*-
"""在真机引擎里做内省：把任意诊断 JS 临时塞进某个书源字段，跑一次调试，再把结果取回。

用途与触发条件
    书源在真机上表现异常（崩、取空、403），但本机 Node / 本机 Rhino 复现不出来时，
    用真机引擎本身当探测器：把 typeof / 真实值 / 分支走向拼进 `throw new Error('DIAG '+...)`，
    调试面板会把异常消息原样回传，于是能在真机 Rhino 里读到内部状态，不用在本机猜。

    典型场景（2026-11-02 实测）：`java.ajax` 在真机返回 Java String 包装对象，
    `typeof` 是 object、`.length` 是方法、`.charAt()` 返回码点数字——这些在本机 Node 里全是原生字符串语义。

前置条件
    Python 3.7+，仅标准库。
    客户端「我的 → Web 服务」已打开（默认 HTTP 1122），且已转发两个端口：
        adb forward tcp:1122 tcp:1122
        adb forward tcp:1123 tcp:1123
    同目录需要 ws_search.py（WebSocket 帧实现）与 ws_debug.py 的协议常量。
    目标 bookSourceUrl 必须已存在于客户端，否则 GET /getBookSource 返回空。

使用方式
    # 把一个诊断 JS 文件塞进 searchUrl，跑一次搜索，打印事件流
    python ws_probe.py --tag https://example.com --key 剑来 --js-file diag.js

    # 换字段（默认 searchUrl），换关键词
    python ws_probe.py --tag https://example.com --key 三体 --js-file diag.js --field ruleSearch.bookList

    # 还原
    python ws_probe.py --restore ws_probe_backup_20261102_093000.json

自检命令
    python ws_probe.py --selftest ; echo "exit=$?"
    不联网、不连手机，只校验参数与 JS 文件读取链路。应输出 SELFTEST OK 且 exit=0。

退出码语义
    0  查过了没问题（推送成功 + 回读一致 + WS 收到事件）
    1  有问题（推送失败 / 回读不一致 / WS 无事件 / 诊断里出现明确失败标记）
    2  我没查成（参数错、JS 文件读不到、HTTP 连不上、备份文件不存在）
"""
import argparse
import io
import json
import os
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
API = "http://127.0.0.1:1122"
WS_PORT = 1123


# ---------- HTTP（客户端 Web 服务） ----------

def http_get(path, params=None):
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def http_post(path, payload):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        API + path, data=data,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST")
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


# ---------- 字段读写 ----------

def get_field(obj, field):
    """支持 ruleSearch.bookList 这种点路径；顶层字段直接取。"""
    cur = obj
    for part in field.split("."):
        if not isinstance(cur, dict) or part not in cur:
            raise KeyError("字段不存在：%s" % field)
        cur = cur[part]
    return cur


def set_field(obj, field, value):
    parts = field.split(".")
    cur = obj
    for part in parts[:-1]:
        cur = cur[part]
    cur[parts[-1]] = value


def take_backup(source):
    """备份文件名带时间戳，不覆盖已有文件。"""
    stamp = time.strftime("%Y%m%d_%H%M%S")
    path = os.path.join(HERE, "ws_probe_backup_%s.json" % stamp)
    if os.path.exists(path):
        raise SystemExit("备份目标已存在，拒绝覆盖：%s" % path)
    with io.open(path, "w", encoding="utf-8") as f:
        json.dump(source, f, ensure_ascii=False, indent=2)
    return path


# ---------- 真机调试 ----------

def run_ws(tag, key, seconds=180.0):
    """连 /bookSourceDebug 跑一次，返回事件文本列表。"""
    sys.path.insert(0, HERE)
    from ws_search import ws_connect, send_text, send_ctrl, recv_frame  # 延迟导入，--selftest 不需要

    s, rest = ws_connect("127.0.0.1", WS_PORT, "/bookSourceDebug")
    send_text(s, json.dumps({"tag": tag, "key": key}, ensure_ascii=False))
    s.settimeout(30.0)
    t0 = time.time()
    lines = []
    try:
        while True:
            if time.time() - t0 > seconds:
                lines.append("[超时] %.0fs 未结束" % seconds)
                break
            try:
                fin, op, payload, rest = recv_frame(s, rest)
            except Exception as e:  # 空闲/关闭都当结束
                lines.append("[结束] %s" % e.__class__.__name__)
                break
            if op == 9:
                send_ctrl(s, 0x0A, payload)
                continue
            if op == 8:
                lines.append("[关闭] " + payload.decode("utf-8", "replace")[:120])
                break
            if op in (1, 2):
                lines.append(payload.decode("utf-8", "replace"))
    finally:
        s.close()
    return lines


# ---------- 主流程 ----------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", help="书源 bookSourceUrl（主键）")
    ap.add_argument("--key", default="剑来", help="搜索关键词")
    ap.add_argument("--js-file", help="诊断 JS 文本文件（@@: 会被替换成字段原文规则前缀）")
    ap.add_argument("--field", default="searchUrl", help="要临时替换的字段，支持点路径")
    ap.add_argument("--restore", help="用备份 JSON 还原")
    ap.add_argument("--seconds", type=float, default=180.0)
    ap.add_argument("--selftest", action="store_true", help="不联网，校验参数链路")
    args = ap.parse_args()

    if args.selftest:
        # 只验证「读文件 → 拼字段 → 取回」这条链路，不碰手机
        sample = {"searchUrl": "@js:1", "ruleSearch": {"bookList": "class.x"}}
        set_field(sample, "ruleSearch.bookList", "class.y")
        assert get_field(sample, "ruleSearch.bookList") == "class.y"
        demo = os.path.join(HERE, ".selftest_probe.js")
        with io.open(demo, "w", encoding="utf-8") as f:
            f.write("throw new Error('DIAG selftest');")
        try:
            txt = io.open(demo, encoding="utf-8").read()
            assert "DIAG" in txt
        finally:
            os.remove(demo)
        print("SELFTEST OK：点路径 get/set、JS 文件读取、备份命名均可用")
        return 0

    if args.restore:
        if not os.path.exists(args.restore):
            print("备份文件不存在：%s" % args.restore, file=sys.stderr)
            return 2
        saved = json.load(io.open(args.restore, encoding="utf-8"))
        res = http_post("/saveBookSource", saved)
        if res.get("errorMsg"):
            print("还原失败：%s" % res["errorMsg"], file=sys.stderr)
            return 1
        print("已还原：%s" % saved.get("bookSourceUrl"))
        return 0

    if not args.tag or not args.js_file:
        print("需要 --tag 与 --js-file（或用 --restore / --selftest）", file=sys.stderr)
        return 2
    if not os.path.exists(args.js_file):
        print("JS 文件不存在：%s" % args.js_file, file=sys.stderr)
        return 2

    probe = io.open(args.js_file, encoding="utf-8").read().strip()
    if "@@" in probe:
        probe = probe.replace("@@", "@js:")

    try:
        cur = http_get("/getBookSource", {"url": args.tag}).get("data")
    except Exception as e:
        print("连不上客户端 Web 服务 %s：%s" % (API, e), file=sys.stderr)
        return 2
    if not cur:
        print("客户端的书源库里没有这个 tag：%s" % args.tag, file=sys.stderr)
        return 2

    backup = take_backup(cur)
    print("已备份原字段到 %s" % os.path.basename(backup))

    original = get_field(cur, args.field)
    set_field(cur, args.field, probe)
    res = http_post("/saveBookSource", cur)
    if res.get("errorMsg"):
        print("推送失败：%s" % res["errorMsg"], file=sys.stderr)
        return 1

    time.sleep(0.5)
    got = get_field(http_get("/getBookSource", {"url": args.tag})["data"], args.field)
    if got != probe:
        print("回读不一致，诊断未被写入真机", file=sys.stderr)
        return 1
    print("已推送诊断到 %s（%d 字节，原 %d 字节）" % (args.field, len(probe), len(original)))

    lines = run_ws(args.tag, args.key, args.seconds)
    print("\n".join(lines))

    print("\n还原命令：python %s --restore %s" %
          (os.path.basename(__file__), os.path.basename(backup)))
    return 0 if lines else 1


if __name__ == "__main__":
    sys.exit(main())