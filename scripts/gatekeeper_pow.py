# -*- coding: utf-8 -*-
"""gatekeeper_pow.py —— 通过 Gatekeeper 工作量证明（PoW）挑战墙，并给出可复用的算法参数。

适用站点：响应 403 且 body 形如
    {"challenge_url":"/__gatekeeper_challenge/start?return=%2F","error":"challenge_required"}
挑战页内联脚本形如
    g.start({challengeId:"<64hex>", ticket:"<base64>", verifyUrl:"/__gatekeeper_challenge/verify",
             workerUrl:"...", difficultyBits:16, lifeMs:180000, computeMs:120000, submitMs:15000})
算法：sha256("gatekeeper-pow-v1:" + challengeId + ":" + nonce) 的前导零比特数 >= difficultyBits，
      nonce 是十进制字符串，从 0 递增。difficultyBits 会浮动（实测 12 与 16），必须按返回值算。

用途
1) 站点侦察：确认某站是不是这套墙、难度多少、过墙后能不能拿到内容；
2) 算法对照：书源里那段 JS 的 PoW 实现写错时，用本脚本给出「正确答案」比对；
3) 拿到 clearance cookie 供 curl / 回放脚本复用（`--dump-cookie`）。

用法
    python gatekeeper_pow.py https://cn.cnbzmg.com
    python gatekeeper_pow.py https://cn.cnbzmg.com --dump-cookie
    python gatekeeper_pow.py https://example.com --path /search?q=test   # 过墙后验证指定路径

前置条件
    Python 3.7+，只用标准库，需要能访问目标站点（本机直连或系统代理）。

退出码
    0 = 已通过挑战且过墙后的目标路径返回 200
    1 = 未通过挑战（仍然是 403 / 挑战 JSON / 拿到 cookie 但业务路径仍被拦）
    2 = 未查成（网络异常、挑战页结构变了、找不到 g.start 配置、PoW 迭代超上限）

自检（需要联网；在本目录执行）
    python gatekeeper_pow.py https://cn.cnbzmg.com
    期望：打印 [1]..[6]，其中 [6] 为 200，末行 `RESULT 已通过`，退出码 0。
"""
import argparse
import hashlib
import http.cookiejar
import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.request

UA = ("Mozilla/5.0 (Linux; Android 15; V2304A) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Version/4.0 Chrome/132.0.6834.163 Mobile Safari/537.36")
POW_PREFIX = "gatekeeper-pow-v1:"
MAX_NONCE = 5_000_000
START_PATH = "/__gatekeeper_challenge/start?return=%2F"

# 浏览器里开标签无引号的 JSON5 风格 → 补引号
_KEY_QUOTE = re.compile(r'([{,])(\s*)([A-Za-z_$][A-Za-z0-9_$]*)(\s*:)')
_START_CALL = re.compile(r"g\.start\(\s*(\{[\s\S]*?\})\s*\)")


def build_opener():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    jar = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(jar),
        urllib.request.HTTPSHandler(context=ctx),
    )
    op.addheaders = [("User-Agent", UA), ("Accept-Language", "zh-CN,zh;q=0.9")]
    return op, jar


def fetch(op, url, data=None, headers=None):
    """返回 (status, body_bytes)。403/404 等 HTTP 错误码是预期结果之一，不抛。"""
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with op.open(req, timeout=30) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def leading_zero_bits(digest: bytes) -> int:
    n = 0
    for byte in digest:
        for bit in range(7, -1, -1):
            if (byte >> bit) & 1:
                return n
            n += 1
    return n


def solve_pow(challenge_id: str, bits: int):
    """暴力搜 nonce；返回 (nonce, 耗时秒, 命中哈希十六进制)。超上限返回 None。"""
    t0 = time.time()
    for nonce in range(MAX_NONCE):
        payload = (POW_PREFIX + challenge_id + ":" + str(nonce)).encode()
        digest = hashlib.sha256(payload).digest()
        if leading_zero_bits(digest) >= bits:
            return nonce, time.time() - t0, digest.hex()
    return None


