"""Single-file HTML + TXT renderer driven by config.sections.

The HTML is fully self-contained: CSS/JS are inlined, there are no external
fonts/images/scripts. Two themes are built in: "paper" (retro newspaper) and
"dark" (dark intelligence brief).
"""
from __future__ import annotations

import html
import json
import re
from datetime import datetime
from pathlib import Path

from .config import data_dir, sections as cfg_sections

TYPE_CLASS = {'事实': 'tag-fact', '评论': 'tag-opinion', '传闻': 'tag-rumor'}
CONF_CLASS = {'高': 'conf-high', '中': 'conf-mid', '低': 'conf-low'}
CONF_PCT = {'高': 92, '中': 68, '低': 35}
WEEKDAYS = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
THEME_STAT_COLORS = {
    'paper': {'picked': '#9c2b1b', 'raw': '#1c3f6e', 'fail_ok': '#4a6b28', 'fail_bad': '#a3231a', 'quality': '#8a6414'},
    'dark': {'picked': '#ff6b35', 'raw': '#54a8ff', 'fail_ok': '#85cc74', 'fail_bad': '#ff5d5d', 'quality': '#f6bc4d'},
}
DEFAULT_THEME = 'paper'


def _section_meta(cfg):
    """section key -> display metadata, ordered as configured."""
    meta = {}
    for s in cfg_sections(cfg):
        meta[s['key']] = {
            'name': s['name'], 'nav': s['nav'], 'emoji': s['emoji'],
            'color': s['color'], 'paper_color': s['paper_color'],
            'numbered': bool(s.get('numbered', False)),
        }
    return meta


# ══════════════════════════════════════════════════════════
# 文本工具
# ══════════════════════════════════════════════════════════
def esc(text: str) -> str:
    """转义后把 **x** 变成 <b>x</b>（唯一允许的内联标记）。"""
    text = html.escape(str(text or ''), quote=True)
    text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
    return text


def legal_url(url: str | None) -> str:
    url = str(url or '').strip()
    if not url:
        return ''
    if url.lower().startswith(('http://', 'https://')):
        return url
    return ''   # 禁用 javascript: 等一切非 http(s) 链接


def norm_sources(item) -> list:
    """兼容 sources=[{name,url}] / sources=["路透"] / source="路透"。"""
    raw = item.get('sources') or item.get('source') or []
    if isinstance(raw, str):
        raw = [s.strip() for s in re.split(r'[/、|]', raw) if s.strip()]
    out = []
    for s in raw:
        if isinstance(s, str):
            out.append({'name': s, 'url': ''})
        elif isinstance(s, dict) and s.get('name'):
            out.append({'name': str(s['name']), 'url': legal_url(s.get('url'))})
    return out


