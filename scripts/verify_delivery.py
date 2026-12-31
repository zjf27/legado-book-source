# -*- coding: utf-8 -*-
"""verify_delivery.py —— 书源交付目录的交付前验收（静态 + 可选真机一致性）。

用途：
    一批书源写完、准备好了要交付到「一源一文件」的目录时，逐条查新规范是否落实：
    文件名 = bookSourceName + .json / group 只写门类 / 注释首段是【来源】且段数完整 /
    「版权」二字只出现在免责豁免句。给了 --api 时再拉真机读回，逐字段比对是否与文件一致。

前置条件：
    Python 3.7+，只用标准库。真机比对需要在 Legado 里打开 Web 服务并做
    `adb forward tcp:1122 tcp:1122`（本机脚本路径见资产 README 第六节）。

用法：
    python verify_delivery.py --deliver-dir <交付目录>
    python verify_delivery.py --deliver-dir <交付目录> --api http://127.0.0.1:1122/getBookSources
    python verify_delivery.py --deliver-dir <交付目录> --author yourname --expect-count 3

自检：
    python verify_delivery.py --deliver-dir <交付目录> --expect-count 3
    期望末行 `[0] 全部通过`，退出码 0。故意把某源的【来源】改回【版权与来源】，
    期望 `[1]` 且报「标题不得用「版权」二字」。
"""
import argparse
import json
import os
import sys
import urllib.request

# 三源共同必备段。更新记录 / 站点说明可被「本次改动」「历史修复」替换，故不强制。
REQUIRED_SEGS = ("【来源】", "【本版信息】", "【使用教程】", "【已知限制】", "【免责声明】")
DELIMITERS = ("小说", "漫画", "听书", "其他")

fails = []


def ck(cond, msg):
    print(("  OK   " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


def check_static(deliver: str, author: str, expect_count: int):
    files = sorted(f for f in os.listdir(deliver) if f.endswith(".json"))
    print("=== 1. 交付目录 ===")
    print(f"  目录 = {deliver}　文件数 = {len(files)}")
    for f in files:
        print(f"    {f}  {os.path.getsize(os.path.join(deliver, f))} bytes")
    if expect_count is not None:
        ck(len(files) == expect_count, f"文件数 = {expect_count}")

    docs = {}
    for f in files:
        d = json.load(open(os.path.join(deliver, f), encoding="utf-8"))
        name = d["bookSourceName"]
        docs[d["bookSourceUrl"]] = (f, d)
        print(f"\n=== 2.{f} ===")
        ck(f == name + ".json", f"文件名 = bookSourceName+'.json' | {name}")

        grp = d.get("bookSourceGroup", "")
        ck(grp in DELIMITERS, f"group 只写门类 | {grp!r}")
        if author:
            ck(author not in grp, f"group 不含作者标识 {author}")
        ck("," not in grp, "group 为单值（多分组会生成多个 Tab）")

        cmt = d["bookSourceComment"]
        ck(cmt.startswith("【来源】"), "注释首行是【来源】")
        ck(cmt.count("【来源】") == 1, "【来源】只出现 1 次")
        ck("【版权" not in cmt and "版权与来源" not in cmt, "标题不得用「版权」二字")

        n = cmt.count("版权")
        ck(n == 2, f"「版权」正好 2 处（【来源】末句 + 【免责声明】）| 实际 {n}")
        bad = [ln for ln in cmt.split("\n")
               if "版权" in ln and not ("内容版权归原站" in ln and "请支持正版" in ln)]
        ck(not bad, f"「版权」句全部为免责豁免形状 | 非豁免 {len(bad)} 行")

        miss = [s for s in REQUIRED_SEGS if s not in cmt]
        ck(not miss, f"必备段齐全 | 缺 {miss}")
        segs = [ln for ln in cmt.split("\n") if ln.startswith("【") and ln.endswith("】")]
        ck(len(segs) == 7, f"段标题共 7 个 | 实际 {len(segs)}")
    return docs


def check_device(api: str, docs: dict):
    print("\n=== 3. 真机一致性 ===")
    try:
        raw = urllib.request.urlopen(api, timeout=10).read().decode("utf-8")
        dev = json.loads(raw)["data"]
    except Exception as e:
        print(f"[2] 读不到真机: {e}")
        return 2

    print(f"  真机条数 = {len(dev)}　交付文件数 = {len(docs)}")
    ck(len(dev) == len(docs), "条数一致")
    ck(set(x["bookSourceUrl"] for x in dev) == set(docs), "bookSourceUrl 集合一致")

    for x in dev:
        url = x["bookSourceUrl"]
        if url not in docs:
            ck(False, f"真机多出未交付的源 | {url}")
            continue
        fname, fd = docs[url]
        print(f"\n  -- {fname} --")
        for k in ("bookSourceName", "bookSourceGroup", "bookSourceComment"):
            ck(fd.get(k) == x.get(k), f"{k} 一致 | {str(fd.get(k))[:28]!r}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--deliver-dir", required=True, help="交付目录（一源一文件）")
    ap.add_argument("--api", default="", help="可选：Legado 的 getBookSources 接口 URL")
    ap.add_argument("--author", default="", help="可选：group 里不得出现的作者标识")
    ap.add_argument("--expect-count", type=int, default=None, help="可选：期望文件数")
    a = ap.parse_args()

    if not os.path.isdir(a.deliver_dir):
        print(f"[2] 交付目录不存在: {a.deliver_dir}")
        return 2
    try:
        docs = check_static(a.deliver_dir, a.author, a.expect_count)
    except Exception as e:
        print(f"[2] 读不到或结构异常: {e}")
        return 2

    if a.api:
        rc = check_device(a.api, docs)
        if rc != 0:
            return rc

    print()
    if fails:
        print(f"[1] 失败 {len(fails)} 项")
        return 1
    print("[0] 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