def parse_challenge_config(html: str):
    m = _START_CALL.search(html)
    if not m:
        return None
    raw = _KEY_QUOTE.sub(r'\1\2"\3"\4', m.group(1).strip())
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description="通过 Gatekeeper PoW 挑战墙")
    ap.add_argument("base", help="站点基址，如 https://cn.cnbzmg.com")
    ap.add_argument("--path", default="/", help="过墙后要验证的路径，默认 /")
    ap.add_argument("--dump-cookie", action="store_true", help="打印 clearance cookie 供 curl 复用")
    args = ap.parse_args()
    base = args.base.rstrip("/")
    op, jar = build_opener()

    try:
        st, body = fetch(op, base + args.path)
        print(f"[1] GET {args.path} => {st} ({len(body)}B)")
        if st == 200:
            print("    非 403，无需挑战或已有 clearance")
            print(f"RESULT 无需过墙（{st}）")
            return 0
        if st != 403:
            print(f"    非 403（{st}），不是这套挑战墙")
            return 2
        try:
            challenge = json.loads(body)
        except json.JSONDecodeError:
            print(f"    403 但 body 不是挑战 JSON：{body[:200]!r}")
            return 2
        if "challenge_url" not in challenge:
            print(f"    403 但不是 Gatekeeper：{body[:200]!r}")
            return 2
        print(f"[2] challenge_url = {challenge['challenge_url']}")

        st, page = fetch(op, base + challenge["challenge_url"])
        print(f"[3] GET 挑战页 => {st} ({len(page)}B)")
        if st != 200:
            print("    挑战页没取到")
            return 2
        cfg = parse_challenge_config(page.decode("utf-8", "replace"))
        if not cfg:
            print("    挑战页里找不到 g.start({...}) 配置（站点改版？）")
            return 2
        bits = int(cfg["difficultyBits"])
        print(f"    challengeId={cfg['challengeId'][:16]}… difficultyBits={bits} "
              f"lifeMs={cfg.get('lifeMs')} computeMs={cfg.get('computeMs')}")

        solved = solve_pow(cfg["challengeId"], bits)
        if not solved:
            print(f"!! {MAX_NONCE} 次仍未找到 nonce，按 difficultyBits={bits} 不合理")
            return 2
        nonce, cost, hexdigest = solved
        print(f"[4] PoW 解出 nonce={nonce}（{nonce + 1} 次哈希，{cost:.2f}s，前缀 {hexdigest[:16]}）")

        payload = json.dumps({"challenge_id": cfg["challengeId"],
                              "ticket": cfg["ticket"],
                              "nonce": str(nonce)}).encode()
        st, resp = fetch(op, base + cfg["verifyUrl"], data=payload,
                         headers={"Content-Type": "application/json", "Origin": base})
        print(f"[5] POST /verify => {st} ({len(resp)}B)  body={resp[:200]!r}")
        if st != 200 or b"passed" not in resp:
            print("    verify 未通过")
            return 1
        cookies = [(c.name, c.value) for c in jar]
        print(f"    cookies = {[(n, v[:20] + '…') for n, v in cookies]}")
        if args.dump_cookie:
            print("    Cookie: " + "; ".join(f"{n}={v}" for n, v in cookies))

        st, body2 = fetch(op, base + args.path)
        print(f"[6] 再过一次 GET {args.path} => {st} ({len(body2)}B)")
        if st != 200:
            print(f"    仍未通过：{body2[:200]!r}")
            return 1
        text = body2.decode("utf-8", "replace")
        title = (re.search(r"<title>(.*?)</title>", text, re.S) or [None, ""])[1].strip()[:60]
        print(f"    title={title!r}")
        print("RESULT 已通过")
        return 0
    except urllib.error.HTTPError as e:
        print(f"!! HTTP 错误 {e.code}：{e.read()[:300]!r}")
        return 2
    except Exception as e:  # 网络层异常统一归「未查成」，不伪装成成功
        print(f"!! 流程异常 {type(e).__name__}: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