# ══════════════════════════════════════════════════════════
# JSON 校验（缺失必填字段 → 警告但不停机；结构性错误 → 报错退出）
# ══════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════
# HTML 渲染
# ══════════════════════════════════════════════════════════
CSS = """
*,*::before,*::after{box-sizing:border-box}
:root{
  --bg:#0c0f14;--surface:rgba(255,255,255,.035);--line:rgba(255,255,255,.10);
  --line-hi:rgba(255,255,255,.20);--text:#eef2f7;--text2:#a8b4c2;--text3:#707c8a;
  --orange:#ff6b35;--blue:#54a8ff;--gold:#f6bc4d;--cyan:#45d6b0;--green:#85cc74;--purple:#a78bfa;
  --up:#ff5d5d;--down:#5fc98f;--warn:#ffc14d;
  --radius:14px;
}
html{scroll-behavior:smooth}
body{
  margin:0;padding:0;background-color:var(--bg);color:var(--text);
  font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Segoe UI",Roboto,Helvetica,Arial,sans-serif;
  font-size:14px;line-height:1.65;-webkit-font-smoothing:antialiased;
  background-image:
    radial-gradient(1200px 600px at 85% -10%,#1a2230 0%,#0c0f14 55%),
    radial-gradient(900px 500px at -10% 20%,#1c1712 0%,#0c0f14 50%);
  background-attachment:fixed;
  overflow-x:hidden;
}
.wrap{max-width:1080px;margin:0 auto;padding:26px 20px 40px}
a{color:var(--blue);text-decoration:none}
a:hover{text-decoration:underline}
a:focus-visible{outline:2px solid var(--blue);outline-offset:2px;border-radius:3px}
b{color:var(--text);font-weight:600}
/* 长串/长 URL 一律断行，杜绝横向溢出 */
h1,h2,h3,p,li,div,span,footer{overflow-wrap:break-word;word-break:break-word}
.foot a,.src a{word-break:break-all}

/* ── Header ────────────────────────────── */
header.top{padding-bottom:16px}
.topline{height:3px;border-radius:2px;background:linear-gradient(90deg,var(--orange) 0%,#ff8a5c 35%,var(--blue) 100%);margin-top:18px}
.brand{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.logo{width:46px;height:46px;flex:0 0 46px}
.brand .txt{min-width:0}
h1.title{
  margin:0;font-size:23px;line-height:1.2;letter-spacing:.5px;font-weight:800;
  background:linear-gradient(92deg,#fff 0%,#ffd9c6 45%,#bfe0ff 100%);
  -webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;
}
.sub{font-size:10.5px;letter-spacing:2.4px;text-transform:uppercase;color:var(--text3);margin-top:3px}
.headright{margin-left:auto;text-align:right;font-size:11.5px;color:var(--text2)}
.datepill{display:inline-block;padding:5px 13px;border:1px solid var(--line);border-radius:999px;
  background:var(--surface);color:var(--text);font-weight:600;font-size:12.5px;letter-spacing:.4px}
.headright .meta{margin-top:7px;color:var(--text3);line-height:1.9}
.headright .meta span{white-space:nowrap}

/* ── 导航 ─────────────────────────────── */
nav.pills{display:flex;flex-wrap:wrap;gap:8px;margin:20px 0 6px}
nav.pills a{
  display:inline-flex;align-items:center;gap:6px;padding:6px 13px;border-radius:999px;
  border:1px solid var(--line);background:var(--surface);color:var(--text2);
  font-size:12.5px;font-weight:600;transition:transform .18s ease,color .18s ease,border-color .18s ease,background .18s ease;
}
nav.pills a:hover{transform:translateY(-2px);color:var(--c);border-color:var(--c);background:rgba(255,255,255,.06);text-decoration:none}
nav.pills a:focus-visible{outline:2px solid var(--c);outline-offset:2px}

/* ── 统计条 ───────────────────────────── */
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:18px 0 6px}
.stat{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:13px 15px;
  transition:transform .18s ease,box-shadow .18s ease,border-color .18s ease}
.stat:hover{transform:translateY(-2px);box-shadow:0 10px 30px rgba(0,0,0,.35);border-color:var(--line-hi)}
.stat .k{font-size:11px;color:var(--text3);letter-spacing:.6px}
.stat .v{font-size:24px;font-weight:800;line-height:1.25;color:var(--c)}
.stat .u{font-size:11px;color:var(--text3);margin-left:3px;font-weight:500}

/* ── 板块 ─────────────────────────────── */
section.block{margin-top:34px;scroll-margin-top:16px}
.sec-head{display:flex;align-items:center;gap:9px;margin-bottom:6px}
.sec-head .dot{width:9px;height:9px;border-radius:50%;background:var(--c);flex:0 0 9px;
  box-shadow:0 0 0 4px rgba(255,255,255,.08)}
.sec-head h2{margin:0;font-size:16.5px;font-weight:700;letter-spacing:.3px;color:var(--text)}
.sec-head .cnt{margin-left:auto;font-size:11px;color:var(--text3)}
.sec-line{height:2px;border-radius:2px;margin-bottom:16px;
  background:linear-gradient(90deg,var(--c) 0%,rgba(255,255,255,.06) 100%)}

/* ── 价格条 ───────────────────────────── */
.prices{display:grid;grid-template-columns:repeat(auto-fit,minmax(168px,1fr));gap:12px;margin-bottom:16px}
.price{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:13px 15px;
  transition:transform .18s ease,box-shadow .18s ease,border-color .18s ease}
.price:hover{transform:translateY(-2px);box-shadow:0 10px 30px rgba(0,0,0,.35);border-color:var(--line-hi)}
.price .pn{font-size:11.5px;color:var(--text3);letter-spacing:.4px}
.price .pv{font-size:25px;font-weight:800;line-height:1.2;margin-top:3px}
.price .pv .pu{font-size:11px;font-weight:500;color:var(--text3);margin-left:4px}
.price .pc{font-size:12px;font-weight:700;margin-top:2px}
.price .pnote{font-size:11.5px;color:var(--text3);margin-top:5px;line-height:1.55}
.pv.up,.pc.up{color:var(--up)}
.pv.down,.pc.down{color:var(--down)}
.pv.flat,.pc.flat{color:var(--text)}

/* ── 新闻卡片 ─────────────────────────── */
.card{background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);
  padding:16px 18px;margin-bottom:13px;
  transition:transform .18s ease,box-shadow .18s ease,border-color .18s ease}
.card:hover{transform:translateY(-2px);box-shadow:0 10px 30px rgba(0,0,0,.35);border-color:var(--line-hi)}
.card h3{margin:0 0 8px;font-size:15.5px;font-weight:700;line-height:1.5;color:#fff}
.card p.body{margin:0;font-size:13.5px;line-height:1.75;color:var(--text2)}
.card ul.pts{margin:8px 0 0;padding-left:19px;color:var(--text2);font-size:13px}
.card ul.pts li{margin:3px 0}
.tags{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-top:11px}
.tag{font-size:10.5px;font-weight:700;letter-spacing:.5px;padding:2.5px 9px;border-radius:999px;
  border:1px solid transparent;line-height:1.7}
.tag-fact{color:#5fc98f;background:rgba(95,201,143,.12);border-color:rgba(95,201,143,.42)}
.tag-opinion{color:var(--blue);background:rgba(84,168,255,.12);border-color:rgba(84,168,255,.42)}
.tag-rumor{color:var(--up);background:rgba(255,93,93,.12);border-color:rgba(255,93,93,.45)}
.conf-high{color:#5fc98f;background:rgba(95,201,143,.10);border-color:rgba(95,201,143,.35)}
.conf-mid{color:var(--warn);background:rgba(255,193,77,.10);border-color:rgba(255,193,77,.38)}
.conf-low{color:var(--up);background:rgba(255,93,93,.10);border-color:rgba(255,93,93,.38)}
.src{font-size:11px;color:var(--text3);border:1px solid var(--line);border-radius:999px;padding:2.5px 9px}
.src a{color:var(--text3)}
.src a:hover{color:var(--blue)}
.hl{margin-top:12px;padding:10px 13px 10px 14px;border-left:3px solid var(--orange);border-radius:0 8px 8px 0;
  background:linear-gradient(90deg,rgba(255,107,53,.16) 0%,rgba(255,107,53,.02) 100%);
  font-size:13px;line-height:1.7;color:#ffd9c6}
.hl .lb{color:var(--orange);font-weight:700}
.note{margin-top:9px;font-size:11.5px;color:var(--text3);line-height:1.65}
.foot{margin-top:11px;font-size:11px;color:var(--text3);line-height:1.7}
.foot a{color:var(--text3);text-decoration:underline;text-decoration-color:rgba(255,255,255,.2)}
.foot a:hover{color:var(--blue)}

/* ── 页脚 ─────────────────────────────── */
footer.bot{margin-top:38px;padding-top:16px;border-top:1px solid var(--line);
  font-size:11.5px;color:var(--text3);line-height:2}
footer.bot .ver{margin-top:4px;color:#5a6674}

/* ── 响应式 ───────────────────────────── */
@media (max-width:640px){
  .wrap{padding:18px 14px 30px}
  .brand{gap:11px}
  h1.title{font-size:19px}
  .logo{width:38px;height:38px;flex-basis:38px}
  .headright{margin-left:0;text-align:left;width:100%}
  .stats{grid-template-columns:repeat(2,1fr)}
  .prices{grid-template-columns:1fr}
  .card{padding:14px 15px}
  .card h3{font-size:14.5px}
}
@media (prefers-reduced-motion:reduce){
  html{scroll-behavior:auto}
  *,*::before,*::after{transition:none!important;animation:none!important}
  .card:hover,.stat:hover,.price:hover,nav.pills a:hover{transform:none!important}
}

/* ── 打印 ─────────────────────────────── */
@media print{
  body{background:#fff!important;background-image:none!important;color:#111!important;font-size:11.5pt}
  .wrap{max-width:100%;padding:0}
  nav.pills{display:none!important}
  .topline{display:none}
  h1.title{background:none!important;-webkit-text-fill-color:#000!important;color:#000!important}
  .sub,.headright .meta,.stat .k,.stat .u,.price .pn,.price .pnote,.note,.foot,.card p.body,
  footer.bot,.sec-head .cnt,.card ul.pts{color:#333!important}
  .headright{color:#333!important}
  .datepill{background:#fff!important;border:1px solid #999!important;color:#000!important}
  .sec-head h2{color:#000!important}
  .card h3{color:#000!important}
  b{color:#000!important}
  .brand .logo{display:none}
  .sec-line{background:#bbb!important;height:1px}
  .stat,.price,.card,footer.bot,.hl{
    background:#fff!important;background-image:none!important;border:1px solid #d5d5d5!important;
    box-shadow:none!important;color:#111!important;
  }
  .hl{border-left:4px solid #ff6b35!important}
  .hl,.hl .lb{color:#8a3413!important}
  .card,.price{break-inside:avoid;page-break-inside:avoid}
  .prices{grid-template-columns:1fr 1fr}
  .tag,.src{border-color:#bbb!important;color:#333!important;background:#f4f4f4!important}
  a{color:#0a4c8a!important}
  .sec-head .dot{box-shadow:none!important}
}
"""

