# -*- coding: utf-8 -*-
"""证明「变异实验本身有效」：把校验器的判定逻辑逐一改坏，mutation_test.py 必须失败。

如果改坏校验器后变异实验仍然全过，说明变异实验测的是空气。
做法：把资产目录整体复制到临时目录，逐条注入「让校验器失效」的补丁，
在副本目录里跑 mutation_test.py，断言退出码非 0。

退出码：0 = 每个坏补丁都被变异实验抓住（测试有效）；1 = 有坏补丁没被抓（测试无效）；2 = 原版就不通过。
"""
import io
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MUTATION = os.path.join(HERE, "mutation_test.py")

# (说明, 原文, 替换成) —— 每条都让某类检查彻底失效
SABOTAGE = [
    (
        "让 unknown_source_field 永不触发",
        '            add("error", "unknown_source_field"',
        '            pass  # add("error", "unknown_source_field"',
    ),
    (
        "让 java.* 白名单永不判错（把未知 API 也当合法）",
        "            add(\"error\", \"unknown_java_api\",",
        "            pass  # add(\"error\", \"unknown_java_api\",",
    ),
    (
        "让 official_only_api 与 unknown_java_api 混为一谈（降级成 info，边界失效）",
        'add("warn", "official_only_api",',
        'add("info", "unknown_java_api",',
    ),
    (
        "让 js_tag 检查退回按截断串判定（复现 41 条假报警）",
        'if path != "bookSourceComment" and s.count("<js>") != s.count("</js>"):',
        'if path != "bookSourceComment" and head.count("<js>") != head.count("</js>"):',
    ),
    (
        "让 @css: 退回 error（复现 495 条误杀）",
        '    "@css:": ("info", "@CSS: 合法（解析器第一优先级分支），但社区仅 1.2% 使用；"',
        '    "@css:": ("error", "@CSS: 合法（解析器第一优先级分支），但社区仅 1.2% 使用；"',
    ),
]


def copy_assets(dst):
    """只复制校验器必需的随库文件，不复制 __pycache__。"""
    shutil.copytree(
        HERE,
        dst,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.log", "lint_out*"),
    )
    return dst


def run_mutation(asset_dir):
    p = subprocess.run(
        [sys.executable, os.path.join(asset_dir, "mutation_test.py")],
        cwd=asset_dir,
        capture_output=True,
        timeout=180,
    )
    out = (p.stdout or b"").decode("utf-8", "replace") + (p.stderr or b"").decode("utf-8", "replace")
    return p.returncode, out


def main():
    # 先确认原版全过，否则后续 sabotage 无意义
    tmp0 = tempfile.mkdtemp(prefix="lintok_")
    ok_dir = copy_assets(os.path.join(tmp0, "assets"))
    rc, out = run_mutation(ok_dir)
    tail = out.strip().splitlines()[-1] if out.strip() else ""
    print("原版: exit=%d %s" % (rc, tail))
    if rc != 0:
        print("FAIL: 原版就不通过，后续 sabotage 无意义")
        return 2

    bad = 0
    for i, (desc, old, new) in enumerate(SABOTAGE, 1):
        tmp = tempfile.mkdtemp(prefix="lintbad_")
        d = copy_assets(os.path.join(tmp, "assets"))
        p = os.path.join(d, "lint_sources.py")
        s = io.open(p, encoding="utf-8").read()
        if old not in s:
            print("  SKIP %s（原文未命中，补丁写错）" % desc)
            bad += 1
            shutil.rmtree(tmp, ignore_errors=True)
            continue
        io.open(p, "w", encoding="utf-8", newline="\n").write(s.replace(old, new, 1))
        rc, out = run_mutation(d)
        caught = rc != 0
        print(("  OK   " if caught else "  FAIL ") + "坏补丁%d %s -> mutation_test exit=%d（期望非0）" % (i, desc, rc))
        if not caught:
            bad += 1
            print("        输出尾部:", out.strip().splitlines()[-3:])
        shutil.rmtree(tmp, ignore_errors=True)

    shutil.rmtree(tmp0, ignore_errors=True)

    print("")
    if bad:
        print("RESULT 未被抓住的坏补丁 = %d/%d —— 变异实验有效性不足" % (bad, len(SABOTAGE)))
        return 1
    print("RESULT 全部 %d 个坏补丁都被变异实验抓住" % len(SABOTAGE))
    return 0


if __name__ == "__main__":
    sys.exit(main())
