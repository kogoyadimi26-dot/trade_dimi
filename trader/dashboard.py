"""Read-only web dashboard served from inside the bot process.

Shows equity history, positions, recent orders, the latest signals and whether the
bot is alive. Protected by HTTP basic auth: it only starts when DASHBOARD_PASSWORD is
set, and it never places orders -- it only reads from Alpaca and from status.json.
"""
from __future__ import annotations
import base64
import hmac
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .config import LIVE_TRADING, WATCHLIST
from .logging_setup import get_logger
from .status_store import load_status

log = get_logger(__name__)

CACHE_SECONDS = 30
_cache: dict = {"at": 0.0, "data": None}
_lock = threading.Lock()


def collect() -> dict:
    """Snapshot of everything the page shows. Cached briefly so a refreshing
    browser can't hammer the Alpaca API."""
    with _lock:
        if _cache["data"] is not None and time.time() - _cache["at"] < CACHE_SECONDS:
            return _cache["data"]
    data = _collect_uncached()
    with _lock:
        _cache.update(at=time.time(), data=data)
    return data


def _collect_uncached() -> dict:
    from alpaca.trading.enums import QueryOrderStatus
    from alpaca.trading.requests import GetOrdersRequest, GetPortfolioHistoryRequest

    from .executor import client

    c = client()
    out: dict = {"mode": "LIVE" if LIVE_TRADING else "PAPER", "error": None,
                 "last_cycle": load_status(), "watchlist": list(WATCHLIST)}
    try:
        acct = c.get_account()
        equity, last_eq = float(acct.equity), float(acct.last_equity)
        out["account"] = {
            "equity": equity, "cash": float(acct.cash), "last_equity": last_eq,
            "day_pl": equity - last_eq,
            "day_pl_pct": (equity / last_eq - 1) * 100 if last_eq else 0.0,
        }
        out["positions"] = [{
            "symbol": p.symbol, "qty": float(p.qty), "market_value": float(p.market_value),
            "avg_entry": float(p.avg_entry_price),
            "unrealized_pl": float(p.unrealized_pl),
            "unrealized_plpc": float(p.unrealized_plpc) * 100,
        } for p in c.get_all_positions()]
        out["orders"] = [{
            "symbol": o.symbol, "side": str(o.side.value), "status": str(o.status.value),
            "notional": float(o.notional) if o.notional else None,
            "qty": float(o.filled_qty) if o.filled_qty else None,
            "fill_price": float(o.filled_avg_price) if o.filled_avg_price else None,
            "time": (o.submitted_at.isoformat() if o.submitted_at else None),
        } for o in c.get_orders(GetOrdersRequest(status=QueryOrderStatus.ALL, limit=25))]
        hist = c.get_portfolio_history(GetPortfolioHistoryRequest(period="1M", timeframe="1D"))
        out["history"] = [
            {"t": t, "equity": e} for t, e in zip(hist.timestamp or [], hist.equity or [])
            if e is not None
        ]
        out["market_open"] = bool(c.get_clock().is_open)
    except Exception as exc:  # show the failure on the page instead of a blank screen
        log.error("Dashboard data error: %s", exc)
        out["error"] = str(exc)
    return out


def _authorized(header: str | None, password: str) -> bool:
    if not header or not header.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(header[6:]).decode()
    except Exception:
        return False
    supplied = decoded.split(":", 1)[-1]  # any username, password must match
    return hmac.compare_digest(supplied.encode(), password.encode())


def make_handler(password: str, data_fn=collect):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep request lines (and headers) out of the logs
            pass

        def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if not _authorized(self.headers.get("Authorization"), password):
                return self._send(401, b"Authentication required", "text/plain",
                                  {"WWW-Authenticate": 'Basic realm="Trader dashboard"'})
            if self.path == "/api/status":
                return self._send(200, json.dumps(data_fn()).encode(), "application/json")
            if self.path in ("/", "/index.html"):
                return self._send(200, PAGE.encode(), "text/html; charset=utf-8")
            self._send(404, b"Not found", "text/plain")

    return Handler