# ══════════════════════════════════════════════════════════
# 主题：复古报纸（paper）覆盖层
# 只覆盖 CSS 变量 + 少量结构规则，不改 DOM 结构。
# 关键：同特异性下本层置于基线 CSS 之后 → 生效；打印仍走基线白色段。
# ══════════════════════════════════════════════════════════
PAPER_CSS = """
:root{
  --bg:#efe6d3;--surface:#fbf6e9;--line:#d3c5aa;--line-hi:#8d7f66;
  --text:#1c1a16;--text2:#443d33;--text3:#7a6e5c;
  --orange:#9c2b1b;--blue:#1c3f6e;--gold:#8a6414;--cyan:#155e52;--green:#4a6b28;--purple:#6b3a63;
  --up:#a3231a;--down:#1f6b3f;--warn:#8a6414;
  --radius:0px;
}
body{
  font-family:Georgia,"Times New Roman","Songti SC","Source Han Serif SC","Noto Serif CJK SC","Noto Serif SC",SimSun,"PingFang SC",serif;
  background-color:var(--bg);color:var(--text);font-size:14.5px;line-height:1.8;
  background-image:
    repeating-linear-gradient(0deg,rgba(122,104,72,.04) 0 1px,transparent 1px 4px),
    radial-gradient(1100px 620px at 50% -12%,#fbf5e8 0%,#efe6d3 62%);
  background-attachment:fixed;
}
.wrap{max-width:1000px;padding:28px 26px 44px}
a{color:var(--blue)}
a:focus-visible{outline:2px solid var(--blue)}
b{color:#141210;font-weight:700}

/* ── 报头 ── */
header.top{padding-bottom:12px}
header.top::before{
  content:"Morning Edition";display:block;text-align:center;
  font-size:9.5px;letter-spacing:5px;text-transform:uppercase;color:#8d7f66;
  border-bottom:1px solid #d8cab0;padding-bottom:7px;margin-bottom:16px;
}
.brand{gap:16px;align-items:flex-end;flex-wrap:wrap;border-bottom:3px double #1c1a16;padding-bottom:13px}
h1.title{
  font-size:31px;font-weight:700;letter-spacing:3px;line-height:1.15;color:#1c1a16;
  background:none;-webkit-text-fill-color:#1c1a16;
}
.sub{font-size:9.5px;letter-spacing:3.4px;color:#8d7f66;margin-top:5px}
.headright{margin-left:auto;text-align:right;color:#443d33;border-left:1px solid var(--line);padding-left:16px}
.datepill{
  border:0;border-top:2px solid #1c1a16;border-bottom:1px solid #1c1a16;border-radius:0;
  background:none;padding:6px 2px 4px;font-weight:700;letter-spacing:1.2px;font-size:12.5px;color:#1c1a16;
}
.headright .meta{margin-top:6px;color:#7a6e5c;font-size:11px;line-height:1.85}
.topline{height:0;border-top:3px solid #1c1a16;border-bottom:1px solid #1c1a16;border-radius:0;background:none;margin-top:14px}

/* ── 栏目导航 ── */
nav.pills{gap:7px;margin:16px 0 4px}
nav.pills a{
  border-radius:2px;border:1px solid #c3b494;background:#f7f1e1;color:#443d33;
  font-weight:700;letter-spacing:.5px;
}
nav.pills a:hover{transform:none;background:#fffdf6;border-color:#1c1a16;color:#1c1a16;
  box-shadow:inset 0 -2px 0 var(--c);text-decoration:none}

/* ── 统计条 ── */
.stats{gap:12px;margin:16px 0 4px}
.stat{border-radius:0;background:#f7f1e1;border:1px solid var(--line);border-top:3px solid var(--c)}
.stat:hover{transform:none;box-shadow:none;border-color:var(--line-hi);border-top-color:var(--c)}
.stat .k{font-size:10.5px;letter-spacing:1.6px;text-transform:uppercase;color:#8d7f66}
.stat .v{font-family:Georgia,"Times New Roman",serif;font-weight:700;font-size:26px;color:var(--c)}

/* ── 栏目 ── */
section.block{margin-top:32px}
.sec-head{gap:10px;margin-bottom:5px}
.sec-head .dot{width:10px;height:10px;border-radius:0;background:var(--c);box-shadow:none;transform:rotate(45deg)}
.sec-head h2{font-size:20px;font-weight:700;letter-spacing:1.6px;color:#1c1a16}
.sec-head .cnt{margin-left:auto;font-size:11px;color:#8d7f66;font-style:italic;letter-spacing:.5px}
.sec-line{height:0;border-top:3px double var(--c);border-radius:0;background:none;margin-bottom:16px}

/* ── 价格条（金融版价格表感）── */
.price{border-radius:0;background:#f7f1e1;border:1px solid var(--line);border-top:3px solid #1c1a16}
.price:hover{transform:none;box-shadow:none;border-color:var(--line-hi);border-top-color:#1c1a16}
.price .pn{font-size:10.5px;letter-spacing:1.4px;text-transform:uppercase;color:#8d7f66}
.price .pv{font-family:Georgia,"Times New Roman",serif;font-weight:700;font-size:26px}
.price .pc{font-weight:700;letter-spacing:.3px}
.price .pnote{color:#7a6e5c;font-style:italic}
.pv.up,.pc.up{color:var(--up)}
.pv.down,.pc.down{color:var(--down)}

/* ── 新闻卡片：直角、左侧栏目色带、纸面 ── */
.card{
  border-radius:0;background:#fbf6e9;border:1px solid var(--line);
  border-left:3px solid var(--c);padding:15px 18px 14px;
}
.card:hover{transform:none;box-shadow:none;background:#fffdf6;border-color:var(--line-hi);border-left-color:var(--c)}
.card h3{font-size:16.5px;font-weight:700;letter-spacing:.3px;line-height:1.45;color:#141210}
.card p.body{font-size:14px;line-height:1.85;color:#443d33;text-align:justify;text-justify:inter-ideograph}
.card ul.pts{color:#443d33;font-size:13.5px}

/* ── 标签：方角墨框胶囊 ── */
.tag{border-radius:2px;font-size:10px;letter-spacing:1px;padding:2px 7px;background:transparent}
.tag-fact{color:#1f6b3f;background:rgba(31,107,63,.07);border-color:#1f6b3f}
.tag-opinion{color:#1c3f6e;background:rgba(28,63,110,.07);border-color:#1c3f6e}
.tag-rumor{color:#a3231a;background:rgba(163,35,26,.07);border-color:#a3231a}
.conf-high{color:#1f6b3f;background:rgba(31,107,63,.06);border-color:#5c9b78}
.conf-mid{color:#8a6414;background:rgba(138,100,20,.08);border-color:#b08c33}
.conf-low{color:#a3231a;background:rgba(163,35,26,.06);border-color:#c07268}
.src{border-radius:2px;color:#7a6e5c;background:#f4ecda;border-color:var(--line);font-style:italic}
.src a{color:#7a6e5c}
.src a:hover{color:#9c2b1b}

/* ── 看点块：米黄纸 + 红竖条 ── */
.hl{
  border:1px solid #e3d6b4;border-left:4px solid #9c2b1b;border-radius:0;
  background:#f7efd6;color:#5a3a1a;font-size:13.5px;
}
.hl .lb{color:#9c2b1b;font-weight:700}
.note{margin-top:9px;font-size:11.5px;color:#7a6e5c;font-style:italic}
.foot{margin-top:10px;font-size:11px;color:#7a6e5c;border-top:1px dotted var(--line);padding-top:8px}
.foot a{color:#5a5147;text-decoration-color:#b9a98d}
.foot a:hover{color:#9c2b1b}

/* ── 页脚 ── */
footer.bot{margin-top:36px;padding-top:14px;border-top:3px double #1c1a16;color:#7a6e5c}
footer.bot .ver{margin-top:5px;color:#94886f;font-style:italic}

/* ── 窄屏（paper 自己的断点，必须放在基线窄屏规则之后才能覆盖）── */
@media (max-width:640px){
  .wrap{padding:18px 15px 34px}
  h1.title{font-size:23px;letter-spacing:1.6px}
  .sub{letter-spacing:2.2px}
  .headright{margin-left:0;text-align:left;width:100%;border-left:0;padding-left:0;
    border-top:1px solid var(--line);padding-top:9px}
  .datepill{font-size:12px}
  nav.pills{gap:6px}
  nav.pills a{padding:5px 10px;font-size:12px}
  .sec-head h2{font-size:17.5px;letter-spacing:1.1px}
  .stat .v{font-size:22px}
  .price .pv{font-size:23px}
  .card{padding:13px 15px 12px}
  .card h3{font-size:15.5px}
  .card p.body{font-size:13.5px}
  footer.bot{font-size:11px}
}

/* ── 打印（报纸主题天然浅色，只需微调）── */
@media print{
  body{background:#fff!important;background-image:none!important;color:#000!important}
  header.top::before,.topline{display:none}
  h1.title{letter-spacing:2px!important}
  .card{border-left:3px solid #999!important}
  .hl,.hl .lb{background:#fdf7e8!important;color:#5a3a1a!important;border-color:#e3d6b4!important}
  .hl{border-left:4px solid #9c2b1b!important}
  .hl .lb{color:#9c2b1b!important}
}
"""

