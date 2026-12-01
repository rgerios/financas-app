/* App — roteamento por hash, estado simples e renderização por templates. */
const $ = (s, r = document) => r.querySelector(s);
const state = { statementId: null, statements: [], xray: null, cats: [], tx: [], filters: { q: "", kind: "", category_id: "", review: false }, propagate: true };

const api = async (path, opts = {}) => {
  const res = await fetch("/api" + path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  if (res.status === 401 && !path.startsWith("/auth/")) {
    location.reload(); // sessão expirou: recarrega, limpando os dados da tela, e pede login
    return new Promise(() => {});
  }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = data.detail;
    throw new Error(Array.isArray(d) ? d.map((x) => x.msg).join("; ") : d || `Erro ${res.status}`);
  }
  return data;
};

/* ---------- utilitários de UI ---------- */
const tip = {
  el: $("#tip"),
  show(e, html) {
    this.el.innerHTML = html;
    this.el.classList.add("show");
    const w = this.el.offsetWidth;
    this.el.style.left = Math.min(e.clientX + 14, innerWidth - w - 10) + "px";
    this.el.style.top = e.clientY + 16 + "px";
  },
  hide() { this.el.classList.remove("show"); },
};
let toastT;
function toast(msg, err = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.toggle("err", err);
  t.classList.add("show");
  clearTimeout(toastT);
  toastT = setTimeout(() => t.classList.remove("show"), 2600);
}
function countUp(el, to, ms = 900) {
  if (Motion.reduced()) ms = 1;
  const t0 = performance.now();
  const step = (t) => {
    const p = Math.min((t - t0) / ms, 1), e = 1 - Math.pow(1 - p, 4);
    el.textContent = (to * e / 100).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    if (p < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

/* ---------- carga ---------- */
const stQuery = () => (state.statementId ? `?statement_id=${state.statementId}` : "");
async function load() {
  const [xray, cats, statements] = await Promise.all([
    api("/xray" + stQuery()), api("/categories"), api("/statements"),
  ]);
  state.statementId = xray.statement.id;
  state.statements = statements;
  $("#st-select").innerHTML = statements.map((s) =>
    `<option value="${s.id}" ${s.id === state.statementId ? "selected" : ""}>${esc(monthLabel(s.ref_month))} · •••• ${esc(s.last4)}</option>`).join("");
  $("#btn-del-st").hidden = statements.length < 2;
  state.xray = xray;
  state.cats = cats;
  const s = xray.statement;
  $("#cardchip").innerHTML = `<small>Cartão</small><b>•••• ${s.last4}</b>`;
  $("#subtitle").textContent = `${s.label} · lançamentos de ${fmt.dm(s.period_start)} a ${fmt.dm(s.period_end)} · ref. ${s.ref_label}`;
  const sel = $("#tx-form [name=category_id]");
  sel.innerHTML = `<option value="">Automática (pelas regras)</option>` + cats.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("");
}

/* ---------- views ---------- */
function viewXray() {
  const x = state.xray, k = x.kpis, inst = x.installments, root = $("#view-raio-x");
  const nxt = inst.projection[0];
  const cats = x.by_category;
  root.innerHTML = `
    <div class="grid">
      <div class="card hero span2">
        <div class="label">Total da fatura · cartão final ${x.statement.last4}</div>
        <div class="big num"><small>R$</small><span id="hero-n">0,00</span></div>
        <div class="splitbar"><span class="a" style="width:0" data-w="${100 - k.parcelado_share}"></span><span class="p" style="width:0" data-w="${k.parcelado_share}"></span></div>
        <div class="legend2">
          <div><span><i class="dot" style="background:var(--mint)"></i>Compras à vista · ${k.avista_count} lançamentos</span><b class="num">${fmt.brl(k.avista)}</b></div>
          <div><span><i class="dot" style="background:var(--violet)"></i>Parcelas · ${k.parcela_count} parcelamentos</span><b class="num">${fmt.brl(k.parcelado)}</b></div>
          <div><span>Peso do parcelado</span><b class="num">${fmt.pct(k.parcelado_share)}</b></div>
        </div>
      </div>
      <div class="card alert">
        <div>
          <span class="tag">⚠ Já contratado</span>
          <div class="v num">${nxt ? fmt.brl(nxt.total) : "—"}</div>
        </div>
        <p>${nxt ? `${nxt.label} já tem ${nxt.count} parcelas na fila antes de qualquer compra nova. Ainda restam ${fmt.brl(inst.remaining_total)} em parcelas futuras.` : "Sem parcelas futuras."}</p>
      </div>
    </div>

    <div class="grid k4">
      <div class="card kpi"><div class="l">Compras à vista</div><div class="v num">${k.avista_count}</div><div class="s">em ${x.statement.period_days} dias</div></div>
      <div class="card kpi"><div class="l">Ticket médio</div><div class="v num">${fmt.brl(k.avg_ticket)}</div><div class="s">por compra à vista</div></div>
      <div class="card kpi"><div class="l">Média diária</div><div class="v num">${fmt.brl(k.daily_avg)}</div><div class="s">gasto à vista / dia</div></div>
      <div class="card kpi"><div class="l">Maior compra</div><div class="v num">${k.biggest ? fmt.brl(k.biggest.amount) : "—"}</div><div class="s">${k.biggest ? `${esc(k.biggest.merchant)} · ${fmt.dm(k.biggest.date)}` : "sem compras à vista"}</div></div>
    </div>

    <div class="grid">
      <div class="card" id="c-cats">
        <h2>Por categoria <em>${cats.length} categorias</em></h2>
        <div class="donut-wrap">
          ${Charts.donut(cats, k.total)}
          <div class="cat-list">${cats.map((c) => `
            <div class="cat-row"><i class="dot" style="background:${c.color}"></i><span class="n">${esc(c.name)}</span>
            <span class="v">${fmt.brl(c.total)}</span><span class="p">${fmt.pct(c.share)}</span></div>`).join("")}
          </div>
        </div>
      </div>
      <div class="card span2">
        <h2>Gasto à vista por dia <em>cada barra = um dia do ciclo</em></h2>
        ${Charts.daily(x.by_day)}
        <div class="stack" style="margin-top:22px">
          <div>
            <h2 style="margin-bottom:10px">Dia da semana <em>onde o gasto à vista se concentra</em></h2>
            ${Charts.weekday(x.by_weekday)}
          </div>
        </div>
      </div>
    </div>

    <div class="grid">
      <div class="card">
        <h2>Top estabelecimentos <em>à vista + parcelas</em></h2>
        ${Charts.hbars(x.top_merchants.map((m) => ({ ...m, name: m.merchant })), { sub: (m) => `${m.count} lançamento${m.count > 1 ? "s" : ""} · ${fmt.pct(m.share)} da fatura` })}
      </div>
      <div class="card span2">
        <h2>Fatura atual vs. parcelas já contratadas <em>sem nenhuma compra nova</em></h2>
        ${Charts.projection(x.statement.ref_label, k.total, inst.projection)}
        <p class="muted" style="margin-top:10px;font-size:12.5px">Cada barra futura é só o que já está parcelado e vai cair na fatura. Quanto mais baixa a barra, mais folga você tem para decidir novos gastos.</p>
      </div>
    </div>

    <div class="grid">
      <div class="card span2">
        <h2>Diagnóstico automático <em>${x.insights.length} observações · regras determinísticas</em></h2>
        <div class="insights">${x.insights.map(insightHtml).join("")}</div>
      </div>
      <div class="card">
        <h2>Por cidade</h2>
        ${Charts.hbars(x.by_city.map((c) => ({ ...c, name: c.city })), { color: "#5fb4ff", sub: (c) => `${c.count} lançamentos` })}
      </div>
    </div>`;

  countUp($("#hero-n"), k.total);
  requestAnimationFrame(() => root.querySelectorAll(".splitbar span").forEach((s) => (s.style.width = s.dataset.w + "%")));
  Charts.bindDonut($("#c-cats"), cats, k.total);
  Charts.bindDaily(root, x.by_day, tip);
  Charts.bindProjection(root, inst.projection, tip);
  root.querySelectorAll(".wd div").forEach((d) => {
    d.addEventListener("mousemove", (e) => tip.show(e, d.dataset.tip));
    d.addEventListener("mouseleave", () => tip.hide());
  });
}
const insightHtml = (i) => `<div class="insight ${i.tone}"><span class="bar"></span><div><b>${esc(i.title)}</b><p>${esc(i.text)}</p></div></div>`;

/* ---- transações ---- */
async function fetchTx() {
  const f = state.filters, p = new URLSearchParams();
  if (f.q) p.set("q", f.q);
  if (f.kind) p.set("kind", f.kind);
  if (f.category_id) p.set("category_id", f.category_id);
  if (f.review) p.set("needs_review", "true");
  if (state.statementId) p.set("statement_id", state.statementId);
  state.tx = await api("/transactions?" + p);
}

function txRows() {
  if (!state.tx.length) return `<tr><td colspan="6" class="empty">Nenhum lançamento com esses filtros.</td></tr>`;
  return state.tx.map((t) => `
    <tr data-id="${t.id}">
      <td class="muted">${fmt.dmy(t.posted_on)}</td>
      <td><div class="m">${esc(t.merchant)} ${t.kind === "parcela" ? `<span class="chip">${t.inst_number}/${t.inst_total}</span>` : ""}</div><div class="raw">${esc(t.raw_description)}</div></td>
      <td class="muted">${esc(t.city || "—")}</td>
      <td>
        <select class="catsel" data-id="${t.id}" style="color:${t.color};background:${t.color}22">
          ${state.cats.map((c) => `<option value="${c.id}" ${c.id === t.category_id ? "selected" : ""}>${esc(c.name)}</option>`).join("")}
        </select>
        ${t.needs_review ? `<span class="chip warn" title="Categoria sugerida automaticamente — confirme ou altere">revisar</span>` : ""}
      </td>
      <td class="amt">${fmt.brl(t.amount_cents)}</td>
      <td class="r"><button class="del" data-del="${t.id}" title="Excluir">✕</button></td>
    </tr>`).join("");
}

function txSummary() {
  const total = state.tx.reduce((s, t) => s + t.amount_cents, 0);
  return `<span><b>${state.tx.length}</b> lançamentos</span><span>Soma: <b>${fmt.brl(total)}</b></span>`;
}

async function viewTx(refetch = true) {
  const root = $("#view-transacoes");
  if (!root.dataset.ready) {
    const f = state.filters;
    root.innerHTML = `
      <div class="toolbar">
        <input type="search" id="f-q" placeholder="Buscar estabelecimento…" value="${esc(f.q)}">
        <div class="seg-ctl" id="f-kind">
          <button data-k="" class="on">Todos</button><button data-k="avista">À vista</button><button data-k="parcela">Parcelado</button>
        </div>
        <select id="f-cat"><option value="">Todas as categorias</option>${state.cats.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("")}</select>
        <label class="check"><input type="checkbox" id="f-rev"> Só a revisar</label>
        <label class="check" title="Ao trocar a categoria, aplica a todos do mesmo estabelecimento e aprende para as próximas faturas"><input type="checkbox" id="f-prop" checked> Aplicar ao estabelecimento</label>
      </div>
      <div class="summary-line" id="tx-sum"></div>
      <div class="card table-card"><table>
        <thead><tr><th>Data</th><th>Estabelecimento</th><th>Cidade</th><th>Categoria</th><th class="r">Valor</th><th></th></tr></thead>
        <tbody id="tx-body"></tbody></table></div>`;
    root.dataset.ready = "1";
    let t;
    $("#f-q").addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => { state.filters.q = e.target.value; viewTx(); }, 220); });
    $("#f-kind").addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b) return;
      state.filters.kind = b.dataset.k;
      $("#f-kind").querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
      viewTx();
    });
    $("#f-cat").addEventListener("change", (e) => { state.filters.category_id = e.target.value; viewTx(); });
    $("#f-rev").addEventListener("change", (e) => { state.filters.review = e.target.checked; viewTx(); });
    $("#f-prop").addEventListener("change", (e) => (state.propagate = e.target.checked));
    $("#tx-body").addEventListener("change", async (e) => {
      const sel = e.target.closest(".catsel"); if (!sel) return;
      try {
        await api(`/transactions/${sel.dataset.id}`, { method: "PATCH", body: { category_id: +sel.value, apply_to_merchant: state.propagate } });
        toast(state.propagate ? "Categoria aplicada ao estabelecimento" : "Categoria atualizada");
        await Promise.all([viewTx(), load()]);
      } catch (err) { toast(err.message, true); }
    });
    $("#tx-body").addEventListener("click", async (e) => {
      const b = e.target.closest("[data-del]"); if (!b) return;
      if (!confirm("Excluir este lançamento?")) return;
      try { await api(`/transactions/${b.dataset.del}`, { method: "DELETE" }); toast("Lançamento excluído"); await Promise.all([viewTx(), load()]); }
      catch (err) { toast(err.message, true); }
    });
  }
  if (refetch) await fetchTx();
  $("#tx-body").innerHTML = txRows();
  $("#tx-sum").innerHTML = txSummary();
}

/* ---- parcelas ---- */
function viewParcelas() {
  const x = state.xray, inst = x.installments, root = $("#view-parcelas");
  const active = inst.items.filter((i) => i.remaining > 0), ending = inst.items.filter((i) => i.remaining === 0);
  const card = (i) => `
    <div class="card inst">
      <div class="hd"><div><b>${esc(i.merchant)}</b><small><i class="dot" style="background:${i.color}"></i>${esc(i.category)} · compra em ${fmt.dm(i.posted_on)}</small></div>
        ${i.remaining === 0 ? `<span class="chip good">última parcela</span>` : `<span class="chip">${i.inst_number}/${i.inst_total}</span>`}</div>
      <div class="amt num">${fmt.brl(i.amount_cents)} <small>/ mês</small></div>
      <div class="prog"><i style="width:${(i.inst_number / i.inst_total) * 100}%"></i></div>
      <div class="ft"><span>${i.remaining === 0 ? "Quitado nesta fatura" : `Faltam <b>${i.remaining}</b> · termina em <b>${monthLabel(i.ends_on)}</b>`}</span><span>${i.remaining ? fmt.brl(i.remaining_cents) : ""}</span></div>
    </div>`;
  root.innerHTML = `
    <div class="grid">
      <div class="card kpi"><div class="l">Parcelamentos ativos</div><div class="v num">${inst.items.length}</div><div class="s">${active.length} continuam · ${ending.length} terminam agora</div></div>
      <div class="card kpi"><div class="l">Ainda a pagar (parcelas futuras)</div><div class="v num">${fmt.brl(inst.remaining_total)}</div><div class="s">já contratado, fora a fatura atual</div></div>
      <div class="card kpi"><div class="l">Libera no próximo ciclo</div><div class="v num" style="color:var(--mint)">${fmt.brl(inst.ending_now.total)}</div><div class="s">${inst.ending_now.count} parcelamentos quitados</div></div>
    </div>
    <div class="card"><h2>Calendário de parcelas <em>passe o mouse nas barras</em></h2>${Charts.projection(x.statement.ref_label, x.kpis.parcelado, inst.projection)}
      <p class="muted" style="margin-top:10px;font-size:12.5px">A barra "atual" mostra só a parte parcelada da fatura (${fmt.brl(x.kpis.parcelado)}).</p></div>
    <div class="section-title">Continuam nas próximas faturas</div>
    <div class="inst-grid">${active.map(card).join("")}</div>
    <div class="section-title">Terminam nesta fatura</div>
    <div class="inst-grid">${ending.map(card).join("")}</div>`;
  Charts.bindProjection(root, inst.projection, tip);
}

/* ---- IA ---- */
async function viewIA() {
  const root = $("#view-ia");
  const provs = await api("/analysis/providers");
  root.innerHTML = `
    <div class="card" style="margin-bottom:16px">
      <h2>Arquitetura da camada de análise</h2>
      <div class="pipeline">
        <div><b>1 · Dados</b><small>SQLite: transações, categorias, regras</small></div>
        <div><b>2 · Raio-X</b><small>Agregações determinísticas (analytics.py)</small></div>
        <div><b>3 · Analisadores</b><small>Plugáveis: regras, LLM, APIs externas</small></div>
        <div><b>4 · Insights</b><small>Mesmo formato → a UI exibe qualquer um</small></div>
      </div>
    </div>
    <div class="card">
      <h2>Analisadores disponíveis</h2>
      ${provs.map((p) => `
        <div class="provider"><div><b>${esc(p.label)} <span class="chip ${p.ready ? "good" : "warn"}">${p.ready ? "ativo" : "não configurado"}</span></b><small>${esc(p.message)}</small></div>
        <button class="btn" data-run="${p.name}">Rodar análise</button></div>
        <div class="out" id="out-${p.name}"></div>`).join("")}
    </div>
    <div class="card" style="margin-top:16px">
      <h2>Como plugar uma IA</h2>
      <div class="code">backend/app/analyzers.py

class MeuAnalisador:
    name  = "minha-ia"
    label = "Análise com …"
    def available(self): return True, "pronto"
    def analyze(self, xray, rows):
        # envie só o Raio-X agregado, devolva:
        return [{"key": "x", "tone": "info|good|warn", "title": "…", "text": "…"}]

REGISTRY["minha-ia"] = MeuAnalisador()   # → aparece aqui automaticamente</div>
    </div>`;
  root.querySelectorAll("[data-run]").forEach((b) => b.addEventListener("click", async () => {
    const out = $("#out-" + b.dataset.run);
    out.innerHTML = `<p class="muted">Analisando…</p>`;
    try {
      const r = await api("/analysis/" + b.dataset.run + stQuery(), { method: "POST" });
      out.innerHTML = `<div class="insights">${r.insights.map(insightHtml).join("")}</div>`;
    } catch (e) { out.innerHTML = `<div class="insight warn"><span class="bar"></span><div><b>Indisponível</b><p>${esc(e.message)}</p></div></div>`; }
  }));
}

/* ---------- roteador ---------- */
const ROUTES = {
  "raio-x": ["Raio-X", viewXray],
  transacoes: ["Transações", viewTx],
  parcelas: ["Parcelas", viewParcelas],
  extratos: ["Extratos", () => viewBank()],
  ia: ["Análise IA", viewIA],
};
async function route() {
  if ($(".shell").hidden) return;
  const name = (location.hash.replace("#/", "") || "raio-x");
  const [title, fn] = ROUTES[name] || ROUTES["raio-x"];
  const key = ROUTES[name] ? name : "raio-x";
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === "view-" + key));
  document.querySelectorAll("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.view === key));
  $("#title").textContent = title;
  if (!Motion.reduced()) Motion.play($("#title"), [{ opacity: 0, transform: "translateX(-8px)" }, { opacity: 1, transform: "none" }], 350);
  // controles de fatura de cartão não se aplicam aos extratos
  const bankView = key === "extratos";
  ["#st-select", "#btn-new-st", "#btn-add", "#subtitle", "#cardchip"].forEach((s) => ($(s).style.display = bankView ? "none" : ""));
  $("#btn-del-st").style.display = bankView ? "none" : "";
  tip.hide();
  const view = $("#view-" + key), mine = ++navigation;
  view.classList.add("loading"); // evita piscar o conteúdo antigo antes da entrada
  try {
    await fn();
    if (mine === navigation) Motion.enter(view);
  } catch (e) { toast(e.message, true); }
  finally { view.classList.remove("loading"); }
}
let navigation = 0;

