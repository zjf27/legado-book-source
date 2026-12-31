# -*- coding: utf-8 -*-
"""用 legado Web 服务的书源调试端点逐条验证单个书源。

用法:
    python ws_debug.py --tag https://www.aaawz.cc --key 剑来

端点 ws://host:(http端口+1)/bookSourceDebug
协议: 发 {"tag":"<bookSourceUrl>","key":"<搜索词>"}，服务端逐条推调试事件，
      终止事件到达后主动关闭连接。若 tag 不存在与该书源不掉事件（静默）。
"""
import argparse
import json
import socket
import sys
import time

from ws_search import ws_connect, send_text, send_ctrl, recv_frame


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True, help="书源 bookSourceUrl（主键）")
    ap.add_argument("--key", required=True, help="搜索关键词")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=1123)
    ap.add_argument("--idle", type=float, default=30.0)
    ap.add_argument("--seconds", type=float, default=180.0)
    args = ap.parse_args()

    s, rest = ws_connect(args.host, args.port, "/bookSourceDebug")
    send_text(s, json.dumps({"tag": args.tag, "key": args.key}, ensure_ascii=False))
    s.settimeout(args.idle)
    t0 = time.time()
    n = 0
    while True:
        if time.time() - t0 > args.seconds:
            print(f"[超时] {args.seconds}s 未结束")
            break
        try:
            fin, op, payload, rest = recv_frame(s, rest)
        except socket.timeout:
            print(f"[空闲] {args.idle}s 无事件")
            break
        except EOFError:
            print("[连接关闭]")
            break
        if op == 9:
            send_ctrl(s, 0x0A, payload)
            continue
        if op == 8:
            print("[关闭帧] " + payload.decode("utf-8", "replace")[:120])
            break
        if op in (1, 2):
            n += 1
            txt = payload.decode("utf-8", "replace")
            print(f"[{n:03d}] {txt}")
    s.close()
    print(f"\n共收到 {n} 条事件")


if __name__ == "__main__":
    main()