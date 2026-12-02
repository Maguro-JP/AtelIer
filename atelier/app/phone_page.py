"""スマホで開く 1 枚のページ。頼む欄、今の進み具合、出来た絵の一覧。
合言葉は開いた URL の ?k= をそのまま使い、ページの中には書かない"""

PAGE = """<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>AtelIer に頼む</title>
<!-- ホーム画面に入れて、アプリのように全画面で開く（iPhone は Safari の共有 →「ホーム画面に追加」） -->
<meta name="theme-color" content="#17181b">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="AtelIer">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<link rel="manifest" href="/manifest.webmanifest?k={{K}}">
<link rel="icon" type="image/png" href="/icon-192.png">
<link rel="apple-touch-icon" href="/icon-180.png">
<style>
:root { --bg:#fafafa; --fg:#111; --sub:#666; --line:#ddd; --accent:#d9381e; --card:#fff; }
@media (prefers-color-scheme: dark) { :root { --bg:#111; --fg:#eee; --sub:#aaa; --line:#333; --card:#1b1b1b; } }
* { box-sizing: border-box; }
body { margin:0; padding:16px; padding-top:max(16px, env(safe-area-inset-top)); background:var(--bg); color:var(--fg);
       font-family: system-ui, -apple-system, "Hiragino Sans", "Noto Sans JP", sans-serif; }
h1 { font-size:20px; margin:0 0 12px; letter-spacing:.02em; }
h1 b { color:var(--accent); font-weight:700; }
textarea { width:100%; min-height:96px; padding:12px; font-size:16px; border:1px solid var(--line);
           border-radius:10px; background:var(--card); color:var(--fg); resize:vertical; }
button { width:100%; margin-top:8px; padding:14px; font-size:17px; border:0; border-radius:10px;
         background:var(--accent); color:#fff; }
button:disabled { opacity:.5; }
#home { margin:4px 0 0; color:var(--sub); font-size:13px; }
#msg { min-height:1.4em; margin:8px 0 0; color:var(--sub); font-size:14px; }
.card { margin-top:16px; padding:12px; border:1px solid var(--line); border-radius:10px; background:var(--card); }
.card h2 { font-size:14px; margin:0 0 6px; color:var(--sub); font-weight:600; }
#title { font-size:16px; } #text { font-size:14px; color:var(--sub); margin-top:2px; }
#grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(140px, 1fr)); gap:8px; }
#grid a { display:block; aspect-ratio:1; border-radius:8px; overflow:hidden; background:var(--line); }
#grid img { width:100%; height:100%; object-fit:cover; display:block; }
#empty { color:var(--sub); font-size:14px; }
</style>
</head>
<body>
<h1><b>A</b>tel<b>I</b>er に頼む</h1>
<textarea id="ask" placeholder="描いてほしい絵を書きます（例: 海辺で麦わら帽子の女の子）"></textarea>
<button id="go">描く</button>
<p id="msg"></p>
<p id="home" hidden>ホーム画面に入れると、アプリのように開けます（iPhone は Safari の共有から「ホーム画面に追加」、Android はメニューから「ホーム画面に追加」）。</p>
<div class="card"><h2>今の進み具合</h2><div id="title">待っています</div><div id="text"></div></div>
<div class="card"><h2>出来た絵（押すと元の大きさ）</h2><div id="grid"></div><div id="empty">まだありません</div></div>
<script>
const k = new URLSearchParams(location.search).get("k") || "";
const q = "?k=" + encodeURIComponent(k);
const go = document.getElementById("go"), msg = document.getElementById("msg");
let shown = "";
go.onclick = async () => {
  const text = document.getElementById("ask").value.trim();
  if (!text) { msg.textContent = "描いてほしい絵を書いてください"; return; }
  go.disabled = true; msg.textContent = "送っています";
  try {
    const r = await fetch("/ask" + q, {method:"POST", headers:{"Content-Type":"text/plain; charset=utf-8"}, body:text});
    msg.textContent = await r.text();
  } catch (e) { msg.textContent = "PC の AtelIer に届きませんでした。同じ Wi-Fi か確かめてください"; }
  go.disabled = false; poll();
};
async function poll() {
  try {
    const s = await (await fetch("/status" + q)).json();
    document.getElementById("title").textContent = s.title || (s.busy ? "描いています" : "待っています");
    document.getElementById("text").textContent = s.text || "";
    go.disabled = s.busy;
    go.textContent = s.busy ? "描いている途中です" : "描く";   // 押せない理由をボタンに出す（薄いだけでは分からない）
    const key = s.names.join("|");
    if (key !== shown) {
      shown = key;
      const grid = document.getElementById("grid"); grid.innerHTML = "";
      for (let i = s.names.length - 1; i >= 0; i--) {
        const a = document.createElement("a"); a.href = "/image/" + i + q; a.target = "_blank";
        const img = document.createElement("img"); img.src = a.href; img.alt = s.names[i]; img.loading = "lazy";
        a.appendChild(img); grid.appendChild(a);
      }
      document.getElementById("empty").style.display = s.names.length ? "none" : "block";
    }
  } catch (e) { document.getElementById("title").textContent = "PC の AtelIer に届きません"; }
}
// ホーム画面から開いたとき（全画面）は、入れ方の案内を出さない
document.getElementById("home").hidden = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
poll(); setInterval(poll, 3000);
</script>
</body>
</html>
"""