THEME_CSS = {'dark': '', 'paper': PAPER_CSS}

JS = """
(function(){
  try{
    var links=document.querySelectorAll('nav.pills a[href^="#"]');
    for(var i=0;i<links.length;i++){
      links[i].addEventListener('click',function(ev){
        var id=this.getAttribute('href').slice(1);
        var el=document.getElementById(id);
        if(!el) return;
        ev.preventDefault();
        var reduce=window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        el.scrollIntoView({behavior:reduce?'auto':'smooth',block:'start'});
        if(history.replaceState) history.replaceState(null,'','#'+id);
      });
    }
  }catch(e){ /* 脚本失败时静态内容仍完整可读 */ }
})();
"""

LOGO_SVG = """<svg class="logo" viewBox="0 0 48 48" aria-hidden="true" focusable="false">
  <defs><linearGradient id="lg" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="#ff6b35"/><stop offset="1" stop-color="#54a8ff"/></linearGradient></defs>
  <circle cx="24" cy="24" r="21" fill="none" stroke="url(#lg)" stroke-width="1.4" opacity=".55"/>
  <circle cx="24" cy="24" r="14" fill="none" stroke="url(#lg)" stroke-width="1.3" opacity=".8"/>
  <circle cx="24" cy="24" r="7" fill="none" stroke="url(#lg)" stroke-width="1.3"/>
  <path d="M24 24 L40 10" stroke="#ff6b35" stroke-width="2.1" stroke-linecap="round"/>
  <circle cx="24" cy="24" r="2.8" fill="#ff6b35"/>
  <circle cx="33" cy="15" r="1.9" fill="#54a8ff"/>
</svg>"""