def start_dashboard_if_configured() -> None:
    password = os.getenv("DASHBOARD_PASSWORD", "")
    if not password:
        log.info("Dashboard disabled (set DASHBOARD_PASSWORD to enable it).")
        return
    port = int(os.getenv("PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), make_handler(password))
    threading.Thread(target=server.serve_forever, daemon=True, name="dashboard").start()
    log.info("Dashboard listening on port %d (password protected, read-only).", port)


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Trader Dashboard</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--ink:#14181f;--mute:#6b7380;--line:#e3e6eb;--up:#0a7d4f;--down:#c0392b;--acc:#2f5bd8}
@media (prefers-color-scheme:dark){:root{--bg:#0e1116;--card:#171b22;--ink:#e8ebf0;--mute:#8b94a3;--line:#262c36;--up:#3ddc97;--down:#ff6b5e;--acc:#7da2ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,-apple-system,Segoe UI,sans-serif}
main{max-width:1000px;margin:0 auto;padding:16px}
header{display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between;margin-bottom:12px}
h1{font-size:20px;margin:0}.badge{padding:3px 10px;border-radius:99px;font-size:12px;font-weight:600;border:1px solid var(--line)}
.paper{color:var(--acc)}.live{color:#fff;background:var(--down);border-color:var(--down)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin-bottom:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.label{color:var(--mute);font-size:12px;text-transform:uppercase;letter-spacing:.04em}.val{font-size:22px;font-weight:650;margin-top:2px}
.up{color:var(--up)}.down{color:var(--down)}.mute{color:var(--mute)}
h2{font-size:14px;margin:0 0 8px;color:var(--mute);text-transform:uppercase;letter-spacing:.04em}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);white-space:nowrap}
th{color:var(--mute);font-weight:500;font-size:12px}td.n,th.n{text-align:right}.scroll{overflow-x:auto}
canvas{width:100%;height:220px;display:block}.err{background:var(--down);color:#fff;padding:10px;border-radius:8px;margin-bottom:12px}
.note{background:rgba(224,160,0,.14);border:1px solid rgba(224,160,0,.45);padding:6px 10px;border-radius:8px;font-size:13px;margin-bottom:8px}
.pill{font-size:12px;padding:1px 8px;border-radius:99px;border:1px solid var(--line)}
.BUY{color:var(--up)}.SELL{color:var(--down)}.HOLD{color:var(--mute)}
</style></head><body><main>
<header><h1>Systematic Trader</h1><div><span id="mode" class="badge">…</span> <span id="mkt" class="badge mute">…</span></div></header>
<div id="err" class="err" hidden></div>
<div class="grid">
 <div class="card"><div class="label">Equity</div><div class="val" id="equity">–</div></div>
 <div class="card"><div class="label">Today</div><div class="val" id="day">–</div></div>
 <div class="card"><div class="label">Cash</div><div class="val" id="cash">–</div></div>
 <div class="card"><div class="label">Bot's last cycle</div><div class="val" id="cycle" style="font-size:16px">–</div><div class="mute" id="cyclenote" style="font-size:12px"></div></div>
</div>
<div class="card" style="margin-bottom:12px"><h2>Equity, last month</h2><canvas id="chart"></canvas></div>
<div class="card" style="margin-bottom:12px"><h2>Positions</h2><div class="scroll"><table id="pos"></table></div></div>
<div class="card" style="margin-bottom:12px"><h2>Latest signals</h2><div id="sigNote" class="note" hidden></div><div class="scroll"><table id="sig"></table></div></div>
<div class="card" style="margin-bottom:12px"><h2>Recent orders</h2><div class="scroll"><table id="ord"></table></div></div>
<p class="mute" id="upd" style="font-size:12px"></p>
</main>
<script>
const $=id=>document.getElementById(id);
const usd=n=>n==null?'–':(n<0?'-':'')+'$'+Math.abs(n).toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2});
const pct=n=>(n>=0?'+':'')+n.toFixed(2)+'%';
const cls=n=>n>0?'up':n<0?'down':'mute';
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function rows(el,head,body,empty){el.innerHTML=body.length?'<tr>'+head.map(h=>`<th class="${h[1]||''}">${h[0]}</th>`).join('')+'</tr>'+body.join(''):`<tr><td class="mute">${empty}</td></tr>`}
function ago(iso){const s=(Date.now()-new Date(iso))/1000;if(s<90)return 'just now';if(s<5400)return Math.round(s/60)+' min ago';if(s<172800)return Math.round(s/3600)+' h ago';return Math.round(s/86400)+' days ago'}
function chart(h){const c=$('chart'),d=devicePixelRatio||1,w=c.clientWidth,ht=c.clientHeight;c.width=w*d;c.height=ht*d;const x=c.getContext('2d');x.scale(d,d);x.clearRect(0,0,w,ht);
 const st=getComputedStyle(document.documentElement),ink=st.getPropertyValue('--mute'),line=st.getPropertyValue('--line'),acc=st.getPropertyValue('--acc');
 if(!h||h.length<2){x.fillStyle=ink;x.font='13px system-ui';x.fillText('Not enough history yet.',10,24);return}
 const ys=h.map(p=>p.equity),mn=Math.min(...ys),mx=Math.max(...ys),pad=(mx-mn)*.1||mx*.01,lo=mn-pad,hi=mx+pad,L=56,R=8,T=8,B=22;
 const X=i=>L+(w-L-R)*i/(h.length-1),Y=v=>T+(ht-T-B)*(1-(v-lo)/(hi-lo));
 x.strokeStyle=line;x.fillStyle=ink;x.font='11px system-ui';x.lineWidth=1;
 for(let k=0;k<=3;k++){const v=lo+(hi-lo)*k/3,y=Y(v);x.beginPath();x.moveTo(L,y);x.lineTo(w-R,y);x.stroke();x.fillText('$'+Math.round(v).toLocaleString(),4,y+4)}
 const f=t=>new Date(t*1000).toLocaleDateString(undefined,{month:'short',day:'numeric'});x.fillText(f(h[0].t),L,ht-6);const e=f(h[h.length-1].t);x.fillText(e,w-R-x.measureText(e).width,ht-6);
 x.strokeStyle=acc;x.lineWidth=2;x.beginPath();h.forEach((p,i)=>i?x.lineTo(X(i),Y(p.equity)):x.moveTo(X(i),Y(p.equity)));x.stroke()}
async function load(){
 try{const r=await fetch('/api/status');const d=await r.json();
  $('mode').textContent=d.mode+' account';$('mode').className='badge '+(d.mode==='LIVE'?'live':'paper');
  $('mkt').textContent=d.market_open==null?'':(d.market_open?'Market open':'Market closed');
  $('err').hidden=!d.error;$('err').textContent=d.error?('Data error: '+d.error):'';
  if(d.account){const a=d.account;$('equity').textContent=usd(a.equity);$('day').innerHTML=`<span class="${cls(a.day_pl)}">${usd(a.day_pl)} (${pct(a.day_pl_pct)})</span>`;$('cash').textContent=usd(a.cash)}
  const lc=d.last_cycle;
  if(lc){const t={ok:'Ran OK',market_closed:'Market closed',error:'Error'}[lc.status]||lc.status;$('cycle').innerHTML=`${t}${lc.dry_run?' (dry run)':''}<br><span class="mute" style="font-size:13px">${ago(lc.time_utc)}</span>`;$('cyclenote').textContent=lc.note||''}
  else{$('cycle').textContent='No cycle yet';$('cyclenote').textContent='The scheduler runs Mon–Fri, 9:30 ET onward.'}
  chart(d.history);
  rows($('pos'),[['Symbol'],['Qty','n'],['Avg cost','n'],['Value','n'],['P/L','n'],['P/L %','n']],(d.positions||[]).map(p=>`<tr><td><b>${esc(p.symbol)}</b></td><td class="n">${p.qty}</td><td class="n">${usd(p.avg_entry)}</td><td class="n">${usd(p.market_value)}</td><td class="n ${cls(p.unrealized_pl)}">${usd(p.unrealized_pl)}</td><td class="n ${cls(p.unrealized_plpc)}">${pct(p.unrealized_plpc)}</td></tr>`),'No open positions.');
  const dry=!!(lc&&lc.dry_run);$('sigNote').hidden=!dry;
  if(dry)$('sigNote').textContent='These signals come from a dry run ('+ago(lc.time_utc)+'). No orders were placed. The next real cycle replaces them.';
  const sg=(lc&&lc.signals||[]).concat((lc&&lc.watch_signals||[]).map(s=>({...s,watch:true})));
  rows($('sig'),[['Symbol'],['Signal'],['Score','n'],['Why'],['Traded?']],sg.map(s=>`<tr><td><b>${esc(s.symbol)}</b></td><td class="${s.action}">${s.action}</td><td class="n">${s.score??''}</td><td class="mute">${esc(s.reason)}</td><td class="mute">${s.watch?'watch only':'yes'}</td></tr>`),'No signals recorded yet.');
  rows($('ord'),[['When'],['Symbol'],['Side'],['Size','n'],['Fill','n'],['Status']],(d.orders||[]).map(o=>`<tr><td class="mute">${o.time?new Date(o.time).toLocaleString():''}</td><td><b>${esc(o.symbol)}</b></td><td class="${o.side==='buy'?'up':'down'}">${esc(o.side)}</td><td class="n">${o.notional!=null?usd(o.notional):(o.qty??'')}</td><td class="n">${o.fill_price?usd(o.fill_price):'–'}</td><td><span class="pill">${esc(o.status)}</span></td></tr>`),'No orders yet.');
  $('upd').textContent='Updated '+new Date().toLocaleTimeString()+' · refreshes every minute';
 }catch(e){$('err').hidden=false;$('err').textContent='Could not load data: '+e}}
load();setInterval(load,60000);addEventListener('resize',()=>load());
</script></body></html>
"""
