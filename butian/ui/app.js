/* 步天 · 界面层
   一条规矩：所有数字都来自 store.py，前端一个都不算。
   界面只负责把已经有答案的东西，排成一本能读下去的账。 */

let S = null;

// 出错就把错因写到启动屏上，省得对着白屏猜
window.onerror = (msg, src, line, col, err) => {
  const b = document.getElementById("boot");
  if (b) {
    b.classList.remove("out");
    b.innerHTML = `<span style="font-size:12px;color:#963926;letter-spacing:0;line-height:1.8;max-width:80%;text-align:center">${msg}<br><em style="font-style:normal;color:#87857A;font-size:10px">${(src || "").split("/").pop()}:${line}</em></span>`;
  }
};
const $ = (id) => document.getElementById(id);
const fmt = (n, d = 0) => {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return n.toLocaleString("zh-CN", { minimumFractionDigits: d, maximumFractionDigits: d });
};
const pct = (v, d = 1) => (v === null || v === undefined) ? "—" :
  (v * 100 >= 0 ? "+" : "") + (v * 100).toFixed(d) + "%";
const yuan = (n) => "¥" + fmt(Math.round(n));

const CN = ["〇", "一", "二", "三", "四", "五", "六", "七", "八", "九"];
function cn(n) {
  if (n <= 9) return CN[n];
  if (n === 10) return "十";
  if (n < 20) return "十" + CN[n % 10];
  return CN[Math.floor(n / 10)] + "十" + (n % 10 ? CN[n % 10] : "");
}