# 报纸主题：单色墨线印章版 logo（去掉霓虹渐变）
LOGO_PAPER_SVG = """<svg class="logo" viewBox="0 0 48 48" aria-hidden="true" focusable="false">
  <circle cx="24" cy="24" r="21" fill="none" stroke="#1c1a16" stroke-width="1.1" opacity=".35"/>
  <circle cx="24" cy="24" r="14" fill="none" stroke="#1c1a16" stroke-width="1.1" opacity=".55"/>
  <circle cx="24" cy="24" r="7" fill="none" stroke="#1c1a16" stroke-width="1.1"/>
  <path d="M24 24 L40 10" stroke="#1c1a16" stroke-width="1.6" stroke-linecap="round"/>
  <circle cx="24" cy="24" r="2.6" fill="#9c2b1b"/>
  <circle cx="33" cy="15" r="1.7" fill="#9c2b1b"/>
</svg>"""


def render_card(item: dict) -> str:
    t = esc(item.get('title', ''))
    body = esc(item.get('body', ''))
    parts = [f'<h3>{t}</h3>', f'<p class="body">{body}</p>']

    # 可选要点列表
    bullets = item.get('bullets') or []
    if isinstance(bullets, list) and bullets:
        lis = ''.join(f'<li>{esc(b)}</li>' for b in bullets if str(b).strip())
        if lis:
            parts.append(f'<ul class="pts">{lis}</ul>')

    # 标签行：类型 + 置信度 + 来源
    tags = [f'<span class="tag {TYPE_CLASS[item["type"]]}">{esc(item["type"])}</span>',
            f'<span class="tag {CONF_CLASS[item["confidence"]]}">置信度 {esc(item["confidence"])}</span>']
    for s in norm_sources(item):
        if s['url']:
            tags.append(f'<span class="src"><a href="{html.escape(s["url"], quote=True)}" '
                        f'target="_blank" rel="noopener noreferrer">{esc(s["name"])}</a></span>')
        else:
            tags.append(f'<span class="src">{esc(s["name"])}</span>')
    parts.append(f'<div class="tags">{"".join(tags)}</div>')

    # 看点块（评论性判断，与事实正文物理分离）
    if str(item.get('highlight', '')).strip():
        parts.append(f'<div class="hl"><span class="lb">📍 看点：</span>{esc(item["highlight"])}</div>')

    # 补充细节
    if str(item.get('note', '')).strip():
        parts.append(f'<div class="note">{esc(item["note"])}</div>')

    # 来源注脚（可点击）
    links = [s for s in norm_sources(item) if s['url']]
    if links:
        ls = ' · '.join(
            f'<a href="{html.escape(s["url"], quote=True)}" target="_blank" rel="noopener noreferrer">{esc(s["name"])}</a>'
            for s in links)
        parts.append(f'<div class="foot">原始来源：{ls}</div>')

    return f'<article class="card">{"".join(parts)}</article>'


