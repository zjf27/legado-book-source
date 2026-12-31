# -*- coding: utf-8 -*-
"""语料基线复算：按 (bookSourceUrl, bookSourceName) 去重后跑静态校验，输出可比的基线条数。

用途与触发条件
    改了校验器判定规则后，重算「多少源有 error / warn / info」这个基线，
    防止「修误杀」被悄悄做成「放宽标准」。README 里记录的历史基线应与本脚本输出一致。

前置条件
    与 lint_sources.py 同目录；Python 3.8+；语料文件是书源 JSON 数组。

使用方式
    python bench_corpus.py --inputs ny1.json ny2.json shuyuan_user.json
    python bench_corpus.py --inputs "D:/语料/*.json" --out 基线.json

自检命令
    python bench_corpus.py --inputs recipe1_example.json ; echo "exit=$?"
    单条干净样本应输出「有 error 的源: 0/1 = 0.0%」并 exit=0；
    语料读不到或为空则 exit=2。

退出码：0 = 正常算出基线（不代表语料干净）；2 = 读不到语料 / 无有效源。
"""
import argparse
import glob
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lint_sources as L  # noqa: E402


def collect(patterns, skip_dupes):
    """读出所有源；skip_dupes=True 时按 (url,name) 去重。返回 (原始数, 源列表)。"""
    raw = 0
    seen = set()
    out = []
    for pat in patterns:
        for path in sorted(glob.glob(pat)):
            if not os.path.isfile(path):
                continue
            with io.open(path, encoding="utf-8") as f:
                data = json.load(f)
            arr = data if isinstance(data, list) else [data]
            for s in arr:
                if not isinstance(s, dict):
                    continue
                raw += 1
                if skip_dupes:
                    key = (
                        str(s.get("bookSourceUrl", "")).strip(),
                        str(s.get("bookSourceName", "")).strip(),
                    )
                    if key in seen:
                        continue
                    seen.add(key)
                out.append(s)
    return raw, out


def main():
    ap = argparse.ArgumentParser(description="语料基线复算")
    ap.add_argument("--inputs", nargs="+", required=True, help="语料 JSON 路径或 glob")
    ap.add_argument("--keep-dupes", action="store_true", help="不去重（默认去重）")
    ap.add_argument("--out", default=None, help="可选：结果落盘 JSON")
    ap.add_argument("--top", type=int, default=20, help="kind 排行显示条数")
    args = ap.parse_args()

    raw, items = collect(args.inputs, skip_dupes=not args.keep_dupes)
    if not items:
        print("ERROR: 没有读到任何书源，检查 --inputs 路径")
        return 2

    err_src = 0
    sev = {"error": 0, "warn": 0, "info": 0}
    kinds = {}
    err_samples = {}
    for i, s in enumerate(items):
        r = L.lint_one(s, i)
        if r["error_count"]:
            err_src += 1
        for issue in r["issues"]:
            sev[issue["severity"]] = sev.get(issue["severity"], 0) + 1
            kinds[issue["kind"]] = kinds.get(issue["kind"], 0) + 1
            if issue["severity"] == "error":
                err_samples.setdefault(issue["kind"], []).append(
                    "%s :: %s: %s" % (s.get("bookSourceName", "?"), issue.get("path", ""), issue.get("message", ""))
                )

    pct = 100.0 * err_src / len(items)
    print("原始 %d 条 → %s %d 条" % (raw, "未去重" if args.keep_dupes else "去重", len(items)))
    print("有 error 的源: %d/%d = %.1f%%" % (err_src, len(items), pct))
    print("severity:", sev)
    print("kind 排行:")
    for k, v in sorted(kinds.items(), key=lambda x: -x[1])[: args.top]:
        print("  %-28s %d" % (k, v))

    if err_samples:
        print("\n=== error 类样例 ===")
        for k, v in sorted(err_samples.items()):
            print("[%s]" % k)
            for line in v[:3]:
                print("   " + line)

    if args.out:
        with io.open(args.out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(
                {
                    "raw": raw,
                    "dedup": not args.keep_dupes,
                    "total": len(items),
                    "error_sources": err_src,
                    "error_ratio": round(pct, 2),
                    "severity": sev,
                    "kinds": kinds,
                },
                f,
                ensure_ascii=False,
                indent=2,
            )
        print("\n已落盘: %s" % args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