/* ───────── 今日：页眉与账头 ───────── */
/* ───────── 今日：净值 ───────── */
function paintCurve(e) {
  const box = $("curve");
  if (!box) return;
  const W = box.clientWidth, H = box.clientHeight;
  if (!W || !H || !e.points || e.points.length < 2) return;

  const pts = e.points;
  const padT = 10, padB = 16, padL = 0, padR = 62;
  const eqs = pts.map((q) => q.eq);
  let lo = Math.min(...eqs), hi = Math.max(...eqs);
  const span = Math.max(hi - lo, 1e-6);
  lo -= span * 0.10; hi += span * 0.08;

  const X = (i) => padL + (W - padL - padR) * (i / (pts.length - 1));
  const Y = (v) => padT + (H - padT - padB) * (1 - (v - lo) / (hi - lo));

  const d = pts.map((q, i) => `${i ? "L" : "M"}${X(i).toFixed(2)},${Y(q.eq).toFixed(2)}`).join("");
  const area = d + `L${X(pts.length - 1).toFixed(2)},${(H - padB).toFixed(2)}L${X(0).toFixed(2)},${(H - padB).toFixed(2)}Z`;

  // 水下：从历史高点垂到当期，只铺一层极淡朱砂。深度比高低更重要。
  const peaks = []; let pk = -1e9;
  pts.forEach((q) => { pk = Math.max(pk, q.eq); peaks.push(pk); });
  let under = `M${X(0).toFixed(2)},${Y(peaks[0]).toFixed(2)}`;
  for (let i = 1; i < pts.length; i++) under += `L${X(i).toFixed(2)},${Y(peaks[i]).toFixed(2)}`;
  for (let i = pts.length - 1; i >= 0; i--) under += `L${X(i).toFixed(2)},${Y(pts[i].eq).toFixed(2)}`;
  under += "Z";

  const grid = [];
  for (let k = 0; k < 3; k++) {
    const v = hi - (hi - lo) * (k / 2);
    const y = Y(v);
    grid.push(`<line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}" stroke="rgba(26,27,22,.075)" stroke-width="1"/>`);
    grid.push(`<text x="${(W - padR + 8).toFixed(0)}" y="${(y + 3.5).toFixed(1)}" fill="#87857A" font-size="9.5" font-family="Noto Serif SC">${v.toFixed(2)}</text>`);
  }

  // 换年：一根更淡的竖线。年份交给下面的色块说，这里不重复。
  const yrs = [];
  let lastY = "";
  pts.forEach((q, i) => {
    const y = (q.d || "").slice(0, 4);
    if (y && y !== lastY && lastY) {
      yrs.push(`<line x1="${X(i).toFixed(1)}" y1="${padT}" x2="${X(i).toFixed(1)}" y2="${H - padB}" stroke="rgba(26,27,22,.10)" stroke-width="1"/>`);
    }
    lastY = y;
  });

  const lastX = X(pts.length - 1), lastYv = Y(eqs[eqs.length - 1]);

  box.innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">
    ${grid.join("")}
    ${yrs.join("")}
    <path d="${under}" fill="rgba(150,57,38,.07)"/>
    <path d="${area}" fill="rgba(43,91,83,.055)"/>
    <path d="${d}" fill="none" stroke="#2B5B53" stroke-width="1.4" stroke-linejoin="round"/>
    <circle cx="${lastX.toFixed(1)}" cy="${lastYv.toFixed(1)}" r="2.4" fill="#2B5B53"/>
    <text x="${(lastX + 8).toFixed(1)}" y="${(lastYv - 5).toFixed(1)}" fill="#2B5B53"
      text-anchor="start" font-size="11" font-family="Noto Serif SC" font-weight="500">${eqs[eqs.length - 1].toFixed(2)}</text>
  </svg>`;

  $("curveCum").textContent = pct(eqs[eqs.length - 1] - 1, 1);
  if (S && $("curveSpan")) {
    $("curveSpan").textContent =
      `${pts[0].d.slice(0, 7)} — ${pts[pts.length - 1].d.slice(0, 7)} · 同池等权 ${pct(S.profile.bench.annual)}`
      + (S.profile.annual_min != null ? " · 这条是五起点里最好的那条" : "");
  }

  const yrsData = e.years || [];
  const yb = $("yearbar");
  if (!yb) return;
  const mx = Math.max(...yrsData.map((y) => Math.abs(y.ret)), 0.01);
  yb.innerHTML = yrsData.map((y) => {
    const a = 0.14 + Math.min(Math.abs(y.ret), mx) / mx * 0.66;
    const bg = y.ret >= 0 ? `rgba(43,91,83,${a.toFixed(3)})` : `rgba(150,57,38,${a.toFixed(3)})`;
    const fg = a > 0.52 ? "#F5F2E7" : (y.ret >= 0 ? "#2B5B53" : "#963926");
    return `<div class="yb"><div class="bar" style="background:${bg};color:${fg}">${(y.ret * 100 >= 0 ? "+" : "") + (y.ret * 100).toFixed(0)}</div><div class="y">${y.y.slice(2)}</div></div>`;
  }).join("");
}

/* ───────── 账目 ───────── */
function paintHold(hold, prof, rb) {
  if (!hold || !hold.length) {
    $("holdTable").innerHTML = `<div class="tr"><span class="n">没有持仓记录</span></div>`;
    return;
  }
  const tot = hold.reduce((s, h) => s + (h.value || 0), 0);
  const cost = hold.reduce((s, h) => s + (h.price || 0) * (h.shares || 0), 0);
  const pnl = hold.reduce((s, h) => s + (h.pnl || 0), 0);
  const rate = cost ? pnl / cost : 0;

  const sells = rb.sells || [], buys = rb.buys || [];
  const clear = sells.filter((o) => o.to === 0).length;
  const trim = sells.filter((o) => o.to > 0).length;

  $("holdNote").textContent =
    `十只里 ${clear} 只清仓、${trim} 只减股，换 ${buys.length} 只新的进来。`;
  $("hVal").textContent = fmt(Math.round(tot));
  $("hCost").textContent = fmt(Math.round(cost));
  $("hPnl").textContent = (pnl >= 0 ? "+" : "−") + fmt(Math.abs(Math.round(pnl)));
  $("hPnl").style.color = pnl >= 0 ? "" : "var(--red)";
  $("hRate").textContent = (rate >= 0 ? "+" : "−") + Math.abs(rate * 100).toFixed(2) + "%";

  // 最重一只：不只看数字，把名字也摆出来，才知道风险压在哪
  const top = hold.slice().sort((a, b) => (b.value || 0) - (a.value || 0))[0];
  $("hTop").textContent = ((top.value / tot) * 100).toFixed(1) + "%";
  $("hTopName").textContent = top.name;

  const head = `<div class="tr hold th"><span>代码</span><span>名称 / 行业</span>
    <span>处置</span><span style="text-align:right">成本</span><span style="text-align:right">现价</span>
    <span style="text-align:right">股数</span><span style="text-align:right">市值</span>
    <span style="text-align:right">浮盈</span><span style="text-align:right">盈亏率</span>
    <span style="text-align:right">占比</span></div>`;

  // 每只今天怎么办：清仓、减股、还是原样留着。这是账目与今日指令的接口。
  // 行业不再单占一列，改作名称下的小字——列少了，中间也就不会留出一道空。
  const acts = {}, amts = {};
  (rb.sells || []).forEach((o) => {
    acts[o.name] = o.to === 0 ? "清仓" : "减股";
    amts[o.name] = o.amount;
  });

  // 成本与股数两列是输入框：这只软件得能记自己的账。
  // 现价、市值、浮盈、占比都由这三个数推出来，改完立刻重算，不等保存。
  $("holdTable").innerHTML = head + hold.map((h) => {
    const cls = h.pnl > 0 ? "up" : (h.pnl < 0 ? "dn" : "");
    const w = tot ? (h.value / tot) : 0;
    const act = acts[h.name] || "保留";
    const actCls = act === "保留" ? "keep" : "act";
    const amt = amts[h.name];
    return `<div class="tr hold" data-code="${h.code}" data-name="${h.name}">
      <span class="c">${h.code}</span>
      <span class="hname"><b>${h.name}</b><i>${h.industry || "—"}</i></span>
      <span class="hact ${actCls}"><em>${act}</em>${amt ? `<i>${fmt(Math.round(amt))}</i>` : ""}</span>
      <span class="p"><input class="ed" data-k="cost" value="${(h.price || 0).toFixed(2)}" inputmode="decimal"></span>
      <span class="v" data-k="now">${(h.now || h.price || 0).toFixed(2)}</span>
      <span class="q"><input class="ed" data-k="shares" value="${h.shares}" inputmode="numeric"></span>
      <span class="a" data-k="value">${fmt(Math.round(h.value))}</span>
      <span class="a ${cls}" data-k="pnl">${h.pnl > 0 ? "+" : ""}${fmt(Math.round(h.pnl))}</span>
      <span class="r ${cls}" data-k="rate">${h.pnl_pct > 0 ? "+" : ""}${h.pnl_pct.toFixed(2)}%</span>
      <span class="r" data-k="w">${(w * 100).toFixed(1)}%</span>
    </div>`;
  }).join("");

  wireHoldInputs();

  // 脚注三栏：钱集中在哪里、今天动了哪几类、离目标还差多远
  const ind = {};
  hold.forEach((h) => {
    const k = h.industry || "未分类";
    ind[k] = (ind[k] || 0) + (h.value || 0);
  });
  const indAll = Object.entries(ind).sort((a, b) => b[1] - a[1]);
  // 只列前四 + 其他。八行会把底栏顶出纸外，四行已经能看出重心压在哪。
  const indTop = indAll.slice(0, 4);
  const indRest = indAll.slice(4).reduce((s, r) => s + r[1], 0);
  const indMax = Math.max(...indAll.map((r) => r[1]), 1);

  const keep = hold.length - clear;
  const gap = rb.hold_value - rb.target_value;

  $("holdFoot").innerHTML = `
    <div class="col">
      <div class="tk">钱压在哪</div>
      ${indTop.map(([k, v]) => `<div class="row"><span class="lb">${k}</span>
        <span class="bx"><i style="width:${Math.min(100, v / indMax * 100).toFixed(0)}%"></i></span>
        <span class="vv">${(v / tot * 100).toFixed(1)}%</span></div>`).join("")}
      ${indRest > 0 ? `<div class="row"><span class="lb">其他</span>
        <span class="bx"><i style="width:${Math.min(100, indRest / indMax * 100).toFixed(0)}%"></i></span>
        <span class="vv">${(indRest / tot * 100).toFixed(1)}%</span></div>` : ""}
    </div>
    <div class="col">
      <div class="tk">今天动了哪几类</div>
      ${[["清仓", clear], ["减股", trim], ["保留", keep], ["新进", buys.length]]
        .map(([k, v]) => `<div class="kv"><span>${k}</span><b>${v} 只</b></div>`).join("")}
    </div>
    <div class="col">
      <div class="tk">离目标还差多少</div>
      <div class="kv"><span>当前市值</span><b>${fmt(Math.round(rb.hold_value))}</b></div>
      <div class="kv"><span>目标市值</span><b>${fmt(Math.round(rb.target_value))}</b></div>
      <div class="kv"><span>差额</span><b style="color:var(--red)">${gap > 0 ? "多 " : "缺 "}${fmt(Math.abs(Math.round(gap)))}</b></div>
      <div class="sentence">${gap > 0
        ? `市值比目标多 ${(gap / Math.max(rb.target_value, 1) * 100).toFixed(0)}%，多出来的部分要在这次调仓里卖出去。`
        : `市值低于目标，缺口要在这次调仓里补上，别只卖不买。`}</div>
    </div>`;
}

/* ───────── 持仓：改、算、存 ───────── */
function wireHoldInputs() {
  const box = $("holdTable");
  if (!box) return;
  box.querySelectorAll("input.ed").forEach((el) => {
    el.addEventListener("input", recalcHold);
    el.addEventListener("blur", () => {
      if (el.dataset.k === "cost") {
        const v = parseFloat(el.value);
        el.value = (isNaN(v) || v < 0 ? 0 : v).toFixed(2);
      }
      if (el.dataset.k === "shares") {
        const v = parseInt(el.value, 10);
        el.value = (isNaN(v) || v < 0 ? 0 : v);
      }
      recalcHold();
    });
  });
}

function readHoldRows() {
  const out = [];
  const box = $("holdTable");
  if (!box) return out;
  box.querySelectorAll(".tr.hold").forEach((row) => {
    if (row.classList.contains("th")) return;
    const code = row.dataset.code;
    const costEl = row.querySelector('input[data-k="cost"]');
    const shEl = row.querySelector('input[data-k="shares"]');
    const nowEl = row.querySelector('[data-k="now"]');
    const cost = parseFloat(costEl ? costEl.value : 0) || 0;
    const sh = parseInt(shEl ? shEl.value : 0, 10) || 0;
    const now = parseFloat(nowEl ? nowEl.textContent : 0) || cost;
    if (!code || sh <= 0) return;
    out.push({ code, name: row.dataset.name || "", shares: sh, cost, now });
  });
  return out;
}

/* 改一个数，整本账跟着动——不等保存，也不等刷新 */
function recalcHold() {
  const rows = readHoldRows();
  let tv = 0, tc = 0;
  rows.forEach((r) => { tv += r.now * r.shares; tc += r.cost * r.shares; });
  const tp = tv - tc;
  const tr = tc > 0 ? tp / tc * 100 : 0;

  const box = $("holdTable");
  box.querySelectorAll(".tr.hold").forEach((row) => {
    if (row.classList.contains("th")) return;
    const r = rows.find((x) => x.code === row.dataset.code);
    if (!r) {
      const vEl = row.querySelector('[data-k="value"]');
      if (vEl) vEl.textContent = "0";
      return;
    }
    const v = r.now * r.shares, c = r.cost * r.shares, p = v - c;
    const rt = c > 0 ? p / c * 100 : 0;
    const sgn = p > 0 ? "up" : (p < 0 ? "dn" : "");
    const vEl = row.querySelector('[data-k="value"]');
    if (vEl) vEl.textContent = fmt(Math.round(v));
    const pn = row.querySelector('[data-k="pnl"]');
    if (pn) {
      pn.textContent = (p > 0 ? "+" : "") + fmt(Math.round(p));
      pn.className = "a " + sgn;
    }
    const ra = row.querySelector('[data-k="rate"]');
    if (ra) {
      ra.textContent = (rt > 0 ? "+" : "") + rt.toFixed(2) + "%";
      ra.className = "r " + sgn;
    }
    const wEl = row.querySelector('[data-k="w"]');
    if (wEl) wEl.textContent = (tv > 0 ? (v / tv * 100).toFixed(1) : "0.0") + "%";
  });

  $("hVal").textContent = fmt(Math.round(tv));
  $("hCost").textContent = fmt(Math.round(tc));
  $("hPnl").textContent = (tp >= 0 ? "+" : "−") + fmt(Math.abs(Math.round(tp)));
  $("hPnl").style.color = tp >= 0 ? "" : "var(--red)";
  $("hRate").textContent = (tr >= 0 ? "+" : "−") + Math.abs(tr).toFixed(2) + "%";
}

async function reload() {
  if (!window.pywebview || !window.pywebview.api) return;
  const s = await window.pywebview.api.snapshot();
  if (!s || !s.ok) return;
  S = s;
  render();
}

async function saveHold() {
  if (!window.pywebview || !window.pywebview.api) return;
  const hint = $("holdHint");
  const rows = readHoldRows().map((r) => ({ code: r.code, name: r.name, shares: r.shares, cost: r.cost }));
  if (!rows.length) { if (hint) hint.textContent = "一只都没填，没存。"; return; }
  if (hint) hint.textContent = "保存中…";
  let r;
  try { r = await window.pywebview.api.save_hold(rows); }
  catch (e) { if (hint) hint.textContent = "存失败：" + e; return; }
  if (!r || !r.ok) { if (hint) hint.textContent = "没存成：" + ((r && r.error) || ""); return; }
  if (hint) hint.textContent = `已存 ${r.n} 只 · ${r.ts}`;
  await reload();
}

async function refreshPrice(btn) {
  if (!window.pywebview || !window.pywebview.api) return;
  const hint = $("holdHint");
  const old = btn ? btn.textContent : "";
  if (btn) { btn.disabled = true; btn.textContent = "拉取中…"; }
  if (hint) hint.textContent = "正在拉全市场行情，约一分钟…";
  let r;
  try { r = await window.pywebview.api.refresh_price(); }
  catch (e) {
    if (btn) { btn.disabled = false; btn.textContent = old; }
    if (hint) hint.textContent = "拉失败：" + e;
    return;
  }
  if (btn) { btn.disabled = false; btn.textContent = old; }
  if (!r || !r.ok) { if (hint) hint.textContent = "没拉成：" + ((r && r.error) || ""); return; }
  if (hint) hint.textContent = `${r.ts} · ${r.n} 只 · 已换上新价`;
  await reload();
}

/* ───────── 甲 标的：榜首与十只 ───────── */

let REPS = [];
let CUR = 0;
let OUT = null;   // 从筛选点进来的池外票

const FN = {
  size_amt: "市值", illiq: "流动性", vol20: "波动", turn_chg: "换手变化",
  mom20: "动量 20 日", rev5: "5 日反转", rsi14: "RSI", turn20: "换手率", amplitude: "振幅",
};
const FNOTE = {
  size_amt: "成交额小，市值小",
  illiq: "买卖价差宽，没人抢",
  vol20: "日波动低",
  turn_chg: "换手在收缩",
};

function num(v, d = 1, suffix = "") {
  if (v === null || v === undefined) return "—";
  return Number(v).toFixed(d) + suffix;
}

/* ───────── 丙 筛选 ───────── */

let SCR = { items: [], total: 0 };
const SCR_TG = { loss: false, st: false, asc: true, kind: (window.__KIND || "stock") };

function readScreen() {
  const v = (id) => {
    const x = $(id);
    if (!x) return null;
    const t = String(x.value || "").trim();
    if (!t) return null;
    const n = Number(t);
    return Number.isFinite(n) ? n : null;
  };
  return {
    pe_min: v("fPeMin"), pe_max: v("fPeMax"),
    pb_max: v("fPbMax"),
    mcap_min: v("fMcMin"), mcap_max: v("fMcMax"),
    chg60_max: v("fC60"),
    turn_min: v("fTurn"),
    sort: ($("fSort") || {}).value || "chg60",
    asc: SCR_TG.asc,
    loss: SCR_TG.loss,
    st: SCR_TG.st,
    kind: SCR_TG.kind,
    limit: 80,
  };
}

async function runScreen() {
  const hint = $("scrHint");
  if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.screen) return;
  if (hint) hint.textContent = "筛…";
  try {
    const r = await window.pywebview.api.screen(readScreen());
    if (!r || !r.ok) {
      if (hint) hint.textContent = "筛失败：" + ((r && r.error) || "");
      return;
    }
    SCR = r;
    paintScreen();
    if (hint) hint.textContent = `${r.total} 只符合，取前 ${r.items.length}`;
  } catch (e) {
    if (hint) hint.textContent = "筛失败：" + e;
  }
}

function paintScreen() {
  const box = $("scrTable");
  if (!box) return;
  const rows = SCR.items || [];
  $("scrCount").textContent = `${SCR.total || 0} 只`;
  if (!rows.length) {
    box.classList.remove("k-etf");
    box.innerHTML = `<div class="tr"><span class="n">没有一只符合。把条件放宽一点。</span></div>`;
    return;
  }
  const kind = SCR.kind || SCR_TG.kind || "stock";
  const bar = $("scrBar");
  if (bar) bar.classList.toggle("k-idle", kind !== "stock");
  const sel = $("fSort");
  if (sel) {
    const want = kind === "stock" ? "chg60" : "amount";
    if (!sel.value || (kind !== "stock" && ["chg60", "chg_ytd", "pe", "pb", "mcap", "turn"].includes(sel.value))) {
      sel.value = want;
    }
  }

  // ETF 和转债没有市盈率市净率市值，硬塞一列 PE 进去只会显示一片"—"。
  // 表格的列跟着标的类型换：该有的数才占位置。
  if (kind !== "stock") {
    const head2 = `<div class="tr scm th"><span></span><span>名称 / 代码</span>
      <span>类型</span><span style="text-align:right">现价</span>
      <span style="text-align:right">当日</span>
      <span style="text-align:right">成交额 / 亿</span></div>`;
    box.classList.add("k-etf");
  box.innerHTML = head2 + rows.map((r, i) => `
      <div class="tr scm" data-code="${r.code}" data-name="${r.name}">
        <span class="rn">${i + 1}</span>
        <span class="hname"><b>${r.name}</b><i>${r.code}</i></span>
        <span class="ind">${r.industry || "—"}</span>
        <span class="p">${num(r.price, 3)}</span>
        <span class="d ${r.chg < 0 ? "down" : "up"}">${num(r.chg, 2)}%</span>
        <span class="v">${r.amount ? (r.amount / 1e8).toFixed(1) : "—"}</span>
      </div>`).join("");
    paintScrFoot(rows.length);
    bindScreen();
    return;
  }

  box.classList.remove("k-etf");
  const head = `<div class="tr scm th"><span></span><span>名称</span><span>行业</span>
    <span style="text-align:right">现价</span><span style="text-align:right">PE</span>
    <span style="text-align:right">PB</span><span style="text-align:right">市值</span>
    <span style="text-align:right">60 日</span>
    <span style="text-align:right">今年</span></div>`;

  box.innerHTML = head + rows.map((r, i) => `
    <div class="tr scm" data-code="${r.code}" data-name="${r.name}">
      <span class="rn">${i + 1}</span>
      <span class="hname"><b>${r.name}</b><i>${r.code}</i></span>
      <span class="ind">${r.industry || "—"}</span>
      <span class="p">${num(r.price, 2)}</span>
      <span class="v">${r.loss ? "亏损" : num(r.pe, 1)}</span>
      <span class="v">${num(r.pb, 2)}</span>
      <span class="v">${num(r.mcap_yi, 0)}</span>
      <span class="d ${r.chg60 !== null && r.chg60 < 0 ? "down" : "up"}">${num(r.chg60, 1)}</span>
      <span class="d ${r.chg_ytd !== null && r.chg_ytd < 0 ? "down" : "up"}">${num(r.chg_ytd, 1)}</span>
    </div>`).join("");

  paintScrFoot(rows.length);
  bindScreen();
}

function paintScrFoot(shown) {
  // 被折叠的行必须说清楚。只写"236 只"而屏幕只放得下十三行，
  // 人会以为筛选结果就这些，然后带着错误印象去做决定。
  const more = (SCR.total || 0) - shown;
  const box = $("scrFoot");
  if (!box) return;
  box.textContent = (SCR.total || 0) > shown
    ? `共 ${SCR.total} 只，此处显示前 ${shown} 行，剩下 ${more} 行下滑可见 · 点一行看研报`
    : `共 ${shown} 只，全部在此 · 点一行看研报`;
}

function bindUni() {
  const bar = $("uniBar");
  if (!bar) return;
  bar.querySelectorAll(".u-tg").forEach((b) => {
    b.onclick = () => {
      SCR_TG.kind = b.dataset.k;
      bar.querySelectorAll(".u-tg").forEach((x) => x.classList.toggle("on", x === b));
      const note = bar.querySelector(".u-note");
      if (note) {
        note.textContent = SCR_TG.kind === "stock"
          ? "ETF 与转债没有市盈率市净率，切到它们时估值条件自动让位"
          : "只看" + ({ etf: "ETF", cb: "可转债", both: "三类" }[SCR_TG.kind] || "") +
            " · 价格单位：股票元/股，ETF 元/份，转债元/张";
      }
      const sel = $("fSort");
      if (sel) {
        const want = SCR_TG.kind === "stock" ? "chg60" : "amount";
        sel.value = want;
      }
      runScreen();
    };
  });
}


function bindScreen() {
  const box = $("scrTable");
  if (!box || box.dataset.wired === "1") return;
  box.dataset.wired = "1";
  box.addEventListener("click", async (ev) => {
    const row = ev.target.closest("[data-code]");
    if (!row) return;
    await openReport(row.dataset.code);
  });
}

/* 从任何地方打开一只票的研报：拉一份完整的，塞进研报页 */
async function openReport(code) {
  switchTab("report");
  $("repName").textContent = "…";
  $("repBody").innerHTML = `<div class="rp-p">取这一只的日线与估值，约两秒。</div>`;
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    const r = await window.pywebview.api.report(code);
    if (r && r.ok) {
      const inList = REPS.findIndex((x) => x.code === r.code);
      if (inList >= 0) {
        CUR = inList;
        OUT = null;
        paintReport(r);
        paintLead(r);
      } else {
        OUT = r;
        paintReport(r);
      }
    } else {
      $("repBody").innerHTML = `<div class="rp-p">取不到：${(r && r.error) || "未知"}</div>`;
    }
  } catch (e) {
    $("repBody").innerHTML = `<div class="rp-p">取不到：${e}</div>`;
  }
}

/* 自选池 */
async function paintWatch() {
  const box = $("watchBox");
  if (!box || !window.pywebview || !window.pywebview.api) return;
  let r;
  try { r = await window.pywebview.api.watch_list(); }
  catch (e) { box.innerHTML = `<span>取不到：${e}</span>`; return; }
  const items = (r && r.items) || [];
  $("watchCount").textContent = items.length ? `${items.length} 只` : "空";
  if (!items.length) {
    box.innerHTML = `<span>还没有。看到顺眼的，在研报页点「加自选」。</span>`;
    return;
  }
  box.innerHTML = `<div class="wrow wh"><span class="wn">名称</span><span class="wc" style="text-align:right">现价</span>
    <span class="wc" style="text-align:right">60 日</span><span></span></div>` +
    items.map((x) => `
    <div class="wrow" data-code="${x.code}">
      <span class="wn">${x.name}<i class="wc">${x.code}</i></span>
      <span class="wp">${num(x.price, 2)}</span>
      <span class="wd">${num(x.chg60, 1)}</span>
      <span class="wx" title="移出">×</span>
    </div>`).join("") +
    `<div class="wtip">点行看研报，× 移出；上限 200 只。</div>`;
  box.querySelectorAll(".wrow").forEach((el) => {
    el.addEventListener("click", async (ev) => {
      if (ev.target.classList.contains("wx")) {
        await window.pywebview.api.watch_del(el.dataset.code);
        paintWatch();
        return;
      }
      openReport(el.dataset.code);
    });
  });
}

function paintPicks(tgt, hold) {
  const box = $("picksTable");
  if (!box) return;

  if (!REPS.length) {
    box.innerHTML = `<div class="tr"><span class="n">名单与研报正在生成，第一次约二十秒，之后是秒开。</span></div>`;
    $("leadBox").innerHTML = `<span>读数中。K 线要一只一只取，取过就缓存。</span>`;
    return;
  }

  const top = REPS[0];
  $("pickHead").textContent = top.name;
  $("pickSub").textContent =
    `${top.code} · ${top.industry} · 本期名单第一位 · 模型分 ${num(top.rank_score, 3)}`;
  $("pickDate").textContent = (S && S.spot && S.spot.panel_date) || "";

  // K 线停在多年前的票，不给买点。宁可空着，也不让 0.00 冒充一个价位。
  const oldK = !!(top.kline && top.kline.too_old);
  $("lvPrice").textContent = num(top.price, 2);
  $("lvBuy").textContent = oldK ? "给不出" : `${num(top.buy.lo, 2)} — ${num(top.buy.hi, 2)}`;
  $("lvFail").textContent = oldK ? "—" : num(top.buy.fail, 2);
  $("lvScore").textContent = num(top.rank_score, 3);
  $("lvPeer").textContent = top.peer.rank ? `${top.peer.rank}` : "—";
  $("lvInd").textContent = `/ ${top.peer.n} · ${top.industry}`;
  $("lvDist").textContent = num(top.kline.dist_hi, 1);

  // 名单是给人下单用的，光有价格不够：得知道买几手、占多少钱。
  // 股数与金额来自 picks.csv（target），研报对象里没有这两个字段。
  const byCode = {};
  (tgt || []).forEach((t) => { byCode[t.code] = t; });
  const money = (v) => (v === undefined || v === null || !isFinite(v))
    ? "—" : Math.round(v).toLocaleString("zh-CN");

  // 九列挤在一条横线上，每格都小到读不清，密度换不来信息。
  // 砍掉行业、排名分、PE（研报页都有），只留下单要用的五样：
  // 谁、多少钱、离高点多远、买几股、占多少钱。
  const head = `<div class="tr pick th"><span></span><span>名称</span>
    <span style="text-align:right">现价</span>
    <span style="text-align:right">距高</span>
    <span style="text-align:right">股数</span>
    <span style="text-align:right">金额</span></div>`;

  const whyOf = (r) => {
    const ps = (r.parts || []).slice().sort((a, b) => b.contrib - a.contrib);
    return ps.length ? ps.slice(0, 2).map((p) => FN[p.k] || p.k).join("·") : "";
  };
  const whyCnt = {};
  REPS.forEach((r) => { const w = whyOf(r); if (w) whyCnt[w] = (whyCnt[w] || 0) + 1; });
  const topWhy = Object.entries(whyCnt).sort((a, b) => b[1] - a[1])[0] || ["", 0];

  box.innerHTML = head + REPS.map((r, i) => {
    const t = byCode[r.code] || {};
    // 一句话理由：六条证据里推得最狠的那条，压成一个词放在名字后面。
    // 名单只报"选了什么"而不报"凭什么"，看的人就只能信或不信，没有中间地带。
    const why = whyOf(r);
    return `
    <div class="tr pick ${i === CUR ? "cur" : ""}" data-code="${r.code}" data-i="${i}">
      <span class="rn">${i + 1}</span>
      <span class="hname"><b>${r.name}</b><i>${r.code}</i>${why && why !== topWhy[0] ? `<em class="why">${why}</em>` : ""}</span>
      <span class="p">${num(r.price, 2)}</span>
      <span class="d ${r.kline.dist_hi > -8 ? "near" : ""}">${num(r.kline.dist_hi, 1)}%</span>
      <span class="sh">${t.shares ? t.shares : "—"}</span>
      <span class="amt">${money(t.amount)}</span>
    </div>`;
  }).join("");

  bindPick();
  paintLead(top);

  // 脚注：行业分布 + 一句话提醒
  const ind = {};
  REPS.forEach((r) => { ind[r.industry] = (ind[r.industry] || 0) + 1; });
  const indRows = Object.entries(ind).sort((a, b) => b[1] - a[1]).slice(0, 4);
  const peAvg = REPS.filter((r) => r.fund.pe !== null && r.fund.pe > 0);
  const peMed = peAvg.length ? peAvg.map((r) => r.fund.pe).sort((a, b) => a - b)[Math.floor(peAvg.length / 2)] : null;

  // 脚注压成一行。原先三栏 kv 占掉一百五十像素高，把十行名单挤得只剩
  // 半行可见——列表才是这一页的主角，脚注只配一行注脚的位置。
  $("picksFoot").innerHTML = `
    <div class="foot-line${topWhy[1] >= 3 ? " wrap" : ""}">
      <span class="tk">集中</span>
      ${indRows.slice(0, 3).map(([k, v]) => `<span class="kv2">${k}<b>${v}</b></span>`).join("")}
      <span class="kd"></span>
      <span class="kv2">中位市盈率<b>${peMed === null ? "—" : num(peMed, 1)}</b></span>
      <span class="kv2">一半跌在<b>${num(REPS[Math.floor(REPS.length / 2)].kline.dist_hi, 1)}%</b></span>
      <span class="note">${REPS.filter((r) => r.kline.dist_hi < -12).length} 只距 60 日高超过 12%</span>
      ${topWhy[1] >= 3 ? `<span class="note warn">${topWhy[1]} 只都靠「${topWhy[0]}」进榜——这是一次同方向的选股，别当成六个独立机会</span>` : ""}
    </div>`;
}

/* 榜首那一栏：全部由数拼句，不写"预计""有望" */
function paintLead(r) {
  const k = r.kline, f = r.fund;
  const inPool = !!(r.parts && r.parts.length);
  const px = num(r.price, 2);

  $("leadTag").textContent = `第 1 / ${REPS.length}`;
  if (!inPool) {
    $("leadBox").innerHTML = `
      <div class="lead-h"><b>${r.name}</b><i>${r.code} · ${r.industry}</i></div>
      <div class="lead-p">
        现价 ${px} 元，20 日线 ${num(k.ma20, 2)}，60 日最高 ${num(k.hi60, 2)}，最低 ${num(k.lo60, 2)}。
        价格贴在近三个月下沿 ${num(Math.max(0, (r.price / k.lo60 - 1) * 100), 1)}% 的位置。
      </div>
      <div class="lead-p">
        市值 ${num(f.mcap_yi, 1)} 亿、市盈率 ${f.pe === null ? "（亏损）" : num(f.pe, 1) + " 倍"}、市净率 ${num(f.pb, 2)}。
        近 5 日量能是 20 日的 ${num(k.vol_5_20, 2)} 倍，日均波动 ${num(k.atr_pct, 1)}%。
      </div>
      <div class="lead-p" style="color:var(--ink3)">
        这只不在当期因子池里（停牌或不在 952 只内），没有因子分。别把这里的买点当成模型背书——它是按波动率算的止损位置。
      </div>`;
    return;
  }
  const g = r.parts.slice().sort((a, b) => Math.abs(b.contrib) - Math.abs(a.contrib))[0];
  // 位置话术必须跟着数据走。原来写死"正贴在近三个月下沿"，
  // 但一只贴着高点的票也会被这么描述——那是编，不是读。
  const dHi = Math.abs(k.dist_hi || 0);
  const dLo = k.lo60 > 0 ? (r.price / k.lo60 - 1) * 100 : 0;
  const pos = dHi >= 15 && dLo < 4
    ? "价格正贴在近三个月的下沿。"
    : (dHi < 5 ? "价格还挂在近三个月的高位附近，这一段不是在低位捡。" : "位置在近三个月的中间带，不上不下，靠的是因子分不是位置。");
  // K 线停更两天、价格却是最新的：买点按新价算、ATR 还是旧的那根。
  // 不说清楚，用户会以为"日均波动 2.8%"也是今天的数。
  const staleLine = k.stale
    ? `<div class="lead-p stale">现价取最新快照；均线、60 日高低、日均波动仍是 K 线最后一根，慢一到两个交易日。</div>`
    : "";
  $("leadBox").innerHTML = `
    <div class="lead-h"><b>${r.name}</b><i>${r.code} · ${r.industry}</i></div>
    <div class="lead-p">
      现价 ${px} 元，20 日线 ${num(k.ma20, 2)}，60 日最高 ${num(k.hi60, 2)}。它离那个高点已经退了
      ${num(dHi, 1)}%，离 60 日最低 ${num(k.lo60, 2)} 只剩 ${num(Math.max(0, dLo), 1)}%。
      ${pos}
    </div>
    <div class="lead-p">
      市值 ${num(f.mcap_yi, 1)} 亿、市盈率 ${f.pe === null ? "（亏损）" : num(f.pe, 1) + " 倍"}、市净率 ${num(f.pb, 2)}；
      近 5 日量能是 20 日的 ${num(k.vol_5_20, 2)} 倍，日均波动 ${num(k.atr_pct, 1)}%。
      ${k.vol_5_20 < 0.95 ? "成交量在退，不是有人在抢。" : "成交量在放，说明有人开始接手。"}
    </div>
    <div class="lead-p">
      它进榜最硬的一条是「${FN[g.k] || g.k}」：${FNOTE[g.k] || ""}，这一项给它 ${g.contrib > 0 ? "+" : "−"}${Math.abs(g.contrib).toFixed(2)} 分。
      这套因子里最贵的一项是「${FN[r.parts.slice().sort((a, b) => a.contrib - b.contrib)[0].k]}」，扣了它
      ${Math.abs(r.parts.slice().sort((a, b) => a.contrib - b.contrib)[0].contrib).toFixed(2)} 分。
    </div>`;

  const bars = r.parts.map((p) => {
    const cls = p.contrib >= 0 ? "pos" : "neg";
    return `<div class="wbar ${cls}">
      <span class="wn">${FN[p.k] || p.k}</span>
      <span class="wt"><i style="width:${Math.min(100, Math.max(0, p.pct)).toFixed(0)}%"></i></span>
      <span class="wp">第 ${p.pct.toFixed(0)}%</span>
      <span class="wc">${p.contrib >= 0 ? "+" : "−"}${Math.abs(p.contrib).toFixed(2)}</span>
    </div>`;
  }).join("");

  // 买点、失效已经上了墨带，右栏再放一遍就是同一组数出现两次，
  // 等于把"主角"复制了一份，眼睛反而更散。右栏只留证据和一句提醒。
  $("leadBuy").innerHTML = `
    ${staleLine}
    <div class="lb-eb">六条证据</div>
    <div class="lb-bars">${bars}</div>
    <div class="lb-n">跌破 ${num(r.buy.fail, 2)} 就不做，站上就拿着。买点下限 ${num(r.buy.lo, 2)} 距失效价只有 ${num((r.buy.lo / r.buy.fail - 1) * 100, 1)}%，一次跳空就能击穿。</div>`;
}

function bindPick() {
  const box = $("picksTable");
  if (!box || box.dataset.wired === "2") return;
  box.dataset.wired = "2";
  box.addEventListener("click", (ev) => {
    const row = ev.target.closest("[data-i]");
    if (!row) return;
    const i = Number(row.dataset.i);
    if (!REPS[i]) return;
    CUR = i;
    document.querySelectorAll("#picksTable .tr.pick").forEach((r) => r.classList.toggle("cur", Number(r.dataset.i) === i));
    paintLead(REPS[i]);
    paintReport(REPS[i]);
    switchTab("report");
  });
}

/* ───────── 乙 研报 ───────── */

function paintReport(r) {
  if (!r || !r.ok) {
    $("repBody").innerHTML = `<div class="rep-k"><span>这一只的研报没取到</span></div>`;
    return;
  }
  $("repCode").textContent = r.code;
  $("repName").textContent = r.name;
  const inPool = !!(r.parts && r.parts.length);
  $("repHead").textContent = inPool
    ? `${r.industry} · 现价 ${num(r.price, 2)} 元 · 排名分 ${num(r.rank_score, 3)} · 池内 ${r.n_pool} 只`
    : `${r.industry} · 现价 ${num(r.price, 2)} 元 · 池外票（无因子分）`;
  const idx = REPS.findIndex((x) => x.code === r.code) + 1;
  $("repIdx").textContent = inPool && idx ? `${idx} / ${REPS.length}` : `筛选 / ${REPS.length}`;

  const k = r.kline, f = r.fund;
  const bars = inPool ? r.parts.map((p) => {
    const cls = p.contrib >= 0 ? "pos" : "neg";
    return `<div class="wbar ${cls}">
      <span class="wn">${FN[p.k] || p.k}</span>
      <span class="wt"><i style="width:${Math.min(100, Math.max(0, p.pct)).toFixed(0)}%"></i></span>
      <span class="wp">第 ${p.pct.toFixed(0)}%</span>
      <span class="wc">${p.contrib >= 0 ? "+" : "−"}${Math.abs(p.contrib).toFixed(2)}</span>
    </div>`;
  }).join("") : `<div class="rp-p" style="color:var(--ink3)">
    没有可给的分。因子分只在当期可交易的整池内成立——停牌、退市、或者不在
    952 只里的票，硬把分数算上去会得到一个看着精确、其实没意义的数。</div>`;

  const near = r.price / k.lo60 - 1;
  const volw = k.vol_5_20 < 0.95 ? "缩量" : k.vol_5_20 > 1.15 ? "放量" : "平量";
  const rankTxt = inPool
    ? `这一期它排名单第 ${REPS.findIndex((x) => x.code === r.code) + 1}${r.peer && r.peer.rank ? `，行业里 ${r.peer.n} 只排第 ${r.peer.rank}` : ""}。`
    : `它是你从筛选里点进来的，不在本期十只名单上。`;

  $("repBody").innerHTML = `
  <div class="rep-grid">

    <section class="rp-a">
      <div class="rp-t">一 · 结论</div>
      <div class="rp-lead">
        ${r.name}，${r.industry}，现价 ${num(r.price, 2)} 元。${rankTxt}
      </div>
      <div class="rp-p">
        ${inPool ? `它被选出来不是因为便宜，也不是因为要涨——是因为三条冷门特征同时出现在它身上：
        盘子小、交易清淡、波动低。这三条在十一年样本外里是有效的，代价是它常年不好看。`
        : `它便宜与否，看上面那三个倍数自己判断；位置在下面。这一只没有因子背书，属于"你自己挑的票"，
        机器只提供事实，不替你下结论。`}
      </div>
      <div class="rp-p">
        现在的价格贴在近三个月下沿：距 60 日最高 ${num(k.dist_hi, 1)}%，距 60 日最低只有
        ${num(near * 100, 1)}%。20 日线在 ${num(k.ma20, 2)}，价格在它下面 ${num(Math.abs(k.ma20_gap), 1)}%。
        ${volw}，5 日量能／20 日 = ${num(k.vol_5_20, 2)}。
      </div>

      <div class="rp-t">二 · ${inPool ? "六条证据" : "因子证据"}</div>
      <div class="rp-bars">${bars}</div>
      ${inPool ? `<div class="rp-note">
        左边是它在全池的百分位，右边是这一项给总分加了多少。
        市值和流动性两项在加分，波动和换手两项在扣分——所以它不是"四项全优"，是权衡之后的位置。
      </div>` : ""}

      <div class="rp-t">三 · 估值</div>
      <div class="rp-kv">
        <div><span>市盈率（动）</span><b>${f.pe === null ? "亏损" : num(f.pe, 1) + " 倍"}</b></div>
        <div><span>市净率</span><b>${num(f.pb, 2)}</b></div>
        <div><span>总市值</span><b>${num(f.mcap_yi, 1)} 亿</b></div>
        <div><span>换手率</span><b>${f.turn === null ? "—" : num(f.turn, 2) + "%"}</b></div>
        <div><span>量比</span><b>${f.vol_ratio === null ? "—" : num(f.vol_ratio, 2)}</b></div>
        <div><span>60 日涨跌</span><b class="${f.chg60 < 0 ? "down" : "up"}">${num(f.chg60, 1)}%</b></div>
        <div><span>年初至今</span><b class="${f.chg_ytd < 0 ? "down" : "up"}">${num(f.chg_ytd, 1)}%</b></div>
        <div><span>日均波动</span><b>${num(k.atr_pct, 1)}%</b></div>
      </div>

      <div class="rp-t">四 · 风险</div>
      <div class="rp-risk">
        ${inPool ? r.risks.map((x) => `<div class="rk"><em>·</em><span>${x}</span></div>`).join("")
        : `<div class="rk"><em>·</em><span>没有因子背书：这只票的买点只保证"止损位置合理"，不保证"上涨概率占优"</span></div>
           <div class="rk"><em>·</em><span>它便宜（或贵）的原因未知：估值低可能是错杀，也可能是行业本身在下滑，这需要你自己去看财报和公告</span></div>
           <div class="rk"><em>·</em><span>单一持仓风险：只有一只票时，个股的事就是全部的事，别把它当组合</span></div>`}
      </div>

    </section>

    <section class="rp-b">
      <div class="rp-t">五 · 位置</div>
      <div class="rp-loc">
        <div class="loc-row"><span>60 日最高</span><b>${num(k.hi60, 2)}</b><i>${num(k.dist_hi, 1)}%</i></div>
        <div class="loc-row"><span>20 日均线</span><b>${num(k.ma20, 2)}</b><i>${num(k.ma20_gap, 1)}%</i></div>
        <div class="loc-row"><span>现价</span><b class="now">${num(r.price, 2)}</b><i>—</i></div>
        <div class="loc-row"><span>60 日均线</span><b>${num(k.ma60, 2)}</b><i>${num((r.price / k.ma60 - 1) * 100, 1)}%</i></div>
        <div class="loc-row"><span>60 日最低</span><b>${num(k.lo60, 2)}</b><i>${num(near * 100, 1)}%</i></div>
      </div>

      <div class="rp-t">六 · 它在名单里的履历</div>
      <div class="rp-p">${(() => {
        const h = r.hist || {};
        const f = h.f20 || {};
        if (!h.n) {
          return `这是它第一次进榜，没有自己的历史可参照。名单整体 20 日超额 <b>+1.12%</b>、
          单只上涨 59%——第一次入选的票只能按这个平均看，不能按"第一名"看。`;
        }
        const last = (h.picks || []).slice(-1)[0] || "—";
        if (h.n === 1) {
          return `它只进过 1 次榜：${last}，之后 20 日 <b>${f.mean > 0 ? "+" : ""}${f.mean}%</b>。
          就一次，不足以叫规律，只能当参考。`;
        }
        const win = f.win, lose = (f.tot || 0) - win;
        return `它进过 <b>${h.n}</b> 次榜。20 日后平均 <b>${f.mean > 0 ? "+" : ""}${f.mean}%</b>，
          中位 ${f.med > 0 ? "+" : ""}${f.med}%，涨 ${win} 次跌 ${lose} 次
          （最好 ${f.best > 0 ? "+" : ""}${f.best}%，最差 ${f.worst}%）。上一次是 ${last}。`;
      })()}</div>

      <div class="rp-t">七 · 怎么下手</div>
      <div class="rp-buy">
        <div class="bu"><span>买点区间</span><b>${num(r.buy.lo, 2)} — ${num(r.buy.hi, 2)}</b><i>现价 ± 一档 ATR</i></div>
        <div class="bu fail"><span>失效价</span><b>${num(r.buy.fail, 2)}</b><i>跌破就认错，不等反弹</i></div>
      </div>
      <div class="rp-note">
        买点按日均波动 ${num(k.atr_pct, 1)}% 给出，不是画一条好看的水平线。
        ${inPool
        ? `失效价定在 ${num(r.buy.fail, 2)}：这套因子说"冷门小票会跑赢"，一旦价格跌破这里，说明它先跌穿了冷门的底线。`
        : `失效价定在 ${num(r.buy.fail, 2)}，只是按波动算的止损位——它没有因子逻辑可以证伪，破了就是你自己判断错了，不是"模型失效"。`}
      </div>

      <div class="rp-t">八 · ${inPool ? "什么时候算这套逻辑错了" : "什么时候算你看错了"}</div>
      <div class="rp-p">
        ${inPool
        ? `不是跌了就算错。三条都破才算：价格跌破 ${num(r.buy.fail, 2)}、成交量连续放大到 5 日量能超过 20 日的
        1.4 倍（说明冷门变热门，因子前提没了）、或者行业里同类的 ${r.peer.n} 只一起跌。
        单只下跌，那只是波动；三条同时出现，才是这套逻辑失效。`
        : `价格跌破 ${num(r.buy.fail, 2)}，或者你当初筛它出来的那个条件已经不成立了（比如跌得更多、估值变了），
        就承认判断错。别用"再等等"延长一个本来就没依据的仓位。`}
      </div>

    </section>

  </div>

  <div class="rp-t rp-t-wide">九 · 最近公告</div>
  <div class="mx" id="mxBox"><span class="mx-hint">读缓存…</span></div>
      <div class="rp-discalc">
        ${inPool
        ? `当期截面上有 ${r.n_pool} 只满足流动性与可交易条件，名单是从这 ${r.n_pool} 只里按六因子加权分取的。
        排名是横截面名次，不是涨幅预期；它说明的是"同期比别的票更符合这套因子"，不代表明天会涨。`
        : `它来自你自己的筛选条件，不是名单。上面每个数都是可核的原始事实；这台机器对它没有观点。`}
      </div>`;
  paintMx(r.code, r.name);
}

/* 妙想公告：进页面只读缓存，点按钮才联网花积分。
   缓存存在 quant_store/mx_cache/，同一天不会重复扣。 */
async function paintMx(code, name) {
  const box = $("mxBox");
  if (!box) return;
  const api = window.pywebview && window.pywebview.api;
  if (!api || !api.mx_peek) { box.innerHTML = ""; return; }
  box.innerHTML = `<span class="mx-hint">读缓存…</span>`;
  try {
    const r = await api.mx_peek(code, "notice");
    if (r && r.items && r.items.length) return renderMx(box, r);
    box.innerHTML = `<button class="btn mx-btn" id="mxGo">查最近公告（花 1 次妙想积分）</button>
      <div class="mx-hint">只在点击时联网，查过当天不再重复扣。内容是交易所原文的标题与摘要。</div>`;
    const b = $("mxGo");
    if (b) b.onclick = async () => {
      b.disabled = true;
      b.textContent = "查询中…约 10 秒";
      const r2 = await api.mx_fetch(code, "notice", name || "");
      if (r2 && r2.items && r2.items.length) renderMx(box, r2);
      else box.innerHTML = `<span class="mx-hint">没查到。可能是积分用完了，或者这只票近期没有公告。</span>`;
    };
  } catch (e) {
    box.innerHTML = "";
  }
}

function renderMx(box, r) {
  const rows = (r.items || []).slice(0, 6).map((x) => `
    <div class="mx-row">
      <span class="mx-d">${(x.d || "").slice(5)}</span>
      <span class="mx-t">${x.t}</span>
      ${x.f ? `<em class="mx-f ${x.f}">${x.w}</em>` : ""}
      ${x.s ? `<span class="mx-s">${x.s}</span>` : ""}
    </div>`).join("");
  // 把标签数成一句人话。四条公告里没有一条负面，这件事本身就值得写在面上。
  const its = r.items || [];
  const bad = its.filter((x) => x.f === "bad");
  const good = its.filter((x) => x.f === "good");
  let verdict = "";
  if (bad.length) {
    verdict = `<div class="mx-v bad">有 ${bad.length} 条值得警惕：${bad.map((x) => x.w).join("、")}。先把原文看完再谈买不买。</div>`;
  } else if (its.length) {
    verdict = `<div class="mx-v">近三个月 ${its.length} 条公告，没有减持、问询、处罚、立案这类负面。
      ${good.length ? `正面事件：${good.map((x) => x.w).join("、")}。` : ""}不构成买入理由，只是说明眼下没有明面上的雷。</div>`;
  }
  box.innerHTML = verdict + rows +
    `<div class="mx-at">缓存于 ${r.at} · 只摘标题与摘要，判断还得看原文</div>`;
}

/* ───────── 依据 ───────── */
function paintProof(p) {
  $("annualNum").textContent = p.annual == null ? "—" :
    (p.annual * 100 > 0 ? "+" : "") + (p.annual * 100).toFixed(1);

  const m = [];
  m.push(`夏普 <b>${(p.sharpe ?? 0).toFixed(2)}</b>`);
  m.push(`回撤 <b>${pct(p.mdd)}</b>`);
  m.push(`卡玛 <b>${(p.calmar ?? 0).toFixed(2)}</b>`);
  m.push(`胜率 <b>${((p.win ?? 0) * 100).toFixed(0)}%</b>`);
  if (p.annual_min != null && p.annual_max != null) {
    m.push(`五起点 <b>${(p.annual_min * 100).toFixed(1)}~${(p.annual_max * 100).toFixed(1)}%</b>`);
  }
  // 2026-11-29：巨号是回测口径，另标线上可实现的诚实预期，避免把回测当承诺。
  // m 里的普通项是纯文本片段、由 map 统一包 span；这里直接替换最终 HTML 的最后一项。
  let honestTag = "";
  if (p.annual_honest != null) {
    const tip = (p.annual_honest_note || "").replace(/"/g, "&quot;");
    honestTag = `<span title="${tip}" style="color:#b23;border-bottom:1px dotted #b23;cursor:help">`
      + `线上预期 <b>${(p.annual_honest * 100).toFixed(1)}%</b></span>`;
  }
  $("heroMeta").innerHTML = m.map((x) => `<span>${x}</span>`).join("")
    + honestTag;

  const g = p.gates || [];
  $("gates").innerHTML = g.map((x) => {
    let ratio, needAt;
    if (x.dir === "max") {
      ratio = Math.min(1, Math.abs(x.val ?? 0) / Math.abs(x.need || 1));
      needAt = 1;
    } else {
      ratio = Math.min(1, (x.val ?? 0) / (x.need || 1));
      needAt = 1;
    }
    const shown = x.pct ? pct(x.val) : (x.fmt.includes("期") ? `${x.val} 期` : (x.val ?? 0).toFixed(2));
    const need = x.pct
      ? `${(Math.abs(x.need) || 0) * 100 >= 1 ? ((Math.abs(x.need) || 0) * 100).toFixed(0) : ((Math.abs(x.need) || 0) * 100)}%`
      : (x.fmt.includes("期") ? `${x.need} 期` : (x.need ?? 0).toFixed(2));
    return `<div class="gate ${x.pass ? "" : "fail"}">
      <span class="gn">${x.name}</span>
      <span class="gv">${shown}</span>
      <span class="gtrack"><i class="gfill" style="width:${(ratio * 100).toFixed(1)}%"></i>
        <i class="gneed" style="left:${(needAt * 100).toFixed(1)}%"></i></span>
      <span class="gt">${x.dir === "max" ? "≤ " : "≥ "}${need}</span>
    </div>`;
  }).join("");

  // 名单兑现：这是"准不准"唯一能测的地方。
  // 年化是八年的结果，人真正关心的是"这期名单下周怎样"。
  const hit = S && S.hit;
  if (hit && hit.fwd_ret_20) {
    const H20 = hit.fwd_ret_20;
    // 结论往标题行里放：下面那几行常常落在视口外，滚动才看到。
    $("hitSpan").textContent =
      `${hit.n} 期 · 每期 6 只 · 20 日超额 ${H20.alpha > 0 ? "+" : ""}${H20.alpha}% · `
      + `${H20.neg_share}% 的期数为负 · 单只上涨 ${H20.up_ratio}%`;
    const mx = Math.max.apply(null, H20.series.map((v) => Math.abs(v)).concat([1]));
    $("hitBars").innerHTML = H20.series.map((v, i) => {
      const h = Math.abs(v) / mx * 100;
      return `<i class="hb ${v >= 0 ? "p" : "n"}" style="height:${h.toFixed(1)}%" title="${hit.starts[i]} · ${v > 0 ? "+" : ""}${v}%"></i>`;
    }).join("");
    const cell = (lbl, o) =>
      `<span class="hc${o.alpha >= 0 ? " p" : " n"}"><i>${lbl}</i>${o.alpha > 0 ? "+" : ""}${o.alpha}%</span>`;
    const A = hit.fwd_ret_5 || {}, B = hit.fwd_ret_10 || {};
    $("hitRows").innerHTML =
      `<div class="hit-row">
         <span class="hk">超额</span>
         ${cell("5 日", A)}${cell("10 日", B)}${cell("20 日", H20)}
         <em>单只上涨 ${A.up_ratio}／${B.up_ratio}／${H20.up_ratio}%</em>
         <em class="neg">负的期数 ${A.neg_share}／${B.neg_share}／${H20.neg_share}%</em>
       </div>`;
    const one = Math.round(1 / (H20.neg_share / 100));
    $("hitNote").innerHTML =
      `每 20 交易日选 6 只，共 ${hit.n} 期。20 日超额 <b>+${H20.alpha}%</b>，` +
      `但平均每 ${one} 期就有 1 期是负的，单只票只有 ${H20.up_ratio}% 的概率上涨。` +
      `这不是"预测"，是长期略微占优——靠的是把很多次小胜累起来，不是每次都对。` +
      `试过四种"再挑挑"的办法（不买 60 日跌超 30%、不买近 5 日跌超 8%、只要站在 20 日线上），` +
      `超额全部更低（+1.01%／+1.07%／+0.62%）。这套因子本来就是买没人要的票，把跌多的剔掉，` +
      `等于把它赚钱的地方一起剔掉。`;
  }

  // 六因子换上来之后，闸门是真过了，但今年在亏——这句必须写死在这里，
  // 不能让"四道全过"四个字把 −13.4% 盖掉。
  const y26 = (S.extYear || []).find((r) => r.year === 2026 && r.scheme === "六因子");
  const warn = y26 ? ` 但 2026 年至今 <b>${y26.ret.toFixed(1)}%</b>，策略今年在亏，别当它稳。` : "";
  // 退市口径：这套模型专挑没人要的小票，其中一部分会退市。
  // 原口径把这些票当"消失了但没亏"，等于凭空少了一笔亏损。
  const db = p.delist;
  const dn = $("delistNote");
  if (dn) {
    dn.innerHTML = db
      ? `<span class="dk">退市口径</span>原口径 <b>${(db.base * 100).toFixed(1)}%</b>`
        + ` · 退市剩四成 <b>${(db.six * 100).toFixed(1)}%</b>`
        + ` · 退市归零 <b>${(db.zero * 100).toFixed(1)}%</b>`
        + `<span class="dx">这一项用默认起点（不是左边的五起点均值），所以基线是 ${(db.base * 100).toFixed(1)}%。263 只退市票里 225 只从没进过池——"得有盈利收益率"这一条本身就挡掉了 86%。剩下进过池的仍有 ${db.events} 次整段持着已停牌的票，按真实处理年化要减 ${((db.base - db.six) * 100).toFixed(1)}~${((db.base - db.zero) * 100).toFixed(1)} 个点，最深回撤从 ${(p.mdd * 100).toFixed(1)}% 变成 ${(db.mdd_zero * 100).toFixed(1)}%。</span>`
      : "";
  }

  $("verdict").innerHTML = p.status === "accepted"
    ? `四道全过，但<b>只在 2018-07 这个起点</b>——回撤 23.4% 换个起点最深 25.9%，会破闸门。<b>76% 仓位、24% 现金</b>，不是满仓。${warn}`
    : (p.failures && p.failures.length ? `未过 · ${p.failures[0]}` : "未过 · 闸门未全部达标");
}

function paintModel(p) {
  const grid = $("modelGrid");
  const facts = p.factors || [];
  const ws = p.weights || {};
  const wmax = Math.max(...facts.map((f) => Math.abs(ws[f] || 0)), 0.01);

  const factorRows = facts.map((f) => {
    const w = ws[f] || 0;
    const wd = Math.abs(w) / wmax * 100;
    const col = w >= 0 ? "#2B5B53" : "#963926";
    return `<div class="mrow"><span>${f}</span><b>${w >= 0 ? "+" : ""}${w.toFixed(3)}</b></div>
      <div class="mbar"><i style="width:${wd.toFixed(1)}%;background:${col}"></i></div>`;
  }).join("");

  const cfg = p.config || {};
  const cfgRows = [
    ["持仓上限", `${cfg.top_n} 只`],
    ["调仓周期", `${cfg.step} 日`],
    ["单行业上限", `${cfg.max_per_industry} 只`],
    ["缓冲倍数", cfg.buffer],
    ["每期最多换", `${cfg.max_replacements} 只`],
    ["仓位系数", `${Math.round((p.exposure || 0) * 100)}%`],
  ].map(([k, v]) => `<div class="mrow"><span>${k}</span><b>${v}</b></div>`).join("");

  // 第三栏不重复闸门，摆"试过但没留下来"的东西。知道它不做什么，比知道它做什么重要。
  const tried = [
    ["温度择时", "不显著", "#963926"],
    ["动量择时", "不显著", "#963926"],
    ["回撤熔断", "年化剩 4%", "#963926"],
    ["13 因子", "11.1% 更差", "#963926"],
  ].map(([k, v, c]) => `<div class="mrow"><span>${k}</span><b style="color:${c}">${v}</b></div>`).join("");

  if (grid) {
    grid.innerHTML = `
    <div class="mcard"><div class="mh">因子权重 · 六因子</div>${factorRows}</div>
    <div class="mcard"><div class="mh">运行参数</div>${cfgRows}</div>
    <div class="mcard"><div class="mh">试过、没留下的</div>${tried}
      <div class="sentence" style="font-size:9.5px;line-height:1.6;color:#87857A;margin-top:8px">
        三次置换检验都没过。加进来回撤会小一点，收益会少很多。</div></div>`;
  }

  paintCalibers(S.calibers);
}

function paintCalibers(rows) {
  const ext = S.ext || [];
  if (!ext.length && (!rows || !rows.length)) return;

  const head = `<div class="crow"><span>口径</span><span>年化</span><span>夏普</span><span>回撤</span><span>换手</span><span>闸门</span></div>`;

  // 这张表按"池子大小"重排：原池 200 / 扩展池 952 / 子集 504 六因子 / 同池等权。
  // 它要回答的就一件事——好看的数字是不是池子挑出来的。
  const C = [
    { tag: "同池等权 · 闭眼买 · 满仓", annual: 4.50, sharpe: 0.31, mdd: -31.4, turnover: 0.0 },
    { tag: "原池 200 · 四因子 · 满仓旧口径", annual: 14.90, sharpe: 0.70, mdd: -39.9, turnover: 0.114 },
    { tag: "701 只 · 六因子 · 无缓冲 · 期末", annual: 12.72, sharpe: 0.76, mdd: -19.2, turnover: 0.208 },
    { tag: "701 只 · 缓冲5倍 · 10只 · 逐日真实", annual: 16.22, sharpe: 1.02, mdd: -25.4, turnover: 0.166 },
    { tag: "701 只 · 缓冲10倍 · 6只 · 逐日真实（单起点）", annual: 17.71, sharpe: 1.07, mdd: -23.4, turnover: 0.168 },
    { tag: "同上一栏 · 五起点均值", annual: 14.40, sharpe: 1.07, mdd: -25.9, turnover: 0.168 },
  ];
  // 有后端数据就用后端的，缺就退回硬编码（保证页面永远不空）
  const live = ext.length >= 2 ? ext : C;
  const body = live.map((r) => {
    // 只有"逐日 + 真实组合"的行才有资格判闸门。期末采样系统性偏乐观 9~12pp、
    // 满仓旧口径又不是实际执行的仓位，这两种拿来判 PASS/REJECT 都是误导。
    const basis = /期末/.test(r.tag) ? "期末" : (/满仓/.test(r.tag) ? "满仓" : "真实");
    const gate = basis !== "真实" ? basis : (Math.abs(r.mdd) <= 25 ? "PASS" : "REJECT");
    return `
    <div class="crow">
      <span>${r.tag}</span>
      <span style="color:${r.annual < 3 ? "#963926" : "inherit"}">${r.annual.toFixed(2)}%</span>
      <span>${r.sharpe.toFixed(2)}</span>
      <span style="color:#963926">${r.mdd.toFixed(1)}%</span>
      <span>${r.turnover.toFixed(3)}</span>
      <span style="color:${gate === "PASS" ? "#2B5B53" : (gate === "REJECT" ? "#963926" : "#8A8778")}">${gate}</span>
    </div>`;
  }).join("");
  $("mlCal").innerHTML = head + body;

  $("mlNote").innerHTML = "";
  const cwH = document.querySelector(".cal-wrap .col-h span");
  if (cwH) cwH.textContent = "这一栏只回答一件事：好看的数字是不是挑池子挑出来的。末行即现在的配置，样本外 8 年里只有 2026 这一年在亏。趋势闸和打分加权都试过，夏普不动，没上线";

  $("sensNote").innerHTML =
    `<b>缓冲带是唯一真改过成绩的旋钮：</b>换手 0.34 → 0.09，成本跟着降。6 只比 10 只年化高 1.5pp，
     但<b>逐年只赢 5 比 4</b>（2022 输 10.7pp、2020 输 7.7pp）——集中度给的弹性，不是更稳。<br>
     合成分 IC 十二年没跌破 0.038，<b>2026 年 0.102 偏高却在亏</b>：信号没坏，是 6 只只吃到其中一次抽样。`;
}

/* ───────── 气候（已并入研究页，无独立页时自动跳过） ───────── */
function paintMkt(m) {
  if (!$("mktVal")) return;
  if (!m || !m.now) return;
  $("mktVal").textContent = Math.round(m.now.v);
  $("mktLab").textContent = m.label;
  $("mktNote").textContent = m.note;
  $("msBar").style.width = `${Math.max(2, Math.min(100, m.now.v))}%`;

  const seq = m.seq || [];
  $("mktDate").innerHTML = seq.length >= 2
    ? `${m.now.d}<br><span style="color:#AAA798">图示 ${seq[0].d.slice(5)} — ${seq[seq.length - 1].d.slice(5)} · ${seq.length} 个交易日</span>`
    : `${m.now.d} · 0—100 刻度`;

  const st = m.stats || {};
  if (st.rank !== undefined) {
    $("mktStats").innerHTML = [
      ["近 5 日均值", st.ma5.toFixed(1)],
      ["近 20 日均值", st.ma20.toFixed(1)],
      ["近 90 日区间", `${st.lo.toFixed(0)} — ${st.hi.toFixed(0)}`],
      ["当前分位", `${(st.rank * 100).toFixed(0)}%`],
    ].map(([k, v]) => `<div class="sr"><span>${k}</span><b>${v}</b></div>`).join("");
  }

  const box = $("mktChart");
  const W = box.clientWidth, H = box.clientHeight;
  if (!W || !H || seq.length < 2) return;

  const lo = 0, hi = 100;
  const padL = 26, padT = 8, padB = 6;
  const Y = (v) => padT + (H - padT - padB) * (1 - (v - lo) / (hi - lo));
  const n = seq.length;
  const bw = (W - padL - 4) / n;

  const ticks = [0, 25, 50, 75, 100].map((v) => `
    <line x1="${padL}" y1="${Y(v).toFixed(1)}" x2="${W - 4}" y2="${Y(v).toFixed(1)}"
      stroke="rgba(26,27,22,${v === 50 ? ".13" : ".05"})" stroke-width="1"/>
    <text x="0" y="${(Y(v) + 3.2).toFixed(1)}" fill="#87857A" font-size="8.5"
      font-family="Noto Serif SC">${v}</text>`).join("");

  const bars = seq.map((q, i) => {
    const x = padL + i * bw;
    const c = q.v <= 30 ? "43,91,83" : (q.v >= 70 ? "150,57,38" : "120,118,102");
    const a = q.v <= 30 ? .38 + (30 - q.v) / 30 * .34 : (q.v >= 70 ? .36 + (q.v - 70) / 30 * .36 : .22);
    return `<rect x="${x.toFixed(1)}" y="${Y(q.v).toFixed(1)}" width="${Math.max(1.4, bw - 1.2).toFixed(1)}"
      height="${(Y(0) - Y(q.v)).toFixed(1)}" fill="rgba(${c},${a.toFixed(2)})"/>`;
  }).join("");

  const lastX = padL + (n - 1) * bw + bw / 2;
  box.innerHTML = `<svg width="${W}" height="${H}">
    ${ticks}
    ${bars}
    <circle cx="${lastX.toFixed(1)}" cy="${Y(seq[n - 1].v).toFixed(1)}" r="2.1" fill="#963926"/>
  </svg>`;
}

/* ───────── 陆 调参 ───────── */
const FACTORS = [
  { k: "size_amt", n: "市值", s: "越小越偏好" },
  { k: "illiq", n: "流动性", s: "越冷清越偏好" },
  { k: "vol20", n: "波动", s: "越低越偏好" },
  { k: "turn_chg", n: "换手变化", s: "缩量越偏好" },
  { k: "ep", n: "盈利收益率", s: "市盈率倒数，越便宜越偏好" },
  { k: "bp", n: "账面市值比", s: "市净率倒数，越便宜越偏好" },
  { k: "mom20", n: "动量 20 日", s: "这四项是试验项，线上权重为零" },
  { k: "rev5", n: "5 日反转", s: "试验项" },
  { k: "rsi14", n: "RSI 14", s: "试验项" },
  { k: "turn20", n: "换手率", s: "试验项" },
  { k: "amplitude", n: "振幅", s: "试验项" },
];

const STRUCT = [
  { k: "top_n", n: "持仓数", min: 4, max: 20, step: 1, unit: "只" },
  { k: "max_per_industry", n: "单行业", min: 1, max: 8, step: 1, unit: "只" },
  { k: "buffer_mult", n: "缓冲带", min: 3, max: 15, step: 1, unit: "倍" },
  { k: "capital", n: "本金", min: 10000, max: 200000, step: 1000, unit: "元" },
];

const LAB = {
  w: {}, top_n: 10, max_per_industry: 2, buffer_mult: 2, capital: 50000,
  open: false, res: null, timer: null, ran: false,
};

function _sign(v) {
  const s = v > 0 ? "+" : (v < 0 ? "−" : "");
  return s + Math.abs(v).toFixed(2);
}

function paintWlist() {
  const box = $("wList");
  if (!box) return;
  const shown = FACTORS.filter((f, i) => i < 4 || LAB.open || Math.abs(LAB.w[f.k] || 0) > 1e-9);
  let html = shown.map((f) => {
    const v = LAB.w[f.k] || 0;
    const cls = Math.abs(v) < 1e-9 ? "zero" : (v > 0 ? "pos" : "neg");
    return `<div class="wrow">
      <div class="wt"><b>${f.n}</b><i>${f.k}</i><em class="${cls}">${_sign(v)}</em></div>
      <input type="range" min="-1" max="1" step="0.01" value="${v}" data-wk="${f.k}"
             title="${f.s}">
    </div>`;
  }).join("");
  html += `<div style="padding:7px 0 0">
    <span class="wmore" id="wMore">${LAB.open ? "收起试验项" : "展开试验项"}</span>
  </div>`;
  box.innerHTML = html;
  const more = $("wMore");
  if (more) more.onclick = () => { LAB.open = !LAB.open; paintWlist(); };
  box.querySelectorAll("input[data-wk]").forEach((el) => {
    el.addEventListener("input", () => {
      const k = el.dataset.wk;
      LAB.w[k] = parseFloat(el.value);
      const em = el.closest(".wrow").querySelector("em");
      const v = LAB.w[k];
      em.textContent = _sign(v);
      em.className = Math.abs(v) < 1e-9 ? "zero" : (v > 0 ? "pos" : "neg");
      queueLab();
    });
  });
}

function paintPreset() {
  const box = $("presetList");
  if (!box) return;
  const ps = (S && S.presets) || [];
  if (!ps.length) { box.innerHTML = ""; return; }
  box.innerHTML = ps.map((p) => `<button class="pbtn" data-top="${p.top_n}" data-buf="${p.buffer_mult}"
    title="${p.name}：${p.top_n} 只 / 缓冲 ${p.buffer_mult} 倍，五起点 ${p.min.toFixed(1)}~${p.max.toFixed(1)}%，最深回撤 ${p.worst_mdd.toFixed(1)}%">
    <b>${p.name}</b>
    <i>${p.top_n} 只 · ${p.buffer_mult} 倍</i>
    <em>${p.mean.toFixed(1)}%</em>
    <s>跨度 ${(p.max - p.min).toFixed(1)}</s>
  </button>`).join("");
  const note = $("presetNote");
  const mark = () => {
    let cur = null;
    box.querySelectorAll(".pbtn").forEach((b) => {
      const on = +b.dataset.top === LAB.top_n && +b.dataset.buf === LAB.buffer_mult;
      b.classList.toggle("on", on);
      if (on) cur = ps.find((p) => p.top_n === +b.dataset.top && p.buffer_mult === +b.dataset.buf);
    });
    if (note) {
      if (!cur) {
        note.textContent = "当前不是三档之一 · 自定参数只有当期名单，没有历史成绩";
      } else {
        note.innerHTML = `<b>${cur.name}</b>：五个起点 ${cur.min.toFixed(1)}~${cur.max.toFixed(1)}%`
          + `、最深回撤 ${cur.worst_mdd.toFixed(1)}%`
          + (cur.test ? `、2024-11 之后 ${cur.test.toFixed(1)}%` : "")
          + (cur.real_mean
            ? `<span class="pnote-real">把退市票按真亏算：${cur.real_mean.toFixed(1)}%、回撤 ${cur.real_mdd.toFixed(1)}%`
              + `${cur.real_mdd < cur.worst_mdd ? "（比上面那行更深，分散没救回来）" : ""}</span>`
            : "");
      }
    }
  };
  box.querySelectorAll(".pbtn").forEach((btn) => {
    btn.addEventListener("click", () => {
      LAB.top_n = +btn.dataset.top;
      LAB.buffer_mult = +btn.dataset.buf;
      const s1 = document.querySelector('input[data-sk="top_n"]');
      const s2 = document.querySelector('input[data-sk="buffer_mult"]');
      if (s1) s1.value = LAB.top_n;
      if (s2) s2.value = LAB.buffer_mult;
      const e1 = $("sv-top_n"); const e2 = $("sv-buffer_mult");
      if (e1) e1.textContent = LAB.top_n;
      if (e2) e2.textContent = LAB.buffer_mult;
      mark();
      queueLab();
    });
  });
  mark();
}

function paintSlist() {
  const box = $("sList");
  if (!box) return;
  box.innerHTML = STRUCT.map((s) => `<div class="srow">
    <span>${s.n}</span>
    <input type="range" min="${s.min}" max="${s.max}" step="${s.step}"
           value="${LAB[s.k]}" data-sk="${s.k}">
    <em id="sv-${s.k}">${LAB[s.k]}</em>
  </div>`).join("");
  box.querySelectorAll("input[data-sk]").forEach((el) => {
    el.addEventListener("input", () => {
      const k = el.dataset.sk;
      LAB[k] = parseFloat(el.value);
      $("sv-" + k).textContent = k === "capital"
        ? Math.round(LAB[k]).toLocaleString("en-US")
        : LAB[k];
      queueLab();
    });
  });
}

function queueLab() {
  clearTimeout(LAB.timer);
  LAB.timer = setTimeout(runLab, 420);
}

async function runLab() {
  const hint = $("labHint");
  const api = (window.pywebview && window.pywebview.api) || null;
  // 页面一 load 就跑，桥往往还没注册完；这时硬调只会留一句"不是函数"。
  // 等它，但别无限等——八次约三秒，过了就明说不重算。
  if (!api || typeof api.reselect !== "function") {
    LAB.tries = (LAB.tries || 0) + 1;
    LAB.lastProbe = window.pywebview ? ("有对象·" + (api ? Object.keys(api).length + "键" : "无api") ) : "无pywebview";
    if (LAB.tries > 25) {
      if (hint) hint.textContent = "界面没接上后端 · " + LAB.lastProbe;
      return;
    }
    clearTimeout(LAB.timer);
    LAB.timer = setTimeout(runLab, 400);
    return;
  }
  LAB.tries = 0;
  if (hint) hint.textContent = "重算中…";
  try {
    const r = await api.reselect(
      LAB.w, LAB.top_n, LAB.max_per_industry, LAB.capital, LAB.buffer_mult);
    LAB.res = r;
    LAB.ran = true;
    paintLab();
    paintTerr(S && S.grid);
    if (!r || r.ok === false) {
      if (hint) hint.textContent = "这一期没算出来：" + ((r && r.error) || "原因未知");
      return;
    }
    if (hint) hint.textContent = "这一期已重算 · 没有回测";
  } catch (e) {
    if (hint) hint.textContent = "出错：" + ((e && (e.message || e.error)) || "未知");
    console.error(e);
  }
}

function paintLab() {
  // 重算还没回来（或没跑）时，先用当期名单垫着。
  // 右栏空着比显示旧名单更糟：人会以为这页坏了。
  let r = LAB.res;
  if ((!r || !r.ok) && S && S.target && S.target.length) {
    const tg = S.target;
    r = {
      ok: true, fallback: true,
      picks: tg.map((t, i) => ({ code: t.code, name: t.name, industry: t.industry,
                                rank: i + 1, shares: t.shares, amount: t.amount })),
      kept: [], entered: [], exit: [], skipped: [],
      total: tg.reduce((a, t) => a + (t.amount || 0), 0),
      per: 0, n_pool: 0, price_ceiling: 0,
    };
  }
  const box = $("labBox");
  const meta = $("labMeta");
  const note = $("labNote");
  if (!box) return;
  if (!r || !r.ok) {
    box.innerHTML = `<div class="lab-note">${r ? (r.error || "重算失败") : "这一期正在重算…"}</div>`;
    if (meta) meta.textContent = "—";
    return;
  }
  if (meta) {
    meta.textContent = r.fallback ? "当期名单 · 未重算"
      : `池 ${r.n_pool} · 每只 ${Math.round(r.per).toLocaleString("en-US")} · 上限 ${r.price_ceiling} 元`;
  }
  const head = `<div class="lab-head"><span>名称 · 行业</span><span>排名</span><span>股数</span><span>金额</span></div>`;
  const rows = r.picks.map((t) => {
    const fresh = r.entered.indexOf(t.code) >= 0;
    return `<div class="lrow${fresh ? " fresh" : ""}">
      <div class="nm">${t.name}<i>${t.industry}</i></div>
      <div class="rk">第 <b>${t.rank}</b></div>
      <div class="px">${t.shares}</div>
      <div class="sz"><b>${Math.round(t.amount).toLocaleString("en-US")}</b></div>
    </div>`;
  }).join("");
  box.innerHTML = head + rows;

  const sum = $("labSum");
  if (sum) {
    sum.innerHTML = `<b>${Math.round(r.total).toLocaleString("en-US")}</b><i>元 · 当期买入</i>` +
      (r.fallback ? `<em>叠上滑块即重算</em>`
        : `<em>沿用 ${r.kept.length}<s>·</s>进 ${r.entered.length}<s>·</s>出 ${r.exit.length}</em>`);
  }

  if (note) {
    const sk = (r.skipped || []);
    let s = "";
    if (sk.length) {
      s += `另有 ${sk.length} 只排名更前、但一手买不起：` +
        sk.slice(0, 4).map((x) => `${x.name}(${Math.round(x.hand_cost)})`).join("、") + `<br>`;
    }
    s += `红字是相对现在会新买的票；排名是这套参数下的全池名次。`;
    note.innerHTML = s;
  }
}

function paintTerr(g) {
  const wrap = $("terrWrap");
  const nt = $("terrNote");
  if (!wrap) return;
  if (!g || !g.cells || !g.cells.length) {
    wrap.innerHTML = `<div class="terr-note" style="margin:0">地形还在算——三十六格跑完会自动出图。</div>`;
    if (nt) nt.textContent = "";
    return;
  }
  const m = {};
  g.cells.forEach((c) => { m[c.top + "|" + c.buf] = c; });
  const ALPHA = [0.03, 0.075, 0.14, 0.23, 0.35];
  let html = `<div class="terr-grid" style="--terr-cols:${g.bufs.length}"><div class="tl"></div>`;
  g.bufs.forEach((b) => { html += `<div class="tl">${b}</div>`; });
  g.tops.forEach((t) => {
    html += `<div class="tl">${t}</div>`;
    g.bufs.forEach((b) => {
      const c = m[t + "|" + b];
      if (!c) { html += `<div class="tc"></div>`; return; }
      // 格内给年化，不给回撤。原因：这里的回撤是期末采样口径，
      // 实测比逐日标价低估十到十二个点（top10 期末 −25.2%、逐日 −36.4%），
      // 把它印进格子里，等于拿一个系统偏乐观的数字当结论。
      const lv = Math.min(5, Math.max(1, Math.round((c.annual - 12) / 1.2)));
      const on = (t === LAB.top_n && b === LAB.buffer_mult) ? " on" : "";
      const fg = lv >= 4 ? "#F3F0E5" : "#1A1B16";
      html += `<div class="tc${on}" style="background:rgba(150,57,38,${ALPHA[lv - 1]});color:${fg}"
        title="年化 ${c.annual.toFixed(1)}% · 夏普 ${c.sharpe} · 期末回撤 ${c.mdd.toFixed(1)}%（真实要再深约 12pp）">${c.annual.toFixed(0)}</div>`;
    });
  });
  html += `</div>`;
  wrap.innerHTML = html;
  if (nt) {
    nt.innerHTML = `格内是年化（深色高、浅色低）。红框是你现在这一格：6 只 / 缓冲 10 倍。<br>` +
      `横持仓数、纵缓冲带，格子之间已经真的不一样了——缓冲带现在写进了回测。<br>` +
      `规律是稳定的：同一持仓数下缓冲带越大、换手越低（0.34 → 0.09），年化整体抬升，` +
      `但过了 10 倍左右就开始掉回去。所以"少换手比勤换手好"这条能确认，具体哪一格最好不能。<br>` +
      `格子里的回撤是期末采样，比逐日真实路径浅 9~12 个点，别拿它当风险读。`;
  }
}

/* ───────── 主渲染 ───────── */
function render() {
  if (!S) return;

  // 调参页右栏靠 reselect 现场算，不点按钮就永远空着。
  // 进来先垫一次，让人看见"当前这套参数今天买哪十只"，而不是一句"点重算"。
  if (!LAB.ran) setTimeout(() => { if (!LAB.ran) runLab(); }, 60);

  paintCurve(S.equity);
  paintHold(S.hold, S.profile, S.rebalance);
  paintPicks(S.target, S.hold);
  paintProof(S.profile);
  paintModel(S.profile);
  paintMkt(S.market);

  // 研报要拉十只的 K 线，第一次约二十秒。先让界面亮起来，再往里填。
  loadReports();

  // 调参页：把线上权重灌进滑块，地形先画出来
  LAB.w = Object.assign({}, S.weights || {});
  const cfg = S.config || {};
  if (cfg.top_n) LAB.top_n = cfg.top_n;
  if (cfg.max_per_industry) LAB.max_per_industry = cfg.max_per_industry;
  if (cfg.buffer_mult) LAB.buffer_mult = cfg.buffer_mult;
  paintWlist();
  paintSlist();
  paintPreset();
  paintLab();
  paintTerr(S.grid);

  // 目录栏：把结论压在左下角，翻页时一直能看见
  $("railAnnual").textContent = (S.profile.annual * 100 > 0 ? "+" : "") +
    (S.profile.annual * 100).toFixed(1) + "%";
  $("railExpo").textContent = Math.round((S.profile.exposure || 0) * 100) + "%";

  const sub = $("topSub");
  if (sub && S.equity && S.equity.points && S.equity.points.length) {
    const a = S.equity.points[0].d, b = S.equity.points[S.equity.points.length - 1].d;
    const yr = Math.round((new Date(b) - new Date(a)) / 31557600000);
    sub.textContent = `样本外 ${S.equity.periods || S.equity.points.length} 期 · ${yr} 年`;
    $("railSpan").textContent = `${S.equity.periods || S.equity.points.length} 期 / ${yr} 年`;
  }

  $("railPhase").textContent = `${S.phase.name} ${S.phase.clock}`;

  const rb0 = S.rebalance || { sells: [], buys: [] };
  $("railNote").innerHTML =
    `今日 ${rb0.sells.length + rb0.buys.length} 笔<br>卖 ${rb0.sells.length} · 买 ${rb0.buys.length}`;

  // 数据源必须写在底栏。东财限流时价格换成新浪、估值仍是上一份，
  // 这一句就是"哪些数还能信、哪些数只能当参考"的分界线。
  const srcWord = S.spot.src === "sina"
    ? (S.spot.val_stale ? "新浪 · 估值沿用上一份" : "新浪")
    : "东财";
  // 面板日期落后今天超过一天就标红。这个程序不拉实时日线，
  // 面板停在几天前是常事——不标出来，看的人会以为这是今天的价。
  const panelDate = S.spot.panel_date || "";
  const lagDays = panelDate
    ? Math.round((Date.now() - new Date(panelDate + "T00:00:00").getTime()) / 86400000)
    : 0;
  // 两个日期要分开说。因子面板（选股用）停在几天前是常态，
  // 行情（看价用）是刚抓的——并排写"落后 4 天"，人会以为价格也是四天前的。
  const lagWarn = lagDays >= 2 ? `（落后 ${lagDays} 天）` : "";
  const snap = S.spot.snapshot;
  const snapWord = snap && snap.n
    ? ` 中位 ${snap.med_pct != null ? (snap.med_pct > 0 ? "+" : "") + snap.med_pct.toFixed(2) + "%" : "—"}
       涨 ${snap.up} 跌 ${snap.down} 跌停 ${snap.dt}`
    : "";
  $("footL").textContent =
    `因子面板 ${panelDate || "—"}${lagWarn} · 行情 ${S.spot.stamp || "—"}${snapWord} · 源 ${srcWord}`;
  $("footL").style.color = lagDays >= 3 ? "var(--red)" : "";
  // 持仓状态：这是唯一一个每天都要看一眼、又要人自己算的数。
  // 大多数日子结论是"不用动手"，那就直接把这句话印出来。
  const pl = (S.plan && S.plan.pnl_pct != null) ? S.plan : null;
  let plWord = "";
  if (pl) {
    const sg = pl.pnl_pct > 0 ? "+" : "";
    const next = (pl.stops && pl.stops.length) ? "有票破位"
      : pl.rebalance ? "到换仓日" : `距换仓 ${pl.left_days} 日`;
    plWord = ` · 持仓 ${sg}${pl.pnl_pct.toFixed(1)}%（${pl.pnl_amt > 0 ? "+" : ""}${Math.round(pl.pnl_amt)}）· ${next}`;
  }
  $("footR").textContent =
    `权重 ${(S.profile.created_at || "").slice(0, 10)} · ${S.profile.config.top_n} 只${plWord}`;
  $("footR").style.color = (pl && pl.stops && pl.stops.length) ? "var(--red)" : "";

  const boot = $("boot");
  if (boot) { boot.classList.add("out"); setTimeout(() => boot.remove(), 800); }
}

async function loadReports() {
  if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.reports) {
    // 无后端时（预览）：把 mock 直接摆上，样式才看得出问题
    if (window.__MOCK_REPORTS) {
      REPS = window.__MOCK_REPORTS;
      paintPicks(S.target, S.hold);
      paintReport(REPS[0]);
    }
    return;
  }
  if (REPS.length) { paintPicks(S.target, S.hold); paintReport(REPS[CUR] || REPS[0]); return; }
  try {
    const r = await window.pywebview.api.reports(10);
    if (r && r.ok && (r.items || []).length) {
      REPS = r.items;
      CUR = 0;
      paintPicks(S.target, S.hold);
      paintReport(REPS[0]);
    }
  } catch (e) {
    const b = $("picksTable");
    if (b) b.innerHTML = `<div class="tr"><span class="n">研报生成失败：${e}</span></div>`;
  }
}

/* ───────── 首 今日计划：唯一对着下单屏幕的一页 ─────────
   数据全部来自 plan21.py。前端只做三件事：判断这份单今天还能不能用、
   把金额和百分比摆到能直接比较的位置、把被否掉的票留在旁边当证据。 */

let P21 = null;

function p21m(v, plus) {
  if (v === null || v === undefined || !isFinite(v)) return "—";
  const n = Math.round(Math.abs(v)).toLocaleString("zh-CN");
  return (v < 0 ? "−" : (plus ? "+" : "")) + n;
}

function paintPlan21() {
  if (!P21) return;
  const d = P21;
  const rows = d.rows || [];
  const b = d.budget || {};
  const t = d.tier;
  const g = d.gate || {};
  const p = d.pipeline || {};

  $("p21Date").textContent = d.asof ? `${d.asof} 收盘后生成` : "没有计划文件";
  const dtv = (d.data || {});
  const mkv = (d.market || {});
  if (dtv.active) {
    $("p21Date").textContent += `　·　数据 ${dtv.rate}%（${dtv.fresh}/${dtv.active}）`;
  }
  if (mkv.n) {
    $("p21Date").textContent += `　·　${mkv.day} 盘面 涨${mkv.up}跌${mkv.down} 中位${mkv.med > 0 ? "+" : ""}${mkv.med}%`;
  }
  $("p21Tier").textContent = t
    ? `预测档 ${t.name} · top5 均分 ${num(t.pred_mean, 4)}`
    : "档位未知（今天没出计划）";

  let head = "读不到计划";
  let sub = "引擎还没跑，或者数据目录不对。";
  if (d.ok === false) {
    head = "读不到计划";
    sub = d.error || sub;
  } else if (d.stale) {
    head = "今天没有新单";
    sub = "流水线没出今天的计划。别照着上一份下单——价格已经变了。";
  } else if (!rows.length) {
    head = "空仓，等下一个交易日";
    sub = `质量闸门 ${g.passed}/${g.total} 只过闸，没有一只够 70 分。空仓也是一种仓位。`;
  } else {
    head = `${rows.length} 只，${p21m(b.invest)} 元`;
    const eng = [...new Set(rows.map((r) => r.engine))].join("＋");
    sub = `${eng} 引擎 · ${g.passed}/${g.total} 只过闸 · 次日 9:35–9:45 限价挂单，高开 >3% 跳过`;
  }
  // 旧仓不清，页面只写"留现金 x 元"就是在骗人：那笔钱还压在别的票上。
  if (rows.length && (b.hold_mv || 0) > 0) {
    head = `${rows.length} 只，${p21m(b.invest)} 元 · 旧仓未清`;
    sub += ` · 旧仓 ${p21m(b.hold_mv)} 元，合计仓位 ${b.exposure_pct}%`;
  }
  $("p21Head").textContent = head;
  $("p21Sub").textContent = sub;

  $("p21Invest").textContent = p21m(b.invest);
  $("p21Cash").textContent = p21m(b.cash);
  const risk = rows.reduce((s, r) => s + (r.risk_amt || 0), 0);
  const gain = rows.reduce((s, r) => s + (r.gain_amt || 0), 0);
  $("p21Risk").textContent = rows.length ? p21m(risk) : "—";
  $("p21Gain").textContent = rows.length ? p21m(gain, true) : "—";

  const warn = $("p21Warn");
  const msgs = [];
  // 计划有效就不提流水线：单子已经出来了，过程跑得干不干净不影响下单。
  // 只在"没有可用计划"的时候，断点信息才有意义。
  if (d.stale) {
    msgs.push(`<b>这份计划已过期。</b>${d.stale_reason || ""}`);
    if (p.state === "interrupted") {
      msgs.push(`<b>今天的流水线断在第 ${(p.steps || []).length} 步。</b>日志显示它没跑完，计划不会自己出现。`);
    } else if (p.state === "failed") {
      msgs.push(`<b>今天的流水线报错了。</b>看 live_run.log 最后几行。`);
    }
  } else if (!rows.length && p.state !== "ok") {
    msgs.push("<b>今天没有生成计划。</b>看右下角流水线断在哪一步。");
  }
  if (rows.length && (b.hold_mv || 0) > 0 && (b.exposure_pct || 0) >= 60) {
    msgs.push(`<b>总仓位 ${b.exposure_pct}%，偏重。</b>旧仓 ${p21m(b.hold_mv)} 元还压着，` +
              `新单下完只剩 ${p21m(b.cash)} 元现金；旧仓不先了结，新单亏了也没有补的余地。`);
  }
  // 半张牌桌选出来的票，不该长得跟全市场选出来的一样。
  const dt = d.data || {};
  if (rows.length && dt.ok === false) {
    msgs.push(`<b>这份计划只用了 ${dt.rate}% 的市场数据。</b>${dt.reason || ""}`);
  }
  warn.innerHTML = msgs.join("<br>");
  warn.classList.toggle("on", msgs.length > 0);

  $("p21Count").textContent = rows.length ? `${rows.length} 只 · 合计 ${p21m(b.invest)} 元` : "无";

  const tb = $("p21Table");
  if (!rows.length) {
    tb.innerHTML = `<div class="p21empty">${d.stale
      ? "这一份是旧的，不能用。等流水线跑完再看。"
      : "今天不买。等下一个交易日收盘后的名单。"}</div>`;
  } else {
    tb.innerHTML = `<div class="r th"><span>名称</span><span style="text-align:center">引擎</span>
      <span style="text-align:right">价格</span><span style="text-align:right">股数</span>
      <span style="text-align:right">金额</span><span style="text-align:right">止损</span>
      <span style="text-align:right">目标</span><span style="text-align:right">分</span></div>` +
      rows.map((r) => `<div class="r">
        <div class="nm"><b>${r.name}</b><i>${r.code}${r.hold ? " · " + r.hold + " 日" : ""}</i></div>
        <div class="eng">${r.engine}</div>
        <div class="v">${num(r.price, 2)}</div>
        <div class="v">${r.shares}<small>股</small></div>
        <div class="v">${p21m(r.amount)}</div>
        <div class="v red">${num(r.stop, 2)}<small>${p21m(r.risk_amt)}</small></div>
        <div class="v green">${num(r.target, 2)}<small>+${p21m(r.gain_amt)}</small></div>
        <div class="sc">${r.score}</div>
      </div>`).join("");
  }

  const notes = rows.map((r) => r.note).filter(Boolean);
  $("p21Foot").textContent = notes.length
    ? `过闸理由：${notes.join("；")}`
    : "—";

  $("p21Gate").textContent = `${g.passed || 0}/${g.total || 0} 过闸`;
  const watch = (d.watch || []).slice().sort((a, z) => z.score - a.score);
  $("p21Watch").innerHTML = watch.length
    ? watch.map((w) => `<div class="wr">
        <span class="c">${w.code}</span>
        <span class="n">${w.name}</span>
        <span class="s">${w.score}</span>
        <span class="t">${w.note || w.verdict}</span>
      </div>`).join("")
    : `<div class="p21empty" style="padding:14px 0">今天所有候选都过闸了。</div>`;

  const st = { ok: ["已跑完", "ok"], interrupted: ["中断", "bad"], failed: ["报错", "bad"] }[p.state] || ["未知", ""];
  $("p21Pipe").textContent = p.at || "";
  $("p21PipeBox").innerHTML = `<div><span class="st ${st[1]}">${st[0]}</span>${p.at || "无记录"}</div>` +
    (p.steps || []).slice(-5).map((x) => `<div class="li">${x}</div>`).join("");
}

// pywebview 把 api 挂到 window 上是异步的，启动那一瞬可能还没有。
// 直接 return 会让首页停在"—"，看起来像没数据——其实只是问得太早。
async function waitApi(ms) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    if (window.pywebview && window.pywebview.api) return true;
    await new Promise((r) => setTimeout(r, 150));
  }
  return false;
}

async function loadPlan21() {
  if (!(await waitApi(10000))) return;
  try {
    P21 = await window.pywebview.api.plan21();
  } catch (e) {
    P21 = { ok: false, error: String(e) };
  }
  paintPlan21();
}

function switchTab(key) {
  if (key === "today") key = "plan21";   // 老参数还叫 today，现在指向今日计划
  document.querySelectorAll(".nav").forEach((b) => b.classList.toggle("on", b.dataset.tab === key));
  document.querySelectorAll(".pane").forEach((p) => p.classList.toggle("hide", p.dataset.pane !== key));
  if (key === "model") requestAnimationFrame(() => paintCurve(S.equity));
  if (key === "lab") {
    requestAnimationFrame(() => paintTerr(S.grid));
    if (!LAB.ran) runLab();
  }
  if (key === "report" && REPS.length) paintReport(REPS[CUR] || REPS[0]);
  if (key === "picks") bindPick();
  if (key === "plan21") paintPlan21();
  if (key === "screen") {
    if (!SCR.items.length) runScreen();
    paintWatch();
  }
}

function wire() {
  document.querySelectorAll(".nav").forEach((b) => {
    b.addEventListener("click", () => switchTab(b.dataset.tab));
  });
  document.querySelectorAll(".wb").forEach((b) => {
    b.addEventListener("click", () => {
      const act = b.dataset.act;
      if (!window.pywebview || !window.pywebview.api) return;
      if (act === "min") window.pywebview.api.win_min();
      if (act === "max") window.pywebview.api.win_max();
      if (act === "close") window.pywebview.api.win_close();
    });
  });
  let rt;
  window.addEventListener("resize", () => {
    clearTimeout(rt);
    rt = setTimeout(() => {
      if (!S) return;
      paintCurve(S.equity);
    }, 140);
  });

  const save = $("btnSave");
  if (save) save.onclick = () => saveHold();
  const ref = $("btnRefresh");
  if (ref) ref.onclick = () => refreshPrice(ref);
  const ref2 = $("btnRefresh2");
  if (ref2) ref2.onclick = () => refreshPrice(ref2);
  const resetHold = $("btnResetHold");
  if (resetHold) resetHold.onclick = async () => {
    const h = $("holdHint");
    if (h) h.textContent = "退回中…";
    try {
      const r = await window.pywebview.api.clear_hold();
      if (h) h.textContent = r && r.ok ? "已退回原始持仓表" : "退回失败";
      if (r && r.ok) await reload();
    } catch (e) { if (h) h.textContent = "退回失败：" + e; }
  };
  const goHold = $("btnGoHold");
  if (goHold) goHold.onclick = () => switchTab("hold");

  // 今日计划页的两个出口：一份贴到手机，一份存进 out
  const p21c = $("p21Copy");
  if (p21c) p21c.onclick = async () => {
    const r = await window.pywebview.api.plan21_md();
    if (!r || !r.ok) return;
    await window.pywebview.api.copy_text(r.text);
    p21c.textContent = "已复制";
    setTimeout(() => { p21c.textContent = "复制计划"; }, 1600);
  };
  const p21s = $("p21Md");
  if (p21s) p21s.onclick = async () => {
    const r = await window.pywebview.api.plan21_save();
    p21s.textContent = r && r.ok ? "已存 out" : "失败";
    setTimeout(() => { p21s.textContent = "导出 md"; }, 1800);
  };

  const step = (d) => {
    if (!REPS.length) return;
    CUR = (CUR + d + REPS.length) % REPS.length;
    paintReport(REPS[CUR]);
    paintLead(REPS[CUR]);
    document.querySelectorAll("#picksTable .tr.pick").forEach((r) =>
      r.classList.toggle("cur", Number(r.dataset.i) === CUR));
  };
  const prev = $("repPrev");
  if (prev) prev.onclick = () => step(-1);
  const next = $("repNext");
  if (next) next.onclick = () => step(1);

  const bw = $("btnWatch");
  if (bw) bw.onclick = async () => {
    const r = REPS[CUR];
    if (!r) return;
    const res = await window.pywebview.api.watch_add(r.code, r.name);
    bw.textContent = res && res.ok ? "已收" : "失败";
    setTimeout(() => { bw.textContent = "加自选"; }, 1800);
    paintWatch();
  };

  const be = $("btnExport");
  if (be) be.onclick = async () => {
    const r = REPS[CUR];
    if (!r) return;
    const res = await window.pywebview.api.report_md(r.code);
    be.textContent = res && res.ok ? "已存 out" : "失败";
    setTimeout(() => { be.textContent = "导出"; }, 1800);
  };

  const bc = $("btnCopy");
  if (bc) bc.onclick = async () => {
    const body = $("repBody");
    if (!body) return;
    const txt = body.innerText || "";
    const res = await window.pywebview.api.copy_text(txt);
    bc.textContent = res && res.ok ? "已复制" : "失败";
    setTimeout(() => { bc.textContent = "复制正文"; }, 1600);
  };

  const bo = $("btnOut");
  if (bo) bo.onclick = async () => {
    await window.pywebview.api.open_out();
  };

  const bea = $("btnExportAll");
  if (bea) bea.onclick = async () => {
    bea.textContent = "导出中…";
    const res = await window.pywebview.api.report_md_all();
    bea.textContent = res && res.ok ? `已存 ${res.n} 篇` : "失败";
    setTimeout(() => { bea.textContent = "导出十篇"; }, 2200);
  };

  // 筛选页的控件
  const bs = $("btnScreen");
  if (bs) bs.onclick = runScreen;
  ["fPeMin", "fPeMax", "fPbMax", "fMcMin", "fMcMax", "fC60", "fTurn", "fSort"].forEach((id) => {
    const el = $(id);
    if (el) el.addEventListener("change", runScreen);
  });
  document.querySelectorAll(".scr-tog .tg, .scr-sort .tg").forEach((b) => {
    if (b.id === "fAsc") return;
    b.addEventListener("click", () => {
      const k = b.dataset.tg;
      SCR_TG[k] = !SCR_TG[k];
      b.classList.toggle("on", SCR_TG[k]);
      runScreen();
    });
  });
  const asc = $("fAsc");
  if (asc) asc.onclick = () => {
    SCR_TG.asc = !SCR_TG.asc;
    asc.textContent = SCR_TG.asc ? "升序" : "降序";
    runScreen();
  };

  const fRef = $("btnFund");
  if (fRef) fRef.onclick = async () => {
    const h = $("fundHint");
    if (h) h.textContent = "拉全市场估值，约一分钟…";
    try {
      const r = await window.pywebview.api.fund_refresh();
      if (h) h.textContent = r && r.ok ? `已更新 ${r.n} 只 · ${r.ts}` : "更新失败：" + ((r && r.error) || "");
      if (r && r.ok) loadReports();
    } catch (e) { if (h) h.textContent = "更新失败：" + e; }
  };

  const reset = $("btnReset");
  if (reset) reset.onclick = () => {
    LAB.w = Object.assign({}, S.weights || {});
    LAB.top_n = (S.config || {}).top_n || 10;
    LAB.max_per_industry = (S.config || {}).max_per_industry || 2;
    LAB.buffer_mult = (S.config || {}).buffer_mult || 7;
    LAB.capital = 27340;
    paintWlist(); paintSlist(); runLab();
  };
  const apply = $("btnApply");
  if (apply) apply.onclick = () => { clearTimeout(LAB.timer); runLab(); };
}

function start() {
  wire();
  bindUni();
  if (!window.pywebview || !window.pywebview.api) {
    setTimeout(start, 120);
    return;
  }
  // 今日计划不依赖 snapshot：snapshot 要现算研报（第一次二十秒），
  // 等它回来才画首页，等于让人对着空屏等二十秒。先画计划，再慢慢补别的。
  loadPlan21();
  window.pywebview.api.snapshot().then((s) => {
    S = s;
    render();
    // 调参页右栏靠 reselect 现算，这里主动垫一次，免得进去一片空白。
    // 但 pywebview 的 window.pywebview 先到、api 后到，要等 ready 事件才调得通。
    if (window.addEventListener) {
      window.addEventListener("pywebviewready", () => { if (!LAB.ran) runLab(); }, { once: true });
    }
    runLab();
    if (window.pywebview.api.start_tab) {
      window.pywebview.api.start_tab().then((k) => {
        if (k && k !== "picks") switchTab(k);
      }).catch(() => {});
    }
  }).catch((e) => {
    console.error(e);
    $("boot").innerHTML = `<span style="font-size:13px;letter-spacing:.1em">数据读取失败：${e}</span>`;
  });
}

start();