def render_price(p: dict) -> str:
    d = p['dir']
    chg = str(p.get('change', '')).strip()
    chg_html = f'<div class="pc {d}">{esc(chg)}</div>' if chg else ''
    note = f'<div class="pnote">{esc(p["note"])}</div>' if str(p.get('note', '')).strip() else ''
    return (f'<div class="price"><div class="pn">{esc(p["name"])}</div>'
            f'<div class="pv {d}">{esc(p["value"])}<span class="pu">{esc(p.get("unit", ""))}</span></div>'
            f'{chg_html}{note}</div>')



def normalize_payload(payload, cfg, warnings=None):
    """Normalise a digest for rendering (warn + repair, never crash on soft issues)."""
    warnings = [] if warnings is None else warnings
    meta = _section_meta(cfg)
    order = list(meta)
    if not isinstance(payload, dict):
        raise ValueError('JSON 顶层必须是对象')
    sections = payload.get('sections')
    if not isinstance(sections, list) or not sections:
        raise ValueError('sections 不能为空')

    merged = {}
    for sec in sections:
        if not isinstance(sec, dict):
            warnings.append('sections 中存在非对象条目，已忽略')
            continue
        key = str(sec.get('key', '')).strip()
        if key not in meta:
            warnings.append(f'未知板块 key {key or "(空)"}，已并入 other')
            key = 'other' if 'other' in meta else order[-1]
        items = sec.get('items') or []
        if not isinstance(items, list):
            items = []
        clean_items = []
        for it in items:
            if not isinstance(it, dict):
                continue
            if not str(it.get('title', '')).strip():
                warnings.append(f'[{key}] 有条目缺 title，已跳过')
                continue
            if not str(it.get('body', '')).strip():
                warnings.append(f'[{key}]「{str(it["title"])[:20]}」缺 body')
            if it.get('type') not in TYPE_CLASS:
                warnings.append(f'[{key}]「{str(it["title"])[:20]}」缺/错 type，已按「事实」渲染')
                it['type'] = '事实'
            if it.get('confidence') not in CONF_CLASS:
                warnings.append(f'[{key}]「{str(it["title"])[:20]}」缺/错 confidence，已按「中」渲染')
                it['confidence'] = '中'
            clean_items.append(it)
        block = dict(sec)
        block['key'] = key
        block['items'] = clean_items
        if key not in merged:
            merged[key] = block
        else:
            merged[key].setdefault('items', []).extend(clean_items)
            merged[key].setdefault('prices', []).extend(block.get('prices') or [])

    ordered = [merged[k] for k in order
               if k in merged and (merged[k].get('items') or merged[k].get('prices'))]
    if not ordered:
        raise ValueError('没有任何有效板块/条目')
    payload['sections'] = ordered

    max_prices = int((cfg.get('render') or {}).get('max_prices', 6))
    for sec in ordered:
        prices = sec.get('prices') or []
        if not isinstance(prices, list):
            prices = []
        good = []
        for p in prices:
            if not isinstance(p, dict) or not str(p.get('name', '')).strip() or not str(p.get('value', '')).strip():
                warnings.append(f'[{sec["key"]}] 价格卡缺少 name/value，已丢弃')
                continue
            if p.get('dir') not in ('up', 'down', 'flat'):
                ch = str(p.get('change', ''))
                p['dir'] = 'down' if ch.strip().startswith('-') else ('up' if ch.strip().startswith(('+', ' ↑')) else 'flat')
            good.append(p)
        sec['prices'] = good[:max_prices]
    return payload, warnings


