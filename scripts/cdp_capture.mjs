// cdp_capture.mjs —— headless Chrome 抓 XHR/Fetch 并落盘
// 用法: node cdp_capture.mjs --url https://example.com --out ./samples [--port 9222] [--wait 8000] [--chrome <路径>]
// 依赖: Node 18+（内置 WebSocket 需要 Node 22+；低版本请用 ws 包）
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

const arg = (k, d) => {
  const i = process.argv.indexOf('--' + k);
  return i > 0 ? process.argv[i + 1] : d;
};
const url = arg('url');
const out = arg('out', './samples');
const port = Number(arg('port', '9222'));
const wait = Number(arg('wait', '8000'));
const chrome = arg('chrome', process.env.CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe');
if (!url) { console.error('缺少 --url'); process.exit(2); }
fs.mkdirSync(out, { recursive: true });

const child = spawn(chrome, ['--headless=new', '--disable-gpu', '--no-first-run', '--remote-debugging-port=' + port, '--user-data-dir=' + path.join(out, '.profile'), 'about:blank'], { stdio: 'ignore', detached: true });
child.unref();

const sleep = ms => new Promise(r => setTimeout(r, ms));
let target = null;
for (let i = 0; i < 40 && !target; i++) {
  await sleep(250);
  try {
    const list = await (await fetch('http://127.0.0.1:' + port + '/json/list')).json();
    target = list.find(t => t.type === 'page');
  } catch (e) {}
}
if (!target) { console.error('连不上调试端口，Chrome 可能没起来'); process.exit(2); }

const ws = new WebSocket(target.webSocketDebuggerUrl);
let id = 0;
const pending = new Map();
const reqs = new Map();
const sent = (m, p) => new Promise(res => { const i = ++id; pending.set(i, res); ws.send(JSON.stringify({ id: i, method: m, params: p })); });

ws.onmessage = ev => {
  const msg = JSON.parse(ev.data);
  if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg.result); pending.delete(msg.id); return; }
  if (msg.method === 'Network.requestWillBeSent') {
    const r = msg.params.request;
    if (r.url.startsWith('http') && !/\.(js|css|png|jpg|jpeg|gif|svg|woff2?|ttf|ico)(\?|$)/i.test(r.url)) reqs.set(msg.params.requestId, r);
  }
  if (msg.method === 'Network.loadingFinished' && reqs.has(msg.params.requestId)) {
    const r = reqs.get(msg.params.requestId);
    sent('Network.getResponseBody', { requestId: msg.params.requestId }).then(res => {
      if (!res || res.body == null) return;
      const name = (r.url.replace(/^https?:\/\/[^/]+/, '').replace(/[^a-zA-Z0-9]+/g, '_').slice(1, 60) || 'root') + (res.base64Encoded ? '.b64' : '.txt');
      fs.writeFileSync(path.join(out, name), res.body);
      console.log('[CAPTURE]', r.method, r.url, '->', name);
    });
  }
};

await new Promise(r => ws.onopen = r);
await sent('Network.enable', {});
await sent('Page.enable', {});
await sent('Page.navigate', { url });
await sleep(wait);
ws.close();
try { process.kill(-child.pid); } catch (e) {}
console.log('DONE 落盘目录:', out);
