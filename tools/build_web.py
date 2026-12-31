#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_web.py -- 產生 GitHub Pages 用的可玩網頁 demo (docs/)。

用法:  /usr/bin/python3 tools/build_web.py
產物:  docs/index.html  docs/nesgalgam001.nes  docs/jsnes.min.js
       docs/jsnes-LICENSE.txt  docs/cover.png
       docs/nesgalgam001.gb  docs/wasmboy.wasm.umd.js  docs/wasmboy-LICENSE.txt

jsnes 為 MIT 授權(見 jsnes-LICENSE.txt)，WasmBoy 為 GPL-3.0-or-later
(見 wasmboy-LICENSE.txt)。NES ROM 由 tools/build.py 產生，Game Boy ROM
由 gameboy/tools/build_gb.py 產生。雙版本網頁原始碼在 gameboy/web/。
"""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")

JSNES_CANDIDATES = [
    "/mnt/disk3/work/21434/nes/tools/node_modules/jsnes/dist/jsnes.min.js",
    "/tmp/opencode/fcsong1/docs/demo/jsnes.min.js",
]

LICENSE_CANDIDATES = [
    "/tmp/opencode/fcsong1/docs/demo/jsnes-LICENSE.txt",
    "/mnt/disk3/work/21434/nes/tools/node_modules/jsnes/LICENSE",
]

COVER_CANDIDATES = [
    os.path.join(ROOT, "art/nes/cg__festival_4x.png"),
    os.path.join(ROOT, "art/nes/cg__sports_4x.png"),
    os.path.join(ROOT, "verify/render/cg__beach_ntsc.png"),
]

INDEX_HTML = r"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">
<title>台灣高校 戀愛物語 ～ 同級生 ～ (NES)</title>
<style>
  :root{
    --bg:#0b1020; --panel:#141b30; --panel2:#1b2440; --line:rgba(255,255,255,.10);
    --text:#eef2ff; --muted:#93a0c4; --accent:#7c9cff; --accent2:#ffcf5c; --ok:#59d6a4;
  }
  *{box-sizing:border-box}
  body{margin:0;color:var(--text);background:
    radial-gradient(1100px 600px at 85% -10%, rgba(124,156,255,.22), transparent 60%),
    radial-gradient(900px 500px at -10% 10%, rgba(255,207,92,.10), transparent 55%),
    var(--bg);
    font-family:"Noto Sans TC","PingFang TC","Microsoft JhengHei",system-ui,-apple-system,"Segoe UI",sans-serif;}
  header{max-width:960px;margin:0 auto;padding:26px 18px 6px}
  .eyebrow{font-size:12px;letter-spacing:.22em;color:var(--accent2);font-weight:700;margin-bottom:8px}
  h1{margin:0;font-size:clamp(22px,3.4vw,38px);line-height:1.2}
  h1 span{background:linear-gradient(90deg,#9db4ff,#7c9cff 45%,#ffcf5c);-webkit-background-clip:text;background-clip:text;color:transparent}
  .sub{color:var(--muted);margin:8px 0 0;font-size:14px}
  main{max-width:960px;margin:0 auto;padding:14px 18px 40px}
  .stage{background:linear-gradient(180deg,var(--panel),var(--panel2));border:1px solid var(--line);
    border-radius:16px;padding:14px;box-shadow:0 24px 60px rgba(0,0,0,.45)}
  .screenwrap{position:relative;width:100%;aspect-ratio:256/240;background:#000;border-radius:10px;
    overflow:hidden;border:1px solid var(--line)}
  canvas{position:absolute;inset:0;width:100%;height:100%;image-rendering:pixelated;image-rendering:crisp-edges}
  .status{position:absolute;left:10px;top:8px;font-size:11px;color:#cfe0ff;background:rgba(0,0,0,.45);
    padding:3px 8px;border-radius:6px;font-variant-numeric:tabular-nums}
  .bar{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
  button{appearance:none;cursor:pointer;border:1px solid var(--line);background:#222c4a;color:var(--text);
    padding:9px 14px;border-radius:10px;font-size:14px;font-weight:600;transition:.15s}
  button:hover{background:#2c3860;border-color:var(--accent)}
  button.on{background:var(--accent);color:#0b1020;border-color:var(--accent)}
  .help{color:var(--muted);font-size:13px;line-height:1.8;margin-top:14px}
  .help kbd{background:#222c4a;border:1px solid var(--line);border-bottom-width:2px;border-radius:6px;
    padding:1px 7px;font-family:inherit;font-size:12px;color:var(--text)}
  .pads{display:grid;grid-template-columns:repeat(3,64px);grid-template-rows:repeat(3,64px);gap:6px;
    margin:14px auto 0;width:max-content;touch-action:none}
  .pads button{font-size:18px;padding:0;border-radius:14px;opacity:.92}
  .pads .sp{visibility:hidden}
  .pads .a{background:#7c3a3a;border-color:#a24b4b}
  .pads .b{background:#3a5a7c;border-color:#4b76a2}
  .pads .s{background:#5a4b3a;border-color:#8a7452;font-size:12px}
  footer{max-width:960px;margin:0 auto;padding:0 18px 40px;color:var(--muted);font-size:12px}
  a{color:var(--accent)}
  @media (hover:hover){.pads{display:none}}
</style>
</head>
<body>
<header>
  <div class="eyebrow">NES · MMC5 · FLUX 立繪 · 台灣高校</div>
  <h1><span>台灣高校 戀愛物語 ～ 同級生 ～</span></h1>
  <p class="sub">紅白機 (NES) 自製 gal game — 日程/好感度/多女角/事件 CG/圖片回顧。開機預設 <b>手動操作</b>；按 SELECT（或畫面按鈕）可切換 CPU 自動遊玩。</p>
</header>
<main>
  <div class="stage">
    <div class="screenwrap">
      <canvas id="canvas" width="256" height="240"></canvas>
      <div class="status" id="status">載入中…</div>
    </div>
    <div class="bar">
      <button id="btnReset">重新開始</button>
      <button id="btnAuto">CPU 自動遊玩：關</button>
      <button id="btnSound">音效：關</button>
      <button id="btnFull">全螢幕</button>
      <button id="btnSave">存檔</button>
      <button id="btnLoad">讀檔</button>
    </div>
    <div class="help">
      <b>選女角</b>：標題畫面用 <kbd>◀</kbd><kbd>▶</kbd> 選 6 位女角之一，<kbd>X</kbd>=A 開始該路線；
      <kbd>Z</kbd>=B 進入圖片回顧。
      操作：<kbd>方向鍵</kbd> 移動/選擇 &nbsp; <kbd>X</kbd>=A 確認 &nbsp; <kbd>Z</kbd>=B 取消 &nbsp;
      <kbd>Enter</kbd>=START 選單 &nbsp; <kbd>Shift</kbd>=SELECT(切換自動遊玩)。
      手機可用下方虛擬按鈕。<b>本作預設手動操作：標題用 ◀▶ 選女角、A 開始。按 SELECT（或畫面按鈕）才切換成 CPU 自動遊玩；自動中按任一鍵即可接手。</b>
    </div>
    <div class="pads" id="pads">
      <button class="sp"></button><button data-k="up">▲</button><button class="sp"></button>
      <button data-k="left">◀</button><button class="s" data-k="select">SEL</button><button data-k="right">▶</button>
      <button class="b" data-k="b">B</button><button data-k="down">▼</button><button class="a" data-k="a">A</button>
      <button class="s" data-k="start">START</button>
    </div>
  </div>
  <div class="help" id="log" style="margin-top:12px;color:#9fb0d8"></div>
</main>
<footer>
  原始碼 / 工具 / 素材：<a href="https://github.com/yl01inve/nesgalgam001">github.com/yl01inve/nesgalgam001</a>
  · 模擬器核心 <a href="https://github.com/bfirsh/jsnes">jsnes</a> (MIT) · 本頁為 GitHub Pages demo。
</footer>
<script src="jsnes.min.js"></script>
<script>
(function(){
  "use strict";
  var canvas = document.getElementById('canvas');
  var ctx = canvas.getContext('2d', { alpha:false });
  var imageData = ctx.createImageData(256,240);
  var buf32 = new Uint32Array(imageData.data.buffer);
  var statusEl = document.getElementById('status');
  var logEl = document.getElementById('log');

  var nes = null, running = false, fpsT = 0, fpsN = 0, curFps = 0;

  function onFrame(fb){
    for (var i=0;i<256*240;i++) buf32[i] = 0xFF000000 | fb[i];
    ctx.putImageData(imageData,0,0);
    fpsN++;
    var now = performance.now();
    if (now - fpsT >= 1000){ curFps = fpsN; fpsN=0; fpsT=now;
      statusEl.textContent = 'FPS ' + curFps + (nes && nes.rom ? ' · 執行中' : ''); }
  }
  // 音訊（預設關，使用者點「音效」才啟用，避開瀏覽器自動播放限制）
  var audioCtx=null, soundOn=false;
  function onAudioSample(l,r){
    if(!soundOn || !audioCtx) return;
    // jsnes 提供 L/R 取樣；用簡單 buffer 播出
    var n = audioBuf.length;
    if (audioWrite + 2 > n) return;
    audioBuf[audioWrite++] = l; audioBuf[audioWrite++] = r;
  }
  var audioBuf = new Float32Array(4096), audioWrite = 0;
  function pumpAudio(){
    if(soundOn && audioCtx && audioWrite>0){
      var ab = audioCtx.createBuffer(2, audioWrite/2, 44100);
      var ch0 = ab.getChannelData(0), ch1 = ab.getChannelData(1);
      for (var i=0;i<audioWrite/2;i++){ ch0[i]=audioBuf[i*2]; ch1[i]=audioBuf[i*2+1]; }
      var src = audioCtx.createBufferSource(); src.buffer=ab; src.connect(audioCtx.destination); src.start();
      audioWrite=0;
    }
    setTimeout(pumpAudio, 40);
  }

  function newNES(){
    return new jsnes.NES({
      onFrame: onFrame,
      onAudioSample: onAudioSample,
      sampleRate: 44100,
      emulateSound: true
    });
  }

  function toBinaryString(ab){
    var bytes = new Uint8Array(ab), s = '', CH = 0x8000;
    for (var i=0;i<bytes.length;i+=CH) s += String.fromCharCode.apply(null, bytes.subarray(i,i+CH));
    return s;
  }

  function loadROM(){
    statusEl.textContent = '下載 ROM…';
    fetch('nesgalgam001.nes', {cache:'no-store'}).then(function(r){
      if(!r.ok) throw new Error('HTTP '+r.status);
      return r.arrayBuffer();
    }).then(function(ab){
      nes = newNES();
      nes.loadROM(toBinaryString(ab));
      running = true;
      fpsT = performance.now(); fpsN = 0;
      statusEl.textContent = '就緒 · 手動操作';
      logEl.textContent = 'ROM ' + ab.byteLength.toLocaleString() + ' bytes 載入完成。預設手動操作：標題用 ◀▶ 選女角、X=A 開始；按 SELECT 可切換 CPU 自動遊玩。';
      requestAnimationFrame(loop);
    }).catch(function(e){
      statusEl.textContent = '載入失敗';
      logEl.textContent = '無法載入 ROM：' + e + '（請確認與 index.html 同目錄有 nesgalgam001.nes）';
    });
  }

  var last = 0, acc = 0;
  function loop(){
    if(!running) return;
    var now = performance.now();
    if(!last) last = now;
    acc += (now - last)/1000; last = now;
    if (acc > 0.25) acc = 0.25;
    if (acc >= 1/60){
      acc -= 1/60;
      try { nes.frame(); } catch(e){ statusEl.textContent='當機: '+e; running=false; return; }
    }
    requestAnimationFrame(loop);
  }

  // ---- 輸入 ----
  var KEYMAP = {38:'BUTTON_UP',40:'BUTTON_DOWN',37:'BUTTON_LEFT',39:'BUTTON_RIGHT',
    88:'BUTTON_A',90:'BUTTON_B',13:'BUTTON_START',16:'BUTTON_SELECT'};
  // jsnes button constants are numeric (BUTTON_A=0..BUTTON_RIGHT=7); map the
  // string names used by KEYMAP/PADS before handing them to buttonDown/Up.
  function bcode(b){ return jsnes.Controller[b]; }
  function press(b){ var v=bcode(b); if(nes && v!==undefined) nes.buttonDown(1, v); }
  function release(b){ var v=bcode(b); if(nes && v!==undefined) nes.buttonUp(1, v); }
  window.addEventListener('keydown', function(e){
    var b = KEYMAP[e.keyCode]; if(!b) return; e.preventDefault(); press(b);
  }, false);
  window.addEventListener('keyup', function(e){
    var b = KEYMAP[e.keyCode]; if(!b) return; e.preventDefault(); release(b);
  }, false);

  var PADS = {up:'BUTTON_UP',down:'BUTTON_DOWN',left:'BUTTON_LEFT',right:'BUTTON_RIGHT',
    a:'BUTTON_A',b:'BUTTON_B',start:'BUTTON_START',select:'BUTTON_SELECT'};
  Array.prototype.forEach.call(document.querySelectorAll('#pads button[data-k]'), function(el){
    var b = PADS[el.getAttribute('data-k')];
    function dn(e){ e.preventDefault(); press(b); }
    function up(e){ e.preventDefault(); release(b); }
    el.addEventListener('touchstart',dn); el.addEventListener('touchend',up);
    el.addEventListener('mousedown',dn); el.addEventListener('mouseup',up); el.addEventListener('mouseleave',up);
  });

  // ---- 按鈕 ----
  document.getElementById('btnReset').addEventListener('click', function(){ loadROM(); });
  document.getElementById('btnAuto').addEventListener('click', function(){
    if(!nes) return; nes.buttonDown(1, bcode('BUTTON_SELECT')); setTimeout(function(){ nes.buttonUp(1, bcode('BUTTON_SELECT')); },80);
    var on = this.classList.toggle('on');
    this.textContent = 'CPU 自動遊玩：' + (on ? '開' : '關');
  });
  document.getElementById('btnSound').addEventListener('click', function(){
    soundOn = !soundOn; this.classList.toggle('on', soundOn);
    this.textContent = '音效：' + (soundOn ? '開' : '關');
    if(soundOn && !audioCtx){ try{ audioCtx = new (window.AudioContext||window.webkitAudioContext)(); pumpAudio(); }catch(e){} }
  });
  document.getElementById('btnFull').addEventListener('click', function(){
    var el = document.querySelector('.screenwrap');
    if(document.fullscreenElement) document.exitFullscreen();
    else if(el.requestFullscreen) el.requestFullscreen();
  });
  document.getElementById('btnSave').addEventListener('click', function(){
    if(!nes || !nes.toJSON) return; try{ localStorage.setItem('nesgalgam001_save', JSON.stringify(nes.toJSON())); logEl.textContent='已存檔。'; }catch(e){ logEl.textContent='存檔失敗：'+e; }
  });
  document.getElementById('btnLoad').addEventListener('click', function(){
    if(!nes || !nes.fromJSON) return; var s = localStorage.getItem('nesgalgam001_save');
    if(!s){ logEl.textContent='沒有存檔。'; return; }
    try{ nes.fromJSON(JSON.parse(s)); logEl.textContent='已讀檔。'; }catch(e){ logEl.textContent='讀檔失敗：'+e; }
  });

  loadROM();
})();
</script>
</body>
</html>
"""