def render_html(payload: dict, cfg: dict, theme: str | None = None) -> str:
    theme = theme or (cfg.get('render') or {}).get('theme', DEFAULT_THEME)
    if theme not in THEME_CSS:
        theme = DEFAULT_THEME
    meta = _section_meta(cfg)
    branding = cfg.get('branding') or {}
    if theme == 'paper':
        scol = {k: v['paper_color'] for k, v in meta.items()}
    else:
        scol = {k: v['color'] for k, v in meta.items()}
    tcol = THEME_STAT_COLORS[theme]
    logo = LOGO_PAPER_SVG if theme == 'paper' else LOGO_SVG
    color_scheme = 'light' if theme == 'paper' else 'dark light'
    emo = (lambda k: '') if theme == 'paper' else (lambda k: meta[k]['emoji'] + ' ')
    date = str(payload.get('date', datetime.now().strftime('%Y-%m-%d')))
    weekday = str(payload.get('weekday', '')).strip()
    if not weekday:
        try:
            weekday = WEEKDAYS[datetime.strptime(date, '%Y-%m-%d').weekday()]
        except Exception:
            weekday = ''
    date_label = f'{date} {weekday}'.strip()
    stats = payload.get('stats') or {}
    regions = payload.get('regions') or []
    if isinstance(regions, str):
        regions = [r.strip() for r in re.split(r'[、,，]', regions) if r.strip()]
    sections = payload['sections']
    total_items = sum(len(s.get('items') or []) for s in sections)

    nav = ''.join(
        f'<a href="#{s["key"]}" style="--c:{scol[s["key"]]}">'
        f'{emo(s["key"])}{html.escape(meta[s["key"]]["nav"])}</a>'
        for s in sections)

    failed = str(stats.get('failed', 0))
    stat_cards = [
        ('精选条数', stats.get('picked', total_items), '条', tcol['picked']),
        ('原始输入', stats.get('raw', '—'), '条', tcol['raw']),
        ('失败源', stats.get('failed', 0), '个', tcol['fail_ok'] if failed in ('0', '0个') else tcol['fail_bad']),
        ('目标质量分', stats.get('quality', 'A'), '', tcol['quality']),
    ]
    stats_html = ''.join(
        f'<div class="stat" style="--c:{c}"><div class="k">{k}</div>'
        f'<div class="v">{html.escape(str(v))}<span class="u">{u}</span></div></div>'
        for k, v, u, c in stat_cards)

    blocks = []
    for s in sections:
        key = s['key']
        m = meta[key]
        prices = s.get('prices') or []
        price_html = f'<div class="prices">{"".join(render_price(p) for p in prices)}</div>' if prices else ''
        cards = ''.join(render_card(it) for it in (s.get('items') or []))
        title = str(s.get('title') or m['name'])
        blocks.append(f'''<section class="block" id="{key}" style="--c:{scol[key]}">
  <div class="sec-head"><span class="dot"></span><h2>{emo(key)}{esc(title)}</h2>
    <span class="cnt">{len(s.get('items') or [])} 条</span></div>
  <div class="sec-line"></div>
  {price_html}{cards}
</section>''')

    region_txt = '、'.join(str(r) for r in regions) if regions else '—'
    archive = str(payload.get('archive', '')).strip()
    kb = str(payload.get('kb_index', '')).strip()
    gen = str(payload.get('generated_at', datetime.now().strftime('%Y-%m-%d %H:%M')))

    foot_bits = []
    if archive:
        foot_bits.append(f'📎 简报已存档：{esc(archive)}')
    if kb:
        foot_bits.append(f'🗂 索引号：{esc(kb)}')
    foot_bits.append(f'⏱ 生成时间：{esc(gen)}')

    doc_title = str(branding.get('doc_title') or '新闻雷达资讯')
    brand_title = str(branding.get('title') or '新闻雷达 · 每日简报')
    brand_sub = str(branding.get('subtitle') or 'NewsRadar Daily Brief')
    tagline = str(branding.get('tagline') or '本刊由 NewsRadar 自动生成，事实以原始来源为准')
    mode = str(payload.get('mode', '') or '')
    ver_extra = ' · 编辑模式：机械兜底' if mode == 'mechanical' else ''

    return f'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(doc_title)} · {html.escape(date_label)}</title>
