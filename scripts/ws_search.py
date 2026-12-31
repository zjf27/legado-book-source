# -*- coding: utf-8 -*-
"""通过 legado 的 Web 服务 WebSocket 端点做真机搜索，绕过输入法限制。

用法:
    python ws_search.py 剑来 --port 1123 --limit 80 --json-out ws.jsonl

端点: ws://host:(http端口+1)/searchBook，客户端发 {"key":"书名"}，
服务端每条消息推一个源的搜索结果（JSON 数组），元素为书籍对象（含 origin/originName）。
只用标准库实现最小 RFC6455 客户端（不依赖 websocket-client）。
"""
import argparse
import base64
import json
import os
import socket
import struct
import sys
import time


def ws_connect(host, port, path, timeout=20):
    s = socket.create_connection((host, port), timeout=timeout)
    key = base64.b64encode(os.urandom(16)).decode()
    req = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: {host}:{port}\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\n"
        f"Origin: http://{host}:{port - 1}\r\n"
        "\r\n"
    )
    s.sendall(req.encode())
    buf = b""
    while b"\r\n\r\n" not in buf:
        d = s.recv(4096)
        if not d:
            raise RuntimeError("握手失败：连接被关闭（未返回 HTTP 头）")
        buf += d
    head, rest = buf.split(b"\r\n\r\n", 1)
    status = head.split(b"\r\n")[0].decode(errors="replace")
    if "101" not in status:
        raise RuntimeError(f"握手未升级：{status}\n{head.decode(errors='replace')[:400]}")
    return s, rest


def send_text(s, text):
    payload = text.encode()
    mask = os.urandom(4)
    n = len(payload)
    hdr = bytearray([0x81])
    if n < 126:
        hdr.append(0x80 | n)
    elif n < 65536:
        hdr.append(0x80 | 126)
        hdr += struct.pack(">H", n)
    else:
        hdr.append(0x80 | 127)
        hdr += struct.pack(">Q", n)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    s.sendall(bytes(hdr) + mask + masked)


def send_ctrl(s, opcode, payload=b""):
    mask = os.urandom(4)
    hdr = bytearray([0x80 | opcode, 0x80 | len(payload)])
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    s.sendall(bytes(hdr) + mask + masked)


def recv_frame(s, pre=b""):
    buf = pre

    def need(k):
        nonlocal buf
        while len(buf) < k:
            d = s.recv(65536)
            if not d:
                raise EOFError
            buf += d

    need(2)
    b0, b1 = buf[0], buf[1]
    fin = bool(b0 & 0x80)
    op = b0 & 0x0F
    masked = bool(b1 & 0x80)
    ln = b1 & 0x7F
    off = 2
    if ln == 126:
        need(4)
        ln = struct.unpack(">H", buf[2:4])[0]
        off = 4
    elif ln == 127:
        need(10)
        ln = struct.unpack(">Q", buf[2:10])[0]
        off = 10
    mk = None
    if masked:
        need(off + 4)
        mk = buf[off:off + 4]
        off += 4
    need(off + ln)
    payload = buf[off:off + ln]
    rest = buf[off + ln:]
    if mk:
        payload = bytes(b ^ mk[i % 4] for i, b in enumerate(payload))
    return fin, op, payload, rest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("keyword")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=1123, help="WS 端口（HTTP 端口 + 1）")
    ap.add_argument("--limit", type=int, default=100, help="最多打印多少本")
    ap.add_argument("--seconds", type=float, default=120.0, help="最长等待秒数")
    ap.add_argument("--idle", type=float, default=10.0, help="连续无消息多少秒结束")
    ap.add_argument("--filter", default="", help="只打印 origin 含该子串的结果")
    ap.add_argument("--json-out", default="", help="把每条消息存为一行 JSON")
    args = ap.parse_args()

    s, rest = ws_connect(args.host, args.port, "/searchBook")
    send_text(s, json.dumps({"key": args.keyword}, ensure_ascii=False))
    s.settimeout(args.idle)

    t0 = time.time()
    books = []
    errors = []
    raw = []
    partial = None
    while True:
        if time.time() - t0 > args.seconds:
            print(f"[超时] 已等待 {args.seconds}s，停止")
            break
        try:
            fin, op, payload, rest = recv_frame(s, rest)
        except socket.timeout:
            print(f"[空闲] 连续 {args.idle}s 无消息，结束（已收 {len(books)} 本）")
            break
        except EOFError:
            print("[关闭] 服务端关闭连接")
            break
        if op == 9:
            send_ctrl(s, 0x0A, payload)
            continue
        if op == 8:
            print("[关闭帧]")
            break
        if op == 0x0A:
            continue
        if op == 1 or op == 2:
            if partial is not None:
                partial += payload
                if not fin:
                    continue
                text = partial.decode("utf-8", "replace")
                partial = None
            elif not fin:
                partial = payload
                continue
            else:
                text = payload.decode("utf-8", "replace")
            raw.append(text)
            try:
                obj = json.loads(text)
            except Exception:
                print(f"[非JSON] {text[:200]}")
                continue
            items = obj if isinstance(obj, list) else [obj]
            if not items:
                print("[空结果] 某源返回 0 本")
                continue
            for it in items:
                if not isinstance(it, dict):
                    continue
                src = it.get("originName") or it.get("origin") or "?"
                if it.get("errorMsg") or it.get("error"):
                    errors.append((src, it.get("errorMsg") or it.get("error")))
                    print(f"[失败] {src} :: {str(it.get('errorMsg') or it.get('error'))[:150]}")
                    continue
                if it.get("name"):
                    books.append(it)
                    if len(books) <= args.limit and (not args.filter or args.filter in src):
                        print(f"[书 {len(books):3d}] {it.get('name')} | {it.get('author')} | {src}")
                    continue
            if not any(isinstance(i, dict) and (i.get("name") or i.get("errorMsg")) for i in items):
                print(f"[其它] {text[:200]}")
    s.close()

    print("\n===== 汇总 =====")
    print(f"书籍 {len(books)} 本，失败 {len(errors)} 条，消息 {len(raw)} 条")
    bysrc = {}
    for b in books:
        k = b.get("originName") or b.get("origin") or "?"
        bysrc[k] = bysrc.get(k, 0) + 1
    for k, v in sorted(bysrc.items(), key=lambda x: -x[1]):
        print(f"  {v:3d}  {k}")
    if errors:
        print("失败样例：")
        for src, msg in errors[:10]:
            print(f"  {src} :: {str(msg)[:140]}")
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            for t in raw:
                f.write(json.dumps({"raw": t}, ensure_ascii=False) + "\n")
        print(f"原始消息已写入 {args.json_out}（{len(raw)} 条）")


if __name__ == "__main__":
    main()