/* Gráficos em SVG/HTML puro — sem dependências externas. */
const fmt = {
  brl: (c) => (c / 100).toLocaleString("pt-BR", { style: "currency", currency: "BRL" }),
  brl0: (c) => "R$ " + Math.round(c / 100).toLocaleString("pt-BR"),
  pct: (p) => p.toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + "%",
  dm: (iso) => iso.slice(8, 10) + "/" + iso.slice(5, 7),
  dmy: (iso) => iso.slice(8, 10) + "/" + iso.slice(5, 7) + "/" + iso.slice(2, 4),
};
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const monthLabel = (ym) => `${MESES[+ym.slice(5, 7) - 1]}/${ym.slice(2, 4)}`;

const Charts = {
  donut(cats, total) {
    const R = 78, C = 2 * Math.PI * R, gap = 3;
    let off = 0;
    const segs = cats.map((c, i) => {
      const part = (c.total / total) * C;
      const len = Math.max(part - gap, 0.5);
      const s = `<circle class="seg" data-i="${i}" cx="100" cy="100" r="${R}" fill="none" stroke="${c.color}"
        stroke-width="22" stroke-linecap="butt" stroke-dasharray="${len} ${C - len}" stroke-dashoffset="${-off}"
        transform="rotate(-90 100 100)"/>`;
      off += part;
      return s;
    }).join("");
    return `<div class="donut" id="donut">
      <svg viewBox="0 0 200 200"><circle cx="100" cy="100" r="${R}" fill="none" stroke="rgba(255,255,255,.05)" stroke-width="22"/>${segs}</svg>
      <div class="center"><small id="donut-l">Total</small><b class="num" id="donut-v">${fmt.brl(total)}</b></div>
    </div>`;
  },

  bindDonut(root, cats, total) {
    const donut = root.querySelector("#donut");
    if (!donut) return;
    const label = root.querySelector("#donut-l"), val = root.querySelector("#donut-v");
    const rows = [...root.querySelectorAll(".cat-row")];
    const segs = [...donut.querySelectorAll(".seg")];
    const on = (i) => {
      donut.classList.add("dim");
      segs.forEach((s, k) => s.classList.toggle("on", k === i));
      rows.forEach((r, k) => r.classList.toggle("on", k === i));
      label.textContent = cats[i].name;
      val.textContent = fmt.brl(cats[i].total);
    };
    const off = () => {
      donut.classList.remove("dim");
      segs.forEach((s) => s.classList.remove("on"));
      rows.forEach((r) => r.classList.remove("on"));
      label.textContent = "Total";
      val.textContent = fmt.brl(total);
    };
    segs.forEach((s, i) => { s.addEventListener("mouseenter", () => on(i)); s.addEventListener("mouseleave", off); });
    rows.forEach((r, i) => { r.addEventListener("mouseenter", () => on(i)); r.addEventListener("mouseleave", off); });
  },

  niceScale(max) {
    const steps = [2500, 5000, 10000, 20000, 25000, 50000, 100000, 200000, 250000, 500000];
    const step = steps.find((s) => max / s <= 4) || 500000;
    const top = Math.max(step, Math.ceil(max / step) * step);
    return { step, top, lines: top / step };
  },

  daily(days) {
    const W = 760, H = 240, pl = 46, pr = 6, pt = 10, pb = 26;
    const iw = W - pl - pr, ih = H - pt - pb;
    const { step, top, lines } = Charts.niceScale(Math.max(...days.map((d) => d.total), 1));
    const bw = iw / days.length, barW = Math.max(bw * 0.62, 3);
    let g = "";
    for (let i = 0; i <= lines; i++) {
      const y = pt + ih - (i * step / top) * ih;
      g += `<line class="grid-l" x1="${pl}" x2="${W - pr}" y1="${y}" y2="${y}"/><text x="${pl - 8}" y="${y + 4}" text-anchor="end">${(i * step) / 100}</text>`;
    }
    const cols = days.map((d, i) => {
      const h = Math.max((d.total / top) * ih, d.total ? 3 : 2);
      const x = pl + i * bw + (bw - barW) / 2, y = pt + ih - h;
      const lbl = i % 4 === 0 ? `<text x="${x + barW / 2}" y="${H - 6}" text-anchor="middle">${fmt.dm(d.date)}</text>` : "";
      const fill = d.total ? "url(#gb)" : "rgba(255,255,255,.08)";
      return `<g class="col" data-i="${i}">
        <rect x="${pl + i * bw}" y="${pt}" width="${bw}" height="${ih}" fill="transparent"/>
        <rect class="bar" x="${x}" y="${y}" width="${barW}" height="${h}" rx="${Math.min(5, barW / 2)}" fill="${fill}"/>${lbl}</g>`;
    }).join("");
    return `<div class="chart" id="daily"><svg viewBox="0 0 ${W} ${H}">
      <defs><linearGradient id="gb" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#7cf0c9"/><stop offset="1" stop-color="#5fb4ff" stop-opacity=".55"/></linearGradient></defs>
      ${g}${cols}</svg></div>`;
  },

  bindDaily(root, days, tip) {
    root.querySelectorAll("#daily .col").forEach((c) => {
      const d = days[+c.dataset.i];
      const wd = new Date(d.date + "T12:00:00").toLocaleDateString("pt-BR", { weekday: "short" });
      c.addEventListener("mousemove", (e) => tip.show(e, `${wd}, ${fmt.dm(d.date)}<b>${d.total ? fmt.brl(d.total) : "sem gastos"}</b>`));
      c.addEventListener("mouseleave", () => tip.hide());
    });
  },

  projection(refLabel, current, projection) {
    const uid = Math.random().toString(36).slice(2, 7);
    const items = [{ label: refLabel, total: current, now: true }, ...projection];
    const W = 560, H = 230, pt = 28, pb = 28, pad = 14;
    const ih = H - pt - pb, max = Math.max(...items.map((i) => i.total), 1);
    const bw = (W - pad * 2) / items.length, barW = Math.min(bw * 0.58, 64);
    const cols = items.map((it, i) => {
      const h = (it.total / max) * ih, x = pad + i * bw + (bw - barW) / 2, y = pt + ih - h;
      const fill = it.now ? `url(#gnow${uid})` : `url(#gfut${uid})`;
      return `<g class="col" data-i="${i}">
        <rect class="bar" x="${x}" y="${y}" width="${barW}" height="${h}" rx="9" fill="${fill}"/>
        <text x="${x + barW / 2}" y="${y - 8}" text-anchor="middle" style="fill:#eceef6;font-weight:600">${fmt.brl0(it.total)}</text>
        <text x="${x + barW / 2}" y="${H - 8}" text-anchor="middle">${esc(it.label)}${it.now ? " · atual" : ""}</text></g>`;
    }).join("");
    return `<div class="chart" id="proj" style="max-width:720px;margin:0 auto"><svg viewBox="0 0 ${W} ${H}">
      <defs>
        <linearGradient id="gnow${uid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#6b7194"/><stop offset="1" stop-color="#6b7194" stop-opacity=".25"/></linearGradient>
        <linearGradient id="gfut${uid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#a99bff"/><stop offset="1" stop-color="#8b7bff" stop-opacity=".25"/></linearGradient>
      </defs>${cols}</svg></div>`;
  },

  bindProjection(root, projection, tip) {
    root.querySelectorAll("#proj .col").forEach((c) => {
      const i = +c.dataset.i;
      if (i === 0) return;
      const p = projection[i - 1];
      c.addEventListener("mousemove", (e) => tip.show(e, `${p.label} · ${p.count} parcelas<b>${fmt.brl(p.total)}</b>`));
      c.addEventListener("mouseleave", () => tip.hide());
    });
  },

  hbars(items, { color = "#8b7bff", sub } = {}) {
    const max = Math.max(...items.map((i) => i.total), 1);
    return `<div class="hbar">${items.map((it) => `
      <div class="hrow">
        <span class="nm">${it.color ? `<i class="dot" style="background:${it.color}"></i>` : ""}${esc(it.name)}</span>
        <span class="vl">${fmt.brl(it.total)}</span>
        <div class="track"><i style="width:${(it.total / max) * 100}%;background:${it.color || color}"></i></div>
        ${sub ? `<span class="sub">${sub(it)}</span>` : ""}
      </div>`).join("")}</div>`;
  },

  weekday(wd) {
    const max = Math.max(...wd.map((d) => d.total), 1);
    return `<div class="wd">${wd.map((d) => `<div data-tip="${d.label}: ${fmt.brl(d.total)} · ${d.count} compras">
      <i style="height:${(d.total / max) * 100}%"></i><span>${d.label}</span></div>`).join("")}</div>`;
  },
};