<meta name="description" content="{html.escape(doc_title)} {html.escape(date_label)}，{total_items} 条精选">
<meta name="color-scheme" content="{color_scheme}">
<style>{CSS}{THEME_CSS[theme]}</style>
</head>
<body>
<div class="wrap">
<header class="top">
  <div class="brand">
    {logo}
    <div class="txt">
      <h1 class="title">{html.escape(brand_title)}</h1>
      <div class="sub">{html.escape(brand_sub)}</div>
    </div>
    <div class="headright">
      <span class="datepill">{html.escape(date_label)}</span>
      <div class="meta">
        <span>原始 {html.escape(str(stats.get('raw', '—')))} 条 · 精选 {html.escape(str(stats.get('picked', total_items)))} 条 · 失败源 {html.escape(str(stats.get('failed', 0)))}</span><br>
        <span>覆盖：{esc(region_txt)}</span>
      </div>
    </div>
  </div>
  <div class="topline" aria-hidden="true"></div>
</header>

<nav class="pills" aria-label="板块导航">{nav}</nav>

<div class="stats">{stats_html}</div>

{''.join(blocks)}

<footer class="bot">
  <div>{' &nbsp;|&nbsp; '.join(foot_bits)}</div>
  <div class="ver">版面 v2.0{ver_extra} · 标签体系：类型（事实/评论/传闻）+ 置信度（高/中/低）+ 来源署名 ｜ {html.escape(tagline)}</div>
</footer>
</div>
<script>{JS}</script>
</body>
</html>'''


def render_txt(payload: dict, cfg: dict) -> str:
    meta = _section_meta(cfg)
    doc_title = str((cfg.get('branding') or {}).get('doc_title') or '新闻雷达资讯')
    date = str(payload.get('date', ''))
    weekday = str(payload.get('weekday', '')).strip()
    stats = payload.get('stats') or {}
    regions = payload.get('regions') or []
    if isinstance(regions, str):
        regions = [r.strip() for r in re.split(r'[、,，]', regions) if r.strip()]
    total = sum(len(s.get('items') or []) for s in payload['sections'])
    L = [f'📰 {doc_title} | {date} {weekday}'.rstrip(), '']
    L.append(f'📡 {stats.get("raw", "—")}条原始 → 精选{stats.get("picked", total)}条'
             f'（{stats.get("failed", 0)}源失败） | 覆盖{"、".join(str(r) for r in regions) if regions else "—"}')
    for s in payload['sections']:
        m = meta[s['key']]
        L.append('')
        L.append('━' * 22)
        L.append(f'{m["emoji"]} {s.get("title") or m["name"]}')
        L.append('━' * 22)
        L.append('')
        for p in (s.get('prices') or []):
            L.append(f'  ▸ {p["name"]} {p["value"]}{p.get("unit", "")} {p.get("change", "")}'
                     + (f'（{p["note"]}）' if p.get('note') else ''))
        if s.get('prices'):
            L.append('')
        items = s.get('items') or []
        if m['numbered']:
            for i, it in enumerate(items, 1):
                L.append(f'{i}️⃣ {it["title"]}')
                L.append(f'{it.get("body", "")}')
                if it.get('highlight'):
                    L.append(f'**看点**：{it["highlight"]}')
                if it.get('note'):
                    L.append(f'　{it["note"]}')
                L.append('')
        else:
            for it in items:
                L.append(f'• **{it["title"]}**：{it.get("body", "")}')
                if it.get('highlight'):
                    L.append(f'  **看点**：{it["highlight"]}')
                if it.get('note'):
                    L.append(f'  {it["note"]}')
                L.append('')
    archive = str(payload.get('archive', '')).strip()
    kb = str(payload.get('kb_index', '')).strip()
    L.append('━' * 22)
    tails = []
    if archive:
        tails.append(f'📎 简报已存档：{archive}')
    if kb:
        tails.append(f'索引号：{kb}')
    if tails:
        L.append('，'.join(tails))
    L.append('━' * 22)
    return '\n'.join(L)


def output_names(payload, cfg):
    r = cfg.get('render') or {}
    date = str(payload.get('date') or datetime.now().strftime('%Y-%m-%d'))
    ymd = re.sub(r'\D', '', date)[:8] or datetime.now().strftime('%Y%m%d')
    html_name = str(r.get('output_html') or '{ymd}newsradar.html').format(ymd=ymd, date=date)
    txt_name = str(r.get('output_txt') or '{ymd}newsradar.txt').format(ymd=ymd, date=date)
    return ymd, html_name, txt_name


def write_outputs(payload, cfg, outdir=None, theme=None):
    """Write single-file HTML + TXT and return (html_path, txt_path)."""
    outdir = Path(outdir) if outdir else data_dir(cfg)
    outdir.mkdir(parents=True, exist_ok=True)
    _ymd, html_name, txt_name = output_names(payload, cfg)
    html_path = outdir / html_name
    txt_path = outdir / txt_name
    html_path.write_text(render_html(payload, cfg, theme), encoding='utf-8')
    txt_path.write_text(render_txt(payload, cfg), encoding='utf-8')
    return html_path, txt_path