/* ---------- novo lançamento ---------- */
const dlg = $("#dlg"), form = $("#tx-form");
/* data de hoje no fuso do navegador (toISOString usaria UTC) */
function todayLocal() {
  const d = new Date(), p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}
function syncKind() { form.classList.toggle("inst-off", form.kind.value !== "parcela"); }
form.kind.addEventListener("change", syncKind);
$("#btn-add").addEventListener("click", () => { form.reset(); form.posted_on.value = todayLocal(); $("#form-error").textContent = ""; syncKind(); dlg.showModal(); });
$("#dlg-cancel").addEventListener("click", () => dlg.close());
form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = new FormData(form), body = {
    posted_on: f.get("posted_on"), description: f.get("description").trim(), amount: String(f.get("amount")),
    city: f.get("city") || null, kind: f.get("kind"),
    category_id: f.get("category_id") ? +f.get("category_id") : null,
    inst_number: f.get("inst_number") ? +f.get("inst_number") : null,
    inst_total: f.get("inst_total") ? +f.get("inst_total") : null,
    statement_id: state.statementId,
  };
  try {
    await api("/transactions", { method: "POST", body });
    dlg.close();
    toast("Lançamento adicionado");
    $("#view-transacoes").dataset.ready ? await fetchTx() : null;
    await load();
    route();
  } catch (err) { $("#form-error").textContent = err.message; }
});
$("#btn-refresh").addEventListener("click", async () => { await load(); route(); toast("Dados atualizados"); });

/* ---------- faturas ---------- */
async function switchStatement(id) {
  state.statementId = id;
  await load();
  await route();
}
$("#st-select").addEventListener("change", (e) => switchStatement(+e.target.value).catch((err) => toast(err.message, true)));
$("#btn-del-st").addEventListener("click", async () => {
  const s = state.statements.find((x) => x.id === state.statementId);
  if (!s || !confirm(`Excluir "${s.label}" e todos os lançamentos dela? Não dá para desfazer.`)) return;
  try {
    await api(`/statements/${s.id}`, { method: "DELETE" });
    await switchStatement(null);
    toast("Fatura excluída");
  } catch (err) { toast(err.message, true); }
});

const stDlg = $("#dlg-st"), stForm = $("#st-form");
let stPayload = null, stVersion = 0; // payload já conferido; qualquer alteração o descarta
function stReset() {
  stVersion++;
  stPayload = null;
  $("#st-preview").innerHTML = "";
  $("#st-error").textContent = "";
  $("#st-submit").textContent = "Conferir";
}
async function readCsv(file) {
  const buf = await file.arrayBuffer();
  try { return new TextDecoder("utf-8", { fatal: true }).decode(buf); }
  catch { return new TextDecoder("windows-1252").decode(buf); } // CSV salvo pelo Excel
}
function previewHtml(r) {
  return `<p><b>${r.count}</b> lançamentos · <b>${fmt.brl(r.total)}</b> · ${r.installments} ${r.installments === 1 ? "parcela" : "parcelas"} · ${r.needs_review} a revisar</p>
    <div class="scroll"><table>${r.rows.map((t) => `<tr><td>${fmt.dmy(t.posted_on)}</td>
    <td>${esc(t.merchant)}${t.inst_number ? ` <span class="chip">${t.inst_number}/${t.inst_total}</span>` : ""}<div class="raw">${esc(t.category)}</div></td>
    <td class="amt">${fmt.brl(t.amount_cents)}</td></tr>`).join("")}</table></div>`;
}
$("#btn-new-st").addEventListener("click", () => {
  stForm.reset();
  stReset();
  stForm.card_last4.value = state.xray?.statement.last4 || "";
  stDlg.showModal();
});
$("#st-cancel").addEventListener("click", () => stDlg.close());
stForm.addEventListener("input", stReset);
stForm.addEventListener("change", stReset);
stForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = $("#st-submit");
  btn.disabled = true;
  $("#st-error").textContent = "";
  try {
    if (stPayload) {
      const r = await api("/statements", { method: "POST", body: stPayload });
      stDlg.close();
      await switchStatement(r.id);
      toast(`Fatura criada com ${r.count} lançamentos`);
    } else {
      const version = stVersion, f = new FormData(stForm), file = stForm.file.files[0];
      const body = Object.fromEntries(["card_last4", "ref_month", "period_start", "period_end"].map((k) => [k, f.get(k)]));
      if (file) {
        if (file.size > 1_000_000) throw new Error("Arquivo maior que 1 MB");
        body.csv = await readCsv(file);
      }
      const r = await api("/statements", { method: "POST", body: { ...body, dry_run: true } });
      if (version !== stVersion) return; // o formulário mudou durante a conferência
      stPayload = body;
      $("#st-preview").innerHTML = previewHtml(r);
      btn.textContent = file ? "Importar" : "Criar fatura vazia";
    }
  } catch (err) { $("#st-error").textContent = err.message; }
  finally { btn.disabled = false; }
});

window.addEventListener("hashchange", route);
document.querySelectorAll("#view-raio-x").forEach((v) => (v.innerHTML = `<div class="skeleton"></div><div class="skeleton"></div>`));
/* ---------- login ---------- */
const authBox = $("#auth"), authForm = $("#auth-form");
let creating = false;

function showAuth(configured) {
  creating = !configured;
  $("#auth-title").textContent = creating ? "Crie sua senha" : "Entrar";
  $("#auth-hint").textContent = creating ? "Mínimo de 10 caracteres. Guarde no seu gerenciador de senhas." : "";
  $("#auth-confirm").hidden = !creating;
  authForm.confirm.required = creating;
  authForm.password.minLength = creating ? 10 : 1;
  authForm.password.autocomplete = creating ? "new-password" : "current-password";
  authBox.hidden = false;
  authForm.password.focus();
}

async function startApp() {
  authBox.hidden = true;
  $(".shell").hidden = false;
  await load();
  await route();
}

authForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const password = authForm.password.value, error = $("#auth-error");
  error.textContent = "";
  if (creating && password !== authForm.confirm.value) { error.textContent = "As senhas não conferem"; return; }
  try {
    await api(creating ? "/auth/setup" : "/auth/login", { method: "POST", body: { password } });
    authForm.reset();
    await startApp();
  } catch (err) { error.textContent = err.message; }
});

$("#btn-logout").addEventListener("click", async () => {
  try { await api("/auth/logout", { method: "POST" }); location.reload(); }
  catch (err) { toast(err.message, true); }
});

api("/auth/status")
  .then((s) => (s.authenticated ? startApp() : showAuth(s.configured)))
  .catch((e) => toast(e.message, true));
