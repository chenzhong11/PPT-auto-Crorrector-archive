# -*- coding: utf-8 -*-
"""生成自包含网页校正工具：嵌入指定图片缩略图 + 当前检测框，
用户拖动四角到真实屏边，导出 full-res 坐标 JSON 供 apply_manual.py 重矫正。
用法: python make_correction.py
输出: correction/correction.html  (双击用浏览器打开即可)
"""
import cv2, json, os, base64, glob, numpy as np
from natsort import natsorted

ROOT = os.path.dirname(os.path.abspath(__file__))
INPUT = os.path.join(ROOT, "input_dir")
SEL = os.path.join(ROOT, "select_boxes.json")
OUTDIR = os.path.join(ROOT, "correction")
os.makedirs(OUTDIR, exist_ok=True)

THUMB_W = 1100  # 缩略图最大宽度(px)

# 需要手动核对的图片(用户点名 2/3/4/75，索引 1/2/3/74)
FLAG_IDX = [1, 2, 3, 74]

paths = natsorted(glob.glob(os.path.join(INPUT, "*.jpg")))
boxes = json.load(open(SEL, encoding="utf-8"))
name2idx = {b[0]: i for i, b in enumerate(boxes)}

items = []
for idx in FLAG_IDX:
    fn, quad = boxes[idx]
    imgp = os.path.join(INPUT, fn)
    img = cv2.imdecode(np.fromfile(imgp, dtype=np.uint8), cv2.IMREAD_COLOR)  # 中文路径绕过
    H, W = img.shape[:2]
    scale = THUMB_W / W
    tw, th = THUMB_W, int(H * scale)
    thumb = cv2.resize(img, (tw, th), interpolation=cv2.INTER_AREA)
    _, buf = cv2.imencode(".jpg", thumb, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
    b64 = base64.b64encode(buf).decode("ascii")
    # 当前框缩到缩略图坐标
    quad_t = [[round(p[0] * scale, 1), round(p[1] * scale, 1)] for p in quad]
    items.append({"fn": fn, "b64": b64, "tw": tw, "th": th, "scale": scale, "quad": quad_t})

html = """<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PPT 屏框手动校正</title>
<style>
 body{font-family:system-ui,"Microsoft YaHei",sans-serif;background:#f5f4ed;color:#1B365D;margin:0;padding:20px}
 h1{font-size:20px;margin:0 0 6px}
 p.note{font-size:13px;color:#555;margin:0 0 18px;line-height:1.6}
 .card{border:1px solid #ccc;border-radius:10px;background:#fff;padding:14px;margin:0 0 20px;box-shadow:0 1px 4px rgba(0,0,0,.06)}
 .card h2{font-size:15px;margin:0 0 10px;font-family:monospace}
 canvas{border:1px solid #ddd;border-radius:6px;cursor:crosshair;display:block;max-width:100%}
 .hint{font-size:12px;color:#888;margin-top:8px}
 #bar{position:sticky;top:0;background:#1B365D;color:#fff;padding:12px 18px;display:flex;gap:12px;align-items:center;border-radius:8px;margin-bottom:18px}
 button{background:#c9a14a;color:#1B365D;border:0;border-radius:6px;padding:8px 16px;font-size:14px;font-weight:600;cursor:pointer}
 button.sec{background:#e7e3d6;color:#1B365D}
 textarea{width:100%;height:120px;margin-top:14px;font-family:monospace;font-size:12px;border:1px solid #ccc;border-radius:6px;padding:8px;box-sizing:border-box}
</style></head><body>
<h1>PPT 屏框手动校正</h1>
<p class="note">下列图片自动检测把框画得过大（含了屏外无关信息）。请拖动每个图上 <b>4 个黄点</b>（左上→右上→右下→左下）
到真实投影屏的四角，使其刚好罩住幻灯片内容、不带入墙面/桌面。调好后点底部「导出 JSON」，
把文本框里的坐标发给我，我来重做透视矫正。<span style="color:#b00">不要缩放浏览器，直接拖即可。</span></p>
<div id="bar">
 <button onclick="exportAll()">导出 JSON</button>
 <button class="sec" onclick="resetAll()">全部重置为自动框</button>
 <span id="status" style="font-size:13px;opacity:.85"></span>
</div>
<div id="cards"></div>
<textarea id="out" placeholder="导出的坐标会出现在这里，复制给我即可"></textarea>
<script>
const DATA = __DATA__;
const R=9; // 把手半径
const cards=document.getElementById('cards');
const state={}; // fn -> [[x,y]x4]
DATA.forEach((it,idx)=>{
  state[it.fn]=it.quad.map(p=>p.slice());
  const card=document.createElement('div'); card.className='card';
  const h=document.createElement('h2'); h.textContent=(idx+1)+'. '+it.fn; card.appendChild(h);
  const cv=document.createElement('canvas'); cv.width=it.tw; cv.height=it.th;
  cv.dataset.fn=it.fn; card.appendChild(cv);
  const hint=document.createElement('div'); hint.className='hint';
  hint.textContent='拖动 4 个黄点对齐真实屏四角（顺序：左上、右上、右下、左下）'; card.appendChild(hint);
  cards.appendChild(card);
  draw(cv,it);
  bindDrag(cv,it);
});
function draw(cv,it){
  const ctx=cv.getContext('2d');
  const img=new Image(); img.onload=()=>{ ctx.drawImage(img,0,0);
    const q=state[it.fn];
    // 屏框多边形
    ctx.strokeStyle='#c9a14a'; ctx.lineWidth=3; ctx.beginPath();
    q.forEach((p,i)=>{ i?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1]); }); ctx.closePath(); ctx.stroke();
    // 四角把手
    const labels=['左上','右上','右下','左下'];
    q.forEach((p,i)=>{ ctx.fillStyle='#ffd24a'; ctx.strokeStyle='#1B365D'; ctx.lineWidth=2;
      ctx.beginPath(); ctx.arc(p[0],p[1],R,0,7); ctx.fill(); ctx.stroke();
      ctx.fillStyle='#1B365D'; ctx.font='12px sans-serif'; ctx.fillText(labels[i],p[0]+R+2,p[1]-R); });
  };
  img.src='data:image/jpeg;base64,'+it.b64;
}
function bindDrag(cv,it){
  let drag=-1;
  function pos(e){ const r=cv.getBoundingClientRect();
    const sx=cv.width/r.width, sy=cv.height/r.height;
    return [(e.clientX-r.left)*sx,(e.clientY-r.top)*sy]; }
  cv.addEventListener('mousedown',e=>{ const m=pos(e);
    state[it.fn].forEach((p,i)=>{ if(Math.hypot(p[0]-m[0],p[1]-m[1])<R+6) drag=i; });
    if(drag>=0){ e.preventDefault(); } });
  cv.addEventListener('mousemove',e=>{ if(drag<0)return; const m=pos(e);
    state[it.fn][drag]=[Math.max(0,Math.min(cv.width,m[0])),Math.max(0,Math.min(cv.height,m[1]))];
    redraw(cv,it); });
  window.addEventListener('mouseup',()=>{ drag=-1; });
  // 触摸支持
  cv.addEventListener('touchstart',e=>{ const t=e.touches[0]; const m=pos(t);
    state[it.fn].forEach((p,i)=>{ if(Math.hypot(p[0]-m[0],p[1]-m[1])<R+10) drag=i; }); },{passive:true});
  cv.addEventListener('touchmove',e=>{ if(drag<0)return; e.preventDefault(); const t=e.touches[0]; const m=pos(t);
    state[it.fn][drag]=[Math.max(0,Math.min(cv.width,m[0])),Math.max(0,Math.min(cv.height,m[1]))];
    redraw(cv,it); },{passive:false});
  cv.addEventListener('touchend',()=>{ drag=-1; });
}
function redraw(cv,it){ // 仅重绘，不重建 Image
  const ctx=cv.getContext('2d'); ctx.clearRect(0,0,cv.width,cv.height);
  const img=new Image(); img.onload=()=>{ ctx.drawImage(img,0,0);
    const q=state[it.fn];
    ctx.strokeStyle='#c9a14a'; ctx.lineWidth=3; ctx.beginPath();
    q.forEach((p,i)=>{ i?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1]); }); ctx.closePath(); ctx.stroke();
    const labels=['左上','右上','右下','左下'];
    q.forEach((p,i)=>{ ctx.fillStyle='#ffd24a'; ctx.strokeStyle='#1B365D'; ctx.lineWidth=2;
      ctx.beginPath(); ctx.arc(p[0],p[1],R,0,7); ctx.fill(); ctx.stroke();
      ctx.fillStyle='#1B365D'; ctx.font='12px sans-serif'; ctx.fillText(labels[i],p[0]+R+2,p[1]-R); });
  }; img.src='data:image/jpeg;base64,'+it.b64;
}
function exportAll(){
  const out={};
  DATA.forEach(it=>{ const s=it.scale; out[it.fn]=state[it.fn].map(p=>[Math.round(p[0]/s),Math.round(p[1]/s)]); });
  const txt=JSON.stringify(out,null,2);
  document.getElementById('out').value=txt;
  const blob=new Blob([txt],{type:'application/json'});
  const a=document.createElement('a'); a.href=URL.createObjectURL(blob);
  a.download='manual_boxes.json'; a.click();
  document.getElementById('status').textContent='已导出 '+Object.keys(out).length+' 张，复制文本框内容发给我即可';
}
function resetAll(){ DATA.forEach(it=>{ state[it.fn]=it.quad.map(p=>p.slice());
  const cv=document.querySelector('canvas[data-fn="'+it.fn+'"]'); redraw(cv,it); });
  document.getElementById('status').textContent='已重置为自动检测框';
}
</script></body></html>
"""
html = html.replace("__DATA__", json.dumps(items, ensure_ascii=False))
outp = os.path.join(OUTDIR, "correction.html")
with open(outp, "w", encoding="utf-8") as f:
    f.write(html)
print("生成:", outp, "图片数:", len(items))
for it in items:
    print("  ", it["fn"], "scale=%.3f" % it["scale"])
