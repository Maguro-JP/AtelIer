"""スマホで開く 1 枚のページ。頼む欄、今の進み具合、出来た絵の一覧。
合言葉は開いた URL の ?k= をそのまま使い、ページの中には書かない"""

PAGE = """<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>AtelIer-Remote</title>
<!-- ホーム画面に入れて、アプリのように全画面で開く（iPhone は Safari の共有 →「ホーム画面に追加」） -->
<meta name="theme-color" content="#17181b">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="AtelIer-Remote">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<link rel="manifest" href="/manifest.webmanifest?k={{K}}">
<link rel="icon" type="image/png" href="/icon-192.png">
<link rel="apple-touch-icon" href="/icon-180.png">
<script>
// テーマ（ライト/ダーク）は、端末の設定に任せる「自動」と手動の切り替えを用意し、手動で選んだら次回も残す。
// 絵そのものには色を変える仕掛けをかけない（暗くなるのは周りの画面だけ）
try { const t = localStorage.getItem("atelier-remote-theme"); if (t === "dark" || t === "light") document.documentElement.dataset.theme = t; } catch (e) {}
</script>
<style>
:root { --bg:#fafafa; --fg:#111; --sub:#666; --line:#ddd; --accent:#d9381e; --card:#fff; }
:root[data-theme="dark"] { --bg:#111; --fg:#eee; --sub:#aaa; --line:#333; --card:#1b1b1b; }
@media (prefers-color-scheme: dark) { :root:not([data-theme]) { --bg:#111; --fg:#eee; --sub:#aaa; --line:#333; --card:#1b1b1b; } }
* { box-sizing: border-box; }
body { margin:0; padding:16px; padding-top:max(16px, env(safe-area-inset-top)); background:var(--bg); color:var(--fg);
       font-family: system-ui, -apple-system, "Hiragino Sans", "Noto Sans JP", sans-serif; }
.head { display:flex; align-items:center; justify-content:space-between; gap:8px; margin:0 0 12px; }
h1 { font-size:20px; margin:0; letter-spacing:.02em; }
h1 b { color:var(--accent); font-weight:700; }
.tools { display:flex; gap:6px; }
#settingsOpen { width:auto; margin:0; padding:8px 14px; font-size:14px; border:1px solid var(--line); border-radius:8px; background:var(--card); color:var(--sub); }
#settingsPanel { position:fixed; inset:0; z-index:20; display:flex; align-items:flex-start; justify-content:flex-end; padding:12px; background:rgba(0,0,0,.42); }
#settingsPanel[hidden] { display:none; }
.settingsSheet { width:min(280px,100%); padding:14px; border:1px solid var(--line); border-radius:14px; background:var(--card); box-shadow:0 12px 36px rgba(0,0,0,.25); }
.settingsTitle { font-weight:700; margin:2px 4px 8px; }
.systemInfo { margin:10px 2px; padding:10px; border:1px solid var(--line); border-radius:9px; color:var(--fg); font-size:12px; line-height:1.65; overflow-wrap:anywhere; }
.systemInfo strong { display:block; margin-bottom:4px; }
.systemInfo small { color:var(--sub); }
.settingsSheet button { margin-top:6px; padding:11px; font-size:14px; background:var(--bg); color:var(--fg); border:1px solid var(--line); }
#settingsClose { background:var(--accent); color:#fff; border-color:var(--accent); }
#updated { font-size:12px; color:var(--sub); margin-top:4px; }
/* 下に引いて更新（ホーム画面から開いたときだけ。ブラウザで開いたときはブラウザ自身の引いて読み直すに任せる） */
#pull { position:fixed; left:0; right:0; top:0; z-index:5; text-align:center; font-size:13px; color:var(--sub);
        padding:calc(env(safe-area-inset-top) + 6px) 0 6px; background:var(--bg); transform:translateY(-100%); transition:transform .15s; }
#pull.show { transform:translateY(0); }
textarea { width:100%; min-height:96px; padding:12px; font-size:16px; border:1px solid var(--line);
           border-radius:10px; background:var(--card); color:var(--fg); resize:vertical; }
button { width:100%; margin-top:8px; padding:14px; font-size:17px; border:0; border-radius:10px;
         background:var(--accent); color:#fff; }
button:disabled { opacity:.5; }
#stop { background:var(--card); color:var(--accent); border:2px solid var(--accent); font-weight:700; }
#home { margin:4px 0 0; color:var(--sub); font-size:13px; }
#msg { min-height:1.4em; margin:8px 0 0; color:var(--sub); font-size:14px; }
.card { margin-top:16px; padding:12px; border:1px solid var(--line); border-radius:10px; background:var(--card); }
.card h2 { font-size:14px; margin:0 0 6px; color:var(--sub); font-weight:600; }
#title { font-size:16px; } #text { font-size:14px; color:var(--sub); margin-top:2px; }
#current { font-size:14px; margin-top:8px; overflow-wrap:anywhere; }
#queueBox { margin-top:8px; }
#queueBox h3 { font-size:13px; margin:0 0 4px; color:var(--sub); font-weight:600; }
#queue { margin:0; padding-left:20px; font-size:14px; }
#queue li { overflow-wrap:anywhere; }
#now { width:100%; margin-top:8px; border-radius:8px; display:block; }
#now[hidden] { display:none; }   /* display:block が hidden に勝ち、描いていないときも壊れた絵の印が出ていた */
#nowCap { font-size:12px; color:var(--sub); margin-top:4px; }
#nowPreview { cursor:zoom-in; touch-action:pan-y; }
#nowViewer { position:fixed; inset:0; z-index:30; display:flex; align-items:center; justify-content:center; overflow:hidden; background:rgba(0,0,0,.96); touch-action:none; }
#nowViewer[hidden] { display:none; }
#nowViewer img { max-width:100%; max-height:100%; object-fit:contain; transform-origin:center center; user-select:none; -webkit-user-drag:none; }
#nowViewerClose { position:absolute; z-index:1; top:max(12px,env(safe-area-inset-top)); right:12px; width:auto; margin:0; padding:10px 14px; font-size:14px; background:#292929; color:#fff; }
#grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(140px, 1fr)); gap:8px; }
#grid a { display:block; aspect-ratio:1; border-radius:8px; overflow:hidden; background:var(--line); }
#grid img { width:100%; height:100%; object-fit:cover; display:block; }
#empty { color:var(--sub); font-size:14px; }
/* 絵を大きく見る画面。絵そのものにはフィルターをかけず、周りだけ暗くする */
#viewer { position:fixed; inset:0; z-index:10; background:rgba(0,0,0,.94); color:#fff; display:flex; flex-direction:column;
          padding-top:env(safe-area-inset-top); padding-bottom:env(safe-area-inset-bottom); }
#viewer[hidden] { display:none; }
#vbar { display:flex; align-items:center; gap:8px; padding:10px 12px; }
#vbar button, #vbar a { width:auto; margin:0; padding:10px 14px; font-size:15px; border-radius:8px; background:#2c2c2e; color:#fff;
                        text-decoration:none; border:0; }
#vcount { flex:1; text-align:center; font-size:14px; color:#ccc; overflow-wrap:anywhere; }
#vstage { flex:1; display:flex; align-items:center; justify-content:center; overflow:hidden; touch-action:none; }
#vimg { max-width:100%; max-height:100%; object-fit:contain; transform-origin:center center; }
#vnav { display:flex; gap:8px; padding:10px 12px; }
#vnav button { flex:1; margin:0; padding:14px; font-size:16px; background:#2c2c2e; color:#fff; }
#vnav button:disabled { opacity:.35; }
/* PC を操作する所。描き方・元に戻す・やり直す・保存・頼み直す */
#wayRow { display:flex; align-items:center; gap:8px; margin-top:8px; }
#wayRow label { font-size:14px; color:var(--sub); white-space:nowrap; }
#way { flex:1; min-width:0; padding:10px; font-size:16px; border:1px solid var(--line); border-radius:10px; background:var(--card); color:var(--fg); }
#ops { display:flex; gap:8px; margin-top:8px; }
#ops button { flex:1; margin:0; padding:12px 6px; font-size:15px; background:var(--card); color:var(--fg); border:1px solid var(--line); }
#got { margin:6px 0 0; font-size:14px; }
#got a { color:var(--accent); font-weight:700; }
#bar { height:8px; margin-top:8px; border-radius:4px; background:var(--line); overflow:hidden; }
#bar[hidden] { display:none; }
#barFill { height:100%; width:0; background:var(--accent); transition:width .3s; }
#eta { font-size:12px; color:var(--sub); margin-top:4px; }
#hist { list-style:none; margin:0; padding:0; }
#hist li { display:flex; align-items:center; gap:8px; padding:6px 0; border-top:1px solid var(--line); }
#hist li:first-child { border-top:0; }
#hist .t { flex:1; min-width:0; font-size:14px; overflow-wrap:anywhere; background:none; border:0; color:var(--fg); text-align:left;
           padding:6px 0; margin:0; width:auto; font-size:15px; }
#hist .again { width:auto; margin:0; padding:8px 12px; font-size:14px; }
</style>
</head>
<body>
<div id="pull" aria-hidden="true">下に引いて更新</div>
<div class="head"><h1><b>A</b>tel<b>I</b>er-Remote</h1><div class="tools"><button id="settingsOpen" type="button" aria-haspopup="dialog">設定</button></div></div>
<div id="settingsPanel" role="dialog" aria-modal="true" aria-label="Remote 設定" hidden>
  <div class="settingsSheet"><div class="settingsTitle">Remote 設定</div>
    <button id="refresh" type="button" title="PC の AtelIer から、今の進み具合と絵を取り直します（画面を下に引いても更新できます）">更新</button>
    <button id="theme" type="button">テーマ: 自動</button>
    <button id="androidSettings" type="button" hidden>Androidアプリ設定</button>
    <section class="systemInfo" aria-label="接続先PCのシステム情報"><strong>接続先PC（PC側で取得）</strong><div id="pcSystemInfo">情報を取得しています…</div></section>
    <section class="systemInfo" aria-label="接続端末のシステム情報"><strong>接続端末（端末側で取得）</strong><div id="clientSystemInfo">情報を取得しています…</div><small>AndroidアプリではOS APIの値、iOS等のブラウザでは公開されるブラウザ情報のみ表示します。GPU情報は未取得です。</small></section>
    <button id="settingsClose" type="button">閉じる</button>
  </div>
</div>
<textarea id="ask" placeholder="描いてほしい絵を書きます（例: 海辺で麦わら帽子の女の子）"></textarea>
<div id="wayRow" hidden><label for="way">描き方</label><select id="way" title="PC の AtelIer の描き方を選びます（PC の窓の描き方の欄も同じに替わります）"></select></div>
<button id="go">描く</button>
<button id="stop" hidden>止める</button>
<div id="ops" hidden><button id="undo" type="button" title="PC のキャンバスで、最後の操作を元に戻します（Ctrl+Z と同じ）">元に戻す</button><button id="redo" type="button" title="PC のキャンバスで、元に戻した操作をやり直します（Ctrl+Y と同じ）">やり直す</button><button id="save" type="button" title="PC のキャンバスの絵を、PC の描いた絵の置き場に保存し、ライブラリーに足します。保存した絵はスマホに受け取れます">保存</button></div>
<p id="msg" aria-live="polite"></p>
<p id="got" hidden></p>
<p id="home" hidden>ホーム画面に入れると、アプリのように開けます（iPhone は Safari の共有から「ホーム画面に追加」、Android はメニューから「ホーム画面に追加」）。</p>
<div class="card"><h2>今の進み具合</h2><div id="title">待っています</div><div id="text"></div><div id="bar" hidden><div id="barFill"></div></div><div id="eta"></div><div id="updated"></div>
<div id="current" hidden>今の頼み: <span id="currentText"></span></div>
<div id="queueBox" hidden><h3>待ちの頼み（終わると順に描きます）</h3><ol id="queue"></ol></div>
<div id="nowPreview"><img id="now" alt="今描いている絵" hidden><div id="nowCap" hidden>今描いている絵（描きかけ・タップで全画面）</div></div></div>
<div id="nowViewer" hidden role="dialog" aria-modal="true" aria-label="描画中キャンバス"><button id="nowViewerClose" type="button">閉じる</button><img id="nowViewerImage" alt="描画中キャンバス"></div>
<div class="card" id="histCard" hidden><h2>前に頼んだ言葉（押すと書く欄に入ります）</h2><ul id="hist"></ul></div>
<div class="card"><h2>出来た絵（押すと大きく見られます）</h2><div id="grid"></div><div id="empty">まだありません</div></div>
<div id="viewer" hidden>
<div id="vbar"><button id="vclose" type="button">← 一覧へ戻る</button><span id="vcount"></span><a id="vsave" href="#">保存</a></div>
<div id="vstage"><img id="vimg" alt="出来た絵"></div>
<div id="vnav"><button id="vprev" type="button">← 前の絵</button><button id="vnext" type="button">次の絵 →</button></div>
</div>
<script>
const k = new URLSearchParams(location.search).get("k") || "";
const q = "?k=" + encodeURIComponent(k);
// 合言葉を端末に覚える。次からは URL に合言葉が無くても（ホーム画面のアイコン・ブックマーク）そのままつながる
try { if (k) localStorage.setItem("atelier-remote-k", k); } catch (e) {}
// IP で開いたときは、PC の名前（<名前>.local）でも届くかを確かめ、届けば名前の URL で開き直す。
// 名前の URL なら、PC の IP が変わってもホーム画面のアイコンからつながる。届かない端末では IP のまま使う
const HOST = "{{HOST}}";
if (HOST && location.host !== HOST && /^[0-9.]+(:[0-9]+)?$/.test(location.host)) {
  const ctl = new AbortController(); setTimeout(() => ctl.abort(), 2500);
  fetch("http://" + HOST + "/hello", {signal: ctl.signal}).then(r => r.json()).then(j => {
    if (j && j.app === "AtelIer-Remote" && HOST.startsWith(j.name + ".local")) location.replace("http://" + HOST + "/" + q);
  }).catch(() => {});
}
const go = document.getElementById("go"), msg = document.getElementById("msg"), stopBtn = document.getElementById("stop");
let shown = "", busy = false;
async function sendAsk(text) {
  go.disabled = true; msg.textContent = "送っています";
  let ok = false;
  try {
    const r = await fetch("/ask" + q, {method:"POST", headers:{"Content-Type":"text/plain; charset=utf-8"}, body:text});
    msg.textContent = await r.text();
    ok = r.ok;
  } catch (e) { msg.textContent = "PC の AtelIer に届きませんでした。同じ Wi-Fi か、PC の AtelIer が起動しているか確かめてください"; }
  go.disabled = false; poll(true);
  return ok;
}
go.onclick = async () => {
  const ask = document.getElementById("ask");
  const text = ask.value.trim();
  if (!text) { msg.textContent = "描いてほしい絵を書いてください"; return; }
  if (await sendAsk(text)) ask.value = "";   // 届いたら欄を空にして、次の頼みをすぐ書けるようにする（届かなかったときは残す）
};
// ---- PC を操作する。窓が行った結果の文をそのまま出す（押しても何も起きないように見せない） ----
const got = document.getElementById("got");
async function doOp(op, value, btn) {
  if (btn) btn.disabled = true;
  msg.textContent = "PC に送っています";
  let j = null;
  try {
    const r = await fetch("/do" + q, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({op: op, value: value || ""})});
    const t = await r.text();
    try { j = JSON.parse(t); } catch (e) { j = {ok: false, message: t}; }
  } catch (e) { j = {ok: false, message: "PC の AtelIer に届きませんでした。同じ Wi-Fi か確かめてください"}; }
  msg.textContent = j.message || (j.ok ? "しました" : "できませんでした");
  if (btn) btn.disabled = false;
  await poll(true);
  return j;
}
const waySel = document.getElementById("way");
let wayBusy = false;
waySel.onchange = async () => { wayBusy = true; await doOp("way", waySel.value, waySel); wayBusy = false; };
document.getElementById("undo").onclick = (e) => doOp("undo", "", e.currentTarget);
document.getElementById("redo").onclick = (e) => doOp("redo", "", e.currentTarget);
document.getElementById("save").onclick = async (e) => {
  got.hidden = true;
  const j = await doOp("save", "", e.currentTarget);
  if (j && j.ok && j.id) {   // 保存した絵を、スマホに受け取るリンクを出す（サーバーが添付として返す）
    got.textContent = "";
    const a = document.createElement("a");
    a.href = "/image/0" + q + "&id=" + encodeURIComponent(j.id) + "&dl=1";
    a.textContent = "スマホに受け取る（" + (j.name || "絵") + "）";
    a.setAttribute("download", j.name || "atelier.png");
    got.appendChild(a); got.hidden = false;
  }
};
stopBtn.onclick = async () => {
  stopBtn.disabled = true; msg.textContent = "止めています";
  try {
    const r = await fetch("/stop" + q, {method:"POST"});
    msg.textContent = await r.text();
  } catch (e) { msg.textContent = "PC の AtelIer に届きませんでした。同じ Wi-Fi か確かめてください"; }
  stopBtn.disabled = false; poll();
};
// ---- 出来た絵を大きく見る。開いた絵は識別子（サーバーが置き場所から作る）で持ち、一覧の並びの中で前後へ動く ----
// 一覧の番号は新しい絵が来るとずれ、同じ番号を別の絵が使う。番号で持つと別の絵を見せ・保存させた（#497）
let order = [], cur = "", index = {};   // order は表示順（新しい順）の識別子、cur は今見ている絵の識別子、index は識別子から今の番号
const viewer = document.getElementById("viewer"), vimg = document.getElementById("vimg");
let scale = 1, tx = 0, ty = 0;
function applyZoom() { vimg.style.transform = "translate(" + tx + "px," + ty + "px) scale(" + scale + ")"; }
function resetZoom() { scale = 1; tx = 0; ty = 0; applyZoom(); }   // 絵を替えたら・閉じたら倍率は戻す（次の絵と混同しない）
function imageUrl(id) { return "/image/" + (id in index ? index[id] : 0) + q + "&id=" + encodeURIComponent(id); }
function showCur(keepZoom) {
  const pos = order.indexOf(cur);
  const save = document.getElementById("vsave");
  if (pos < 0) {   // 開いていた絵が最新の一覧から外れた。別の絵を代わりに出さず、外れたことを知らせる
    vimg.removeAttribute("src");
    document.getElementById("vcount").textContent = "この絵は一覧から外れました";
    save.removeAttribute("href"); save.hidden = true;
  } else {
    vimg.src = imageUrl(cur);
    document.getElementById("vcount").textContent = (pos + 1) + " / " + order.length;
    save.href = imageUrl(cur) + "&dl=1"; save.hidden = false;   // 明示の保存。サーバーが添付として返す
  }
  document.getElementById("vprev").disabled = pos <= 0;
  document.getElementById("vnext").disabled = pos < 0 || pos >= order.length - 1;
  if (!(keepZoom && pos >= 0)) resetZoom();   // 同じ絵のまま一覧だけ更新したときは、倍率と位置を保つ
}
function openViewer(id) { cur = id; viewer.hidden = false; showCur(); }
function closeViewer() { viewer.hidden = true; resetZoom(); }
document.getElementById("vclose").onclick = closeViewer;
document.getElementById("vprev").onclick = () => { const p = order.indexOf(cur); if (p > 0) { cur = order[p - 1]; showCur(); } };
document.getElementById("vnext").onclick = () => { const p = order.indexOf(cur); if (p >= 0 && p < order.length - 1) { cur = order[p + 1]; showCur(); } };
// 拡大縮小: 2 本指のピンチと、ダブルタップ（1 倍と 2.5 倍の切り替え）。拡大中は 1 本指でずらせる
const stage = document.getElementById("vstage");
const pointers = new Map();
let pinchD = 0, lastTap = 0, downAt = null;
stage.addEventListener("pointerdown", (e) => {
  stage.setPointerCapture(e.pointerId);
  pointers.set(e.pointerId, {x: e.clientX, y: e.clientY});
  if (pointers.size === 2) { const p = [...pointers.values()]; pinchD = Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y); }
  downAt = {x: e.clientX, y: e.clientY};
});
stage.addEventListener("pointermove", (e) => {
  if (!pointers.has(e.pointerId)) return;
  const prev = pointers.get(e.pointerId);
  pointers.set(e.pointerId, {x: e.clientX, y: e.clientY});
  if (pointers.size === 2 && pinchD > 0) {
    const p = [...pointers.values()];
    const d = Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y);
    scale = Math.min(4, Math.max(1, scale * d / pinchD)); pinchD = d; applyZoom();
  } else if (pointers.size === 1 && scale > 1) {
    tx += e.clientX - prev.x; ty += e.clientY - prev.y; applyZoom();
  }
});
function pointerEnd(e) {
  const wasPinch = pointers.size === 2;
  pointers.delete(e.pointerId);
  if (wasPinch) pinchD = 0;
  if (pointers.size || wasPinch) return;
  const now = Date.now();
  if (downAt && Math.hypot(e.clientX - downAt.x, e.clientY - downAt.y) < 10) {
    if (now - lastTap < 300) {   // ダブルタップ
      if (scale > 1) resetZoom(); else { scale = 2.5; tx = 0; ty = 0; applyZoom(); }
      lastTap = 0;
    } else lastTap = now;
  }
  downAt = null;
}
stage.addEventListener("pointerup", pointerEnd);
stage.addEventListener("pointercancel", pointerEnd);
stage.addEventListener("wheel", (e) => { e.preventDefault(); scale = Math.min(4, Math.max(1, scale * (e.deltaY < 0 ? 1.1 : 0.9))); applyZoom(); }, {passive: false});
// ---- テーマの手動切り替え（自動 → ダーク → ライト）。選んだら端末に覚える ----
const themeBtn = document.getElementById("theme");
const THEME_LABEL = {auto: "テーマ: 自動", dark: "テーマ: ダーク", light: "テーマ: ライト"};
function themeNow() { try { return localStorage.getItem("atelier-remote-theme") || "auto"; } catch (e) { return "auto"; } }
function themeApply() {
  const t = themeNow();
  if (t === "auto") delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
  themeBtn.textContent = THEME_LABEL[t];
}
themeBtn.onclick = () => {
  const next = {auto: "dark", dark: "light", light: "auto"}[themeNow()];
  try { localStorage.setItem("atelier-remote-theme", next); } catch (e) {}
  themeApply();
};
themeApply();
document.getElementById("settingsOpen").setAttribute("aria-expanded", "false");
const systemTheme = matchMedia("(prefers-color-scheme: dark)");
if (systemTheme.addEventListener) systemTheme.addEventListener("change", () => { if (themeNow() === "auto") themeApply(); });
// ---- 進み具合の取り直し ----
// 描いている間は詰めて取り直し、描いていない間は前の 3 秒に戻す（スマホの通信と PC の負荷を増やさない）。
// 前は 3 秒ごとに今の絵の読み込みを始め直し、読み終わる前に次を始めると前の読み込みが打ち切られた（遅い Wi-Fi で、
// 絵がいつまでも替わらなかった）。今の絵は裏で読み終えてから差し替え、読んでいる間は次を始めない。
// 取り直しは前の回が終わってから次を予約する（返事の来ない回が重なって止まらないように、回ごとに時間で打ち切る）
const POLL_BUSY_MS = 1000, POLL_IDLE_MS = 3000, FETCH_TIMEOUT_MS = 8000;
let pollTimer = 0, polling = null, again = false, lastOk = 0;
let nowImg = document.getElementById("now");
let nowRev = "", nowWant = "", nowLoading = false;
// 今の絵の 1 枚にも期限を付ける。応答の来ない 1 枚を待ち続けると、あとの絵が 1 枚も出なかった（#640）。
// 遅い Wi-Fi で毎回打ち切ると絵が替わらなくなるので、見切るたびに倍まで待ち、届いたらかかった時間の倍を次の期限にする
const NOW_LIMIT_MS = 15000, NOW_LIMIT_MAX_MS = 120000;
let nowLimit = NOW_LIMIT_MS;
// 待つ間に入ったら、持っている絵は前の作品の物。次の作品の絵を読み終えるまでは出さない（#582）。
// nowGen は待つ間に入るたびに進め、前の作品の読み込みが遅れて届いても、今の作品の絵として扱わない
let nowFresh = false, nowGen = 0;
function schedule(ms) { clearTimeout(pollTimer); pollTimer = setTimeout(() => poll(), ms); }
function hhmmss(t) { const d = new Date(t); return [d.getHours(), d.getMinutes(), d.getSeconds()].map(n => String(n).padStart(2, "0")).join(":"); }
function loadNow(rev, force) {
  if (!force && rev === nowRev && !nowLoading) return;
  nowWant = force ? rev + "#" + Date.now() : rev;
  if (nowLoading) return;   // 読み終えたら、待っている一番新しい物を読む
  nowLoading = true;
  const want = nowWant, gen = nowGen, began = Date.now();
  const img = new Image();
  img.id = "now"; img.alt = "今描いている絵";
  const done = (ok) => {
    clearTimeout(cut);
    img.onload = img.onerror = null;   // 見切った絵が遅れて届いても、新しい絵から巻き戻さない
    nowLoading = false;
    if (ok) nowLimit = Math.min(NOW_LIMIT_MAX_MS, Math.max(NOW_LIMIT_MS, (Date.now() - began) * 2));
    if (ok && gen === nowGen) {
      nowFresh = true;
      img.hidden = !busy;
      nowImg.replaceWith(img); nowImg = img;   // 読み終えた絵と入れ替える（読みかけの絵や壊れた絵の印を出さない）
      nowRev = want.split("#")[0];
      if (!nowViewer.hidden) nowViewerImage.src = img.src;  // 同じ作品のコマ更新では倍率・位置を保持する
      document.getElementById("nowCap").hidden = !busy;
    }
    if (nowWant !== want) loadNow(nowWant.split("#")[0], nowWant.includes("#"));
  };
  const cut = setTimeout(() => {   // 前の絵は出したまま見切り、待つ間に替わっていれば一番新しい物だけを読む
    nowLimit = Math.min(NOW_LIMIT_MAX_MS, nowLimit * 2);
    img.removeAttribute("src");
    done(false);
  }, nowLimit);
  img.onload = () => done(true);
  img.onerror = () => done(false);   // 読めなかった回は前の絵のまま。次の取り直しでまた読む
  img.src = "/now" + q + "&rev=" + encodeURIComponent(want) + "&t=" + Date.now();
}
function poll(force) {
  if (polling) { if (force) again = true; return polling; }
  polling = (async () => {
    const ctl = new AbortController();
    const cut = setTimeout(() => ctl.abort(), FETCH_TIMEOUT_MS);
    try {
      const s = await (await fetch("/status" + q, {cache: "no-store", signal: ctl.signal})).json();
      show(s, !!force);
      lastOk = Date.now();
      document.getElementById("updated").textContent = "最終更新 " + hhmmss(lastOk);
    } catch (e) {
      document.getElementById("title").textContent = "PC の AtelIer に届きません";
      document.getElementById("text").textContent = "同じ Wi-Fi か、PC の AtelIer で「スマホから頼む」が入っているか確かめてください";
      if (lastOk) document.getElementById("updated").textContent = "最後に届いたのは " + hhmmss(lastOk);
    } finally {
      clearTimeout(cut);
      polling = null;
      if (again) { again = false; poll(true); } else schedule(busy ? POLL_BUSY_MS : POLL_IDLE_MS);
    }
  })();
  return polling;
}
function showControls(s) {
    const control = !!s.control;
    document.getElementById("ops").hidden = !control;
    const ways = s.ways || [];
    document.getElementById("wayRow").hidden = !control || !ways.length;
    const key = ways.map(w => w.value + "=" + w.label).join("|");
    if (waySel.dataset.key !== key) {   // PC の窓の描き方の欄と同じ名前・同じ並びで作る
      waySel.dataset.key = key; waySel.innerHTML = "";
      for (const w of ways) { const o = document.createElement("option"); o.value = w.value; o.textContent = w.label; o.title = w.tip || ""; waySel.appendChild(o); }
    }
    if (!wayBusy && document.activeElement !== waySel && s.way) waySel.value = s.way;   // PC で替えたら、スマホにも出す
    const u = document.getElementById("undo"), r = document.getElementById("redo");
    u.disabled = !s.can_undo; r.disabled = !s.can_redo;
    u.textContent = "元に戻す"; r.textContent = "やり直す";
    const bar = document.getElementById("bar");
    const pc = (busy && typeof s.percent === "number") ? s.percent : null;
    bar.hidden = pc === null;
    if (pc !== null) document.getElementById("barFill").style.width = Math.max(0, Math.min(100, pc)) + "%";
    document.getElementById("eta").textContent = busy ? (s.eta || "") : "";
    const hist = s.history || [], list = document.getElementById("hist");
    document.getElementById("histCard").hidden = !hist.length;
    const hkey = hist.map(h => (h.fav ? "*" : "") + h.text).join("|");
    if (list.dataset.key !== hkey) {
      list.dataset.key = hkey; list.innerHTML = "";
      for (const h of hist) {
        const li = document.createElement("li");
        const t = document.createElement("button"); t.type = "button"; t.className = "t";
        t.textContent = (h.fav ? "★ " : "") + h.text; t.title = "書く欄に入れます";
        t.onclick = () => { const a = document.getElementById("ask"); a.value = h.text; a.focus(); };
        const again = document.createElement("button"); again.type = "button"; again.className = "again";
        again.textContent = "もう一度描く"; again.title = "この言葉で、PC の AtelIer にもう一度描くことを頼みます";
        again.onclick = () => sendAsk(h.text);
        li.appendChild(t); li.appendChild(again); list.appendChild(li);
      }
    }
}
function show(s, force) {
    busy = !!s.busy;
    const info = s.system_info || {};
    const pcRows = [
      ["OS", info.os || "取得できませんでした"],
      ["CPU", info.cpu || "取得できませんでした"],
      ["論理コア数", info.cpu_count == null ? "取得できませんでした" : info.cpu_count],
      ["CPUアーキテクチャ", info.architecture || "取得できませんでした"],
      ["RAM", info.memory || info.memory_status || "未取得"],
      ["ストレージ", info.storage || info.storage_status || "未取得"],
      ["GPU", info.gpu || "未取得（取得処理なし）"],
      ["Python", info.python || "取得できませんでした"]
    ];
    document.getElementById("pcSystemInfo").textContent = pcRows.map(([k,v]) => k + ": " + v).join("\n");
    const bytesText = (n) => {
      const value = Number(n);
      return Number.isFinite(value) && value >= 0 ? (value / (1024 ** 3)).toFixed(1) + " GB" : "取得できませんでした";
    };
    let clientRows = [];
    try {
      if (window.AtelIerRemoteDevice && window.AtelIerRemoteDevice.getInfo) {
        const device = JSON.parse(window.AtelIerRemoteDevice.getInfo());
        clientRows = [
          ["メーカー / 機種", [device.manufacturer, device.model].filter(Boolean).join(" ") || "取得できませんでした"],
          ["OS", device.android ? "Android " + device.android + " (API " + device.sdk + ")" : "取得できませんでした"],
          ["CPUアーキテクチャ", device.abis || "取得できませんでした"],
          ["論理コア数", device.logical_cpus == null ? "取得できませんでした" : device.logical_cpus],
          ["RAM 空き / 合計", device.ram_available == null ? "取得できませんでした" : bytesText(device.ram_available) + " / " + bytesText(device.ram_total)],
          ["内部ストレージ空き / 合計", device.storage_available == null ? "取得できませんでした" : bytesText(device.storage_available) + " / " + bytesText(device.storage_total)],
          ["SoC/ハードウェア識別子", device.hardware || "取得できませんでした"],
          ["GPU", "未取得（取得処理なし）"]
        ];
        if (device.read_error) clientRows.push(["取得時エラー", device.read_error]);
      }
    } catch (e) { clientRows = [["Android端末情報", "取得失敗（" + e.name + "）"]]; }
    if (!clientRows.length) {
      clientRows = [
        ["プラットフォーム", navigator.platform || "ブラウザから取得できません"],
        ["ブラウザ", navigator.userAgent || "取得できません"],
        ["論理コア数", navigator.hardwareConcurrency || "ブラウザから取得できません"],
        ["画面解像度", screen.width && screen.height ? screen.width + " × " + screen.height : "取得できません"],
        ["RAM / GPU / ストレージ", "ブラウザから取得できません"]
      ];
    }
    document.getElementById("clientSystemInfo").textContent = clientRows.map(([k,v]) => k + ": " + v).join("\n");
    showControls(s);
    document.getElementById("title").textContent = s.title || (busy ? "描いています" : "待っています");
    document.getElementById("text").textContent = s.text || "";
    go.textContent = busy ? "並べて頼む" : "描く";   // 描いている間も、次の頼みを並べておける
    stopBtn.hidden = !busy && !(s.queue && s.queue.length);
    const curBox = document.getElementById("current");
    curBox.hidden = !(busy && s.current);
    if (busy && s.current) document.getElementById("currentText").textContent = s.current;
    const qBox = document.getElementById("queueBox"), qList = document.getElementById("queue");
    const queue = s.queue || [];
    qBox.hidden = !queue.length;
    qList.innerHTML = "";
    for (const t of queue) { const li = document.createElement("li"); li.textContent = t; qList.appendChild(li); }
    const nowCap = document.getElementById("nowCap");
    if (busy && s.now) {   // 描いている最中の絵そのもの（PC のキャンバスに今見えている絵）。替わったときだけ読み直す
      const nextWorkKey = String(s.work_id || s.current || "");
      if (nextWorkKey !== nowWorkKey) {
        nowWorkKey = nextWorkKey;
        if (!nowViewer.hidden) restoreNowView(nowWorkKey);  // 別作品に切り替わったときだけ倍率と位置を初期化
      }
      nowImg.hidden = !nowFresh; nowCap.hidden = !nowFresh;   // 今の作品の絵が 1 枚も届いていない間は出さない
      loadNow(String(s.now_rev || ""), force);
    } else {
      nowImg.hidden = true; nowCap.hidden = true; nowRev = "";
      if (nowFresh || nowLoading) nowGen++;
      nowFresh = false;
    }
    const ids = s.ids || [];
    const key = ids.join("|");
    if (key !== shown || force) {
      shown = key;
      order = []; index = {};
      ids.forEach((id, i) => { index[id] = i; });
      const grid = document.getElementById("grid"); grid.innerHTML = "";
      const bust = force ? "&r=" + Date.now() : "";   // 手で更新したときは、出来た絵も読み直す
      for (let i = s.names.length - 1; i >= 0; i--) {
        const id = ids[i];
        order.push(id);
        const a = document.createElement("a"); a.href = imageUrl(id);
        a.onclick = (ev) => { ev.preventDefault(); openViewer(id); };
        const img = document.createElement("img"); img.src = a.href + bust; img.alt = s.names[i]; img.loading = "lazy";
        a.appendChild(img); grid.appendChild(a);
      }
      document.getElementById("empty").style.display = s.names.length ? "none" : "block";
      if (!viewer.hidden && cur) showCur(true);   // 見ている間に新しい絵が来たら、数え直す（絵そのものは替えない。外れたら知らせる）
    }
}
// ---- 描画中キャンバスの全画面表示・ピンチ拡大 ----
const nowPreview = document.getElementById("nowPreview");
const nowViewer = document.getElementById("nowViewer");
const nowViewerImage = document.getElementById("nowViewerImage");
let nowViewScale = 1, nowViewX = 0, nowViewY = 0, nowViewPointers = new Map(), nowPinchDistance = 0, nowViewRevision = "", nowViewerHistory = false, nowWorkKey = "";
function applyNowView() { nowViewerImage.style.transform = "translate(" + nowViewX + "px," + nowViewY + "px) scale(" + nowViewScale + ")"; }
function saveNowView() {
  try { localStorage.setItem("atelier-remote-now-view", JSON.stringify({revision:nowViewRevision,scale:nowViewScale,x:nowViewX,y:nowViewY})); } catch (e) {}
}
function restoreNowView(revision) {
  nowViewRevision = revision || "";
  nowViewScale = 1; nowViewX = 0; nowViewY = 0;
  try {
    const saved = JSON.parse(localStorage.getItem("atelier-remote-now-view") || "null");
    if (saved && saved.revision === nowViewRevision) { nowViewScale = Math.max(1,Math.min(5,Number(saved.scale)||1)); nowViewX = Number(saved.x)||0; nowViewY = Number(saved.y)||0; }
  } catch (e) {}
  applyNowView();
}
function openNowViewer() {
  if (!nowImg.src || nowImg.hidden) return;
  nowViewerImage.src = nowImg.currentSrc || nowImg.src;
  restoreNowView(nowWorkKey);
  nowViewer.hidden = false;
  if (!nowViewerHistory) {
    history.pushState({atelierRemoteNowViewer:true}, "", "#now-canvas");
    nowViewerHistory = true;
  }
}
function closeNowViewer(fromHistory) {
  const hadHistory = nowViewerHistory;
  nowViewerHistory = false;
  nowViewer.hidden = true; nowViewPointers.clear(); nowPinchDistance = 0; saveNowView();
  if (hadHistory && !fromHistory) history.back();
}
window.addEventListener("popstate", () => { if (!nowViewer.hidden) closeNowViewer(true); });
nowPreview.addEventListener("click", openNowViewer);
document.getElementById("nowViewerClose").onclick = closeNowViewer;
nowViewer.addEventListener("click", (e) => { if (e.target === nowViewer) closeNowViewer(); });
nowViewer.addEventListener("pointerdown", (e) => {
  e.preventDefault(); nowViewer.setPointerCapture(e.pointerId);
  nowViewPointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
  if (nowViewPointers.size === 2) { const a=[...nowViewPointers.values()]; nowPinchDistance=Math.hypot(a[0].x-a[1].x,a[0].y-a[1].y); }
});
nowViewer.addEventListener("pointermove", (e) => {
  if (!nowViewPointers.has(e.pointerId)) return;
  const prev=nowViewPointers.get(e.pointerId); nowViewPointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
  if (nowViewPointers.size === 2 && nowPinchDistance > 0) {
    const a=[...nowViewPointers.values()], d=Math.hypot(a[0].x-a[1].x,a[0].y-a[1].y);
    nowViewScale=Math.max(1,Math.min(5,nowViewScale*d/nowPinchDistance)); nowPinchDistance=d;
  } else if (nowViewPointers.size === 1 && nowViewScale > 1) {
    nowViewX += e.clientX-prev.x; nowViewY += e.clientY-prev.y;
  }
  applyNowView(); saveNowView();
});
function endNowViewPointer(e) {
  const pinch=nowViewPointers.size===2; nowViewPointers.delete(e.pointerId);
  if (pinch) nowPinchDistance=0;
  if (!nowViewPointers.size) saveNowView();
}
nowViewer.addEventListener("pointerup",endNowViewPointer);
nowViewer.addEventListener("pointercancel",endNowViewPointer);
nowViewer.addEventListener("wheel",(e)=>{e.preventDefault();nowViewScale=Math.max(1,Math.min(5,nowViewScale*(e.deltaY<0?1.1:.9)));applyNowView();saveNowView();},{passive:false});
document.addEventListener("keydown",(e)=>{if(e.key==="Escape"&&!nowViewer.hidden)closeNowViewer();});
// ---- 設定メニュー内の手動更新 ----
const refreshBtn = document.getElementById("refresh");
async function refreshNow() {
  refreshBtn.disabled = true; refreshBtn.textContent = "更新中";
  await poll(true);
  while (polling) await polling;   // 打ち切った回のあとに続けた回も待つ
  refreshBtn.disabled = false; refreshBtn.textContent = "更新";
  msg.textContent = lastOk && Date.now() - lastOk < 2000 ? "更新しました（" + hhmmss(lastOk) + "）" : "PC の AtelIer に届きませんでした";
}
refreshBtn.onclick = refreshNow;
const settingsPanel = document.getElementById("settingsPanel");
document.getElementById("settingsOpen").onclick = () => { settingsPanel.hidden = false; };
document.getElementById("settingsClose").onclick = () => { settingsPanel.hidden = true; };
settingsPanel.addEventListener("click", (e) => { if (e.target === settingsPanel) settingsPanel.hidden = true; });
const androidSettings = document.getElementById("androidSettings");
if (window.AtelIerRemoteDevice && window.AtelIerRemoteDevice.openSettings) {
  androidSettings.hidden = false;
  androidSettings.onclick = () => window.AtelIerRemoteDevice.openSettings();
}
const standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
const pull = document.getElementById("pull");
const PULL_PX = 70;
let pullFrom = null, pullDy = 0;
if (standalone) {   // ブラウザで開いたときはブラウザの引いて読み直すと重ならないよう、ホーム画面から開いたときだけ
  document.addEventListener("touchstart", (e) => {
    pullFrom = (window.scrollY <= 0 && viewer.hidden && e.touches.length === 1 && e.target.tagName !== "TEXTAREA") ? e.touches[0].clientY : null;
    pullDy = 0;
  }, {passive: true});
  document.addEventListener("touchmove", (e) => {
    if (pullFrom === null) return;
    pullDy = e.touches[0].clientY - pullFrom;
    pull.classList.toggle("show", pullDy > 10);
    pull.textContent = pullDy > PULL_PX ? "離すと更新します" : "下に引いて更新";
  }, {passive: true});
  document.addEventListener("touchend", () => {
    if (pullFrom !== null && pullDy > PULL_PX) { pull.textContent = "更新しています"; refreshNow().then(() => pull.classList.remove("show")); }
    else pull.classList.remove("show");
    pullFrom = null; pullDy = 0;
  });
}
// 画面に戻ったとき（別のアプリから戻った、画面を点けた、戻るで開き直した）は、待たずにすぐ取り直す。
// スマホは裏に回ったページのタイマーを止めるので、戻ってから次の回までの間、古い絵のまま見えた
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") poll(true); });
window.addEventListener("pageshow", (e) => { if (e.persisted) poll(true); });
window.addEventListener("online", () => poll(true));
// ホーム画面から開いたとき（全画面）は、入れ方の案内を出さない
document.getElementById("home").hidden = standalone;
poll();
</script>
</body>
</html>
"""