def first_existing(paths):
    for p in paths:
        if os.path.exists(p):
            return p
    return None


def main():
    os.makedirs(DOCS, exist_ok=True)
    rom_src = os.path.join(ROOT, "nesgalgam001.nes")
    if not os.path.exists(rom_src):
        rom_src = os.path.join(ROOT, "build", "nesgalgam001.nes")
    if not os.path.exists(rom_src):
        print("ERROR: no ROM found", file=sys.stderr)
        return 1

    shutil.copyfile(rom_src, os.path.join(DOCS, "nesgalgam001.nes"))

    js = first_existing(JSNES_CANDIDATES)
    if not js:
        print("ERROR: jsnes.min.js not found", file=sys.stderr)
        return 1
    shutil.copyfile(js, os.path.join(DOCS, "jsnes.min.js"))

    lic = first_existing(LICENSE_CANDIDATES)
    if lic:
        shutil.copyfile(lic, os.path.join(DOCS, "jsnes-LICENSE.txt"))
    else:
        with open(os.path.join(DOCS, "jsnes-LICENSE.txt"), "w") as f:
            f.write("jsnes is distributed under the MIT License. "
                    "See https://github.com/bfirsh/jsnes/blob/master/LICENSE\n")

    cover = first_existing(COVER_CANDIDATES)
    if cover:
        shutil.copyfile(cover, os.path.join(DOCS, "cover.png"))

    with open(os.path.join(DOCS, "index.html"), "w", encoding="utf-8") as f:
        f.write(INDEX_HTML)

    # 雙版本（NES + Game Boy）網頁與 Game Boy 模擬器資產。網頁原始碼在
    # gameboy/web/；若存在則覆蓋上面產生的 NES-only 頁面。
    WEB_SRC = os.path.join(ROOT, "gameboy", "web")
    web_index = os.path.join(WEB_SRC, "index.html")
    gb_copied = False
    if os.path.exists(web_index):
        shutil.copyfile(web_index, os.path.join(DOCS, "index.html"))
        for name in ("wasmboy.wasm.umd.js", "wasmboy-LICENSE.txt"):
            src = os.path.join(WEB_SRC, name)
            if os.path.exists(src):
                shutil.copyfile(src, os.path.join(DOCS, name))
        gb_src = os.path.join(ROOT, "nesgalgam001.gb")
        if not os.path.exists(gb_src):
            gb_src = os.path.join(ROOT, "gameboy", "build", "nesgalgam001.gb")
        if os.path.exists(gb_src):
            shutil.copyfile(gb_src, os.path.join(DOCS, "nesgalgam001.gb"))
            gb_copied = True
        else:
            print("WARNING: Game Boy ROM not found; run gameboy/tools/build_gb.py",
                  file=sys.stderr)

    # Bypass GitHub Pages' legacy Jekyll build (this is a plain static site).
    open(os.path.join(DOCS, ".nojekyll"), "w").close()

    rom_size = os.path.getsize(os.path.join(DOCS, "nesgalgam001.nes"))
    print("docs/ built: index.html, nesgalgam001.nes (%d bytes), jsnes.min.js%s%s%s"
          % (rom_size,
             ", jsnes-LICENSE.txt" if os.path.exists(os.path.join(DOCS, "jsnes-LICENSE.txt")) else "",
             ", cover.png" if os.path.exists(os.path.join(DOCS, "cover.png")) else "",
             ", nesgalgam001.gb + wasmboy (dual-version)" if gb_copied else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
