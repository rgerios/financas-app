/* Extratos bancários: importação, raio-x, revisão e lançamentos. Usa api, esc, fmt, Charts e toast. */
const bankState = { accountId: null, month: "", pending: null, version: 0, filters: { q: "", review: false } };

const bankQuery = (extra = {}) => {
  const p = new URLSearchParams({ account_id: bankState.accountId });
  if (bankState.month) p.set("month", bankState.month);
  Object.entries(extra).forEach(([k, v]) => v && p.set(k, v));
  return "?" + p;
};

const catOptions = (selected) =>
  state.cats.map((c) => `<option value="${c.id}" ${c.id === selected ? "selected" : ""}>${esc(c.name)}</option>`).join("");

const list = (items, line, empty = "Nada neste período.") =>
  items.length ? `<table class="mini">${items.map(line).join("")}</table>` : `<p class="muted">${empty}</p>`;

function balanceChart(points) {
  const W = 760, H = 200, pl = 8, pt = 10, pb = 22;
  const values = points.map((p) => p.total), min = Math.min(0, ...values), max = Math.max(1, ...values);
  const t = (d) => Date.parse(d + "T12:00:00Z"), t0 = t(points[0].date), span = t(points.at(-1).date) - t0 || 1;
  const x = (p) => pl + ((t(p.date) - t0) / span) * (W - pl * 2);
  const y = (v) => pt + (1 - (v - min) / (max - min)) * (H - pt - pb);
  const line = points.map((p) => `${x(p)},${y(p.total)}`).join(" ");
  return `<div class="chart"><svg viewBox="0 0 ${W} ${H}">
    <line class="grid-l" x1="${pl}" x2="${W - pl}" y1="${y(0)}" y2="${y(0)}"/>
    <polyline points="${line}" fill="none" stroke="#7cf0c9" stroke-width="2"/>
    ${points.map((p) => `<circle cx="${x(p)}" cy="${y(p.total)}" r="3.5" fill="${p.total < 0 ? "#ff7a9a" : "#7cf0c9"}"><title>${fmt.dm(p.date)}: ${fmt.brl(p.total)}</title></circle>`).join("")}
    <text x="${pl}" y="${H - 5}">${fmt.dm(points[0].date)}</text>
    <text x="${W - pl}" y="${H - 5}" text-anchor="end">${fmt.dm(points.at(-1).date)}</text></svg></div>
    <p class="muted hint">Saldo no fim de cada dia com movimento. Maior: ${fmt.brl(Math.max(...values))} · menor: ${fmt.brl(Math.min(...values))}</p>`;
}

function monthlyChart(months) {
  const max = Math.max(1, ...months.flatMap((m) => [m.inflow, m.outflow]));
  const bar = (v, cls, label) => `<div class="mbar"><span>${label}</span><div class="track"><i class="${cls}" style="width:${(Math.max(v, 0) / max) * 100}%"></i></div><b>${fmt.brl(v)}</b></div>`;
  return months.map((m) => `<div class="mgroup"><strong>${esc(m.label)}</strong>${bar(m.inflow, "income", "Entradas")}${bar(m.outflow, "expense", "Saídas")}</div>`).join("");
}

const importCard = () => `
  <div class="card bank-block">
    <h2>Importar extrato <em>CSV de conta corrente</em></h2>
    <div class="import-row">
      <input type="file" id="bank-file" accept=".csv,text/csv">
      <button class="btn primary" id="bank-import" disabled>Importar</button>
    </div>
    <p class="muted hint">Escolha o arquivo para ver a prévia. Nada é gravado antes de clicar em Importar. Períodos sobrepostos não duplicam.</p>
    <p class="form-error" id="bank-error"></p>
    <div id="bank-preview" class="st-preview"></div>
  </div>`;

function previewBank(r) {
  const diff = r.header_balance !== null && r.header_balance !== r.closing;
  return `<p>Conta <b>${esc(r.account)}</b> · ${fmt.dmy(r.period_start)} a ${fmt.dmy(r.period_end)}</p>
    <p><b>${r.new_rows}</b> novos · ${r.duplicates} já importados · entradas ${fmt.brl(r.inflow)} · saídas ${fmt.brl(r.outflow)} · ${r.needs_review} a confirmar</p>
    <p class="muted">Saldos conferidos linha a linha: de ${fmt.brl(r.opening)} a ${fmt.brl(r.closing)}.${diff ? ` O topo do arquivo informa ${fmt.brl(r.header_balance)}, diferente do saldo do último lançamento.` : ""}</p>
    <div class="scroll"><table>${r.rows.slice(0, 100).map((t) => `<tr><td>${fmt.dmy(t.posted_on)}</td>
      <td>${esc(t.counterparty)}<div class="raw">${esc(t.type)}${t.city ? " · " + esc(t.city) : ""} · ${esc(t.category)}</div></td>
      <td class="amt">${fmt.brl(t.amount_cents)}</td></tr>`).join("")}</table></div>
    ${r.rows.length > 100 ? `<p class="muted">Mostrando 100 de ${r.rows.length}.</p>` : ""}`;
}

function bindImport(root) {
  const file = root.querySelector("#bank-file"), button = root.querySelector("#bank-import");
  const error = root.querySelector("#bank-error"), preview = root.querySelector("#bank-preview");
  file.addEventListener("change", async () => {
    const version = ++bankState.version;
    bankState.pending = null; button.disabled = true; error.textContent = ""; preview.innerHTML = "";
    const f = file.files[0];
    if (!f) return;
    try {
      if (f.size > 2_000_000) throw new Error("Arquivo maior que 2 MB");
      const csv = await readCsv(f);
      const r = await api("/bank/import", { method: "POST", body: { csv, dry_run: true } });
      if (version !== bankState.version) return;
      preview.innerHTML = previewBank(r);
      if (r.new_rows) { bankState.pending = csv; button.disabled = false; }
    } catch (e) { if (version === bankState.version) error.textContent = e.message; }
  });
  button.addEventListener("click", async () => {
    if (!bankState.pending) return;
    button.disabled = true;
    try {
      const r = await api("/bank/import", { method: "POST", body: { csv: bankState.pending } });
      bankState.pending = null; bankState.accountId = r.account_id; bankState.month = "";
      toast(`${r.new_rows} lançamentos importados`);
      await viewBank();
      Motion.enter($("#view-extratos"));
    } catch (e) { error.textContent = e.message; button.disabled = false; }
  });
}

async function viewBank() {
  const root = $("#view-extratos");
  const accounts = await api("/bank/accounts");
  if (!accounts.length) {
    bankState.accountId = null;
    root.innerHTML = importCard();
    bindImport(root);
    return;
  }
  if (!accounts.some((a) => a.id === bankState.accountId)) bankState.accountId = accounts[0].id;
  let x;
  try { x = await api("/bank/xray" + bankQuery()); }
  catch (e) { if (!bankState.month) throw e; bankState.month = ""; x = await api("/bank/xray" + bankQuery()); }
  const [pending, imports] = await Promise.all([
    api("/bank/pending?account_id=" + bankState.accountId),
    api("/bank/imports?account_id=" + bankState.accountId),
  ]);
  const k = x.kpis;
  const monthName = (m) => monthLabel(m);
  const kpi = (label, value, sub) => `<div class="card kpi"><div class="l">${label}</div><div class="v num">${fmt.brl(value)}</div><div class="s">${sub}</div></div>`;

  root.innerHTML = `
    <div class="toolbar">
      <select id="bank-account" class="st-select" aria-label="Conta">${accounts.map((a) => `<option value="${a.id}" ${a.id === bankState.accountId ? "selected" : ""}>${esc(a.label)}</option>`).join("")}</select>
      <select id="bank-month" class="st-select" aria-label="Mês"><option value="">Todo o período</option>${x.months.map((m) => `<option value="${m}" ${m === bankState.month ? "selected" : ""}>${monthName(m)}</option>`).join("")}</select>
      <span class="muted">${fmt.dmy(x.period.start)} a ${fmt.dmy(x.period.end)} · ${x.period.count} lançamentos</span>
    </div>
    <div class="grid k4 bank-block">
      ${kpi("Entradas", k.inflow, "sem movimentações neutras")}
      ${kpi("Saídas", k.outflow, "sem movimentações neutras")}
      ${kpi("Resultado", k.result, "entradas menos saídas")}
      ${kpi("Saldo no último lançamento", k.closing, `início ${fmt.brl(k.opening)} · menor fim de dia ${fmt.brl(k.lowest_close)}`)}
    </div>
    <div class="card bank-block"><h2>Diagnóstico <em>regras determinísticas</em></h2><div class="insights">${x.insights.map(insightHtml).join("")}</div></div>
    <div class="card bank-block" ${pending.length ? "" : "hidden"}>
      <h2>Confirmar categorias <em>${pending.length} nomes · maiores primeiro · vale para todos os lançamentos do nome</em></h2>
      <div class="scroll tall"><table class="mini">${pending.map((p) => `<tr>
        <td>${esc(p.name)}<div class="raw">${p.count}x${p.inflow ? " · entrou " + fmt.brl(p.inflow) : ""}${p.outflow ? " · saiu " + fmt.brl(p.outflow) : ""}</div></td>
        <td><select class="catsel" data-tx="${p.tx_id}">${catOptions(p.category_id)}</select></td>
        <td><button class="btn" data-ok="${p.tx_id}">Confirmar</button></td></tr>`).join("")}</table></div>
    </div>
    <div class="grid">
      <div class="card span2"><h2>Mês a mês <em>todo o histórico</em></h2>${monthlyChart(x.monthly)}</div>
      <div class="card"><h2>Saídas por categoria</h2>${x.by_category.length ? Charts.hbars(x.by_category, { sub: (c) => `${c.count} lançamentos · ${fmt.pct(c.share)}` }) : `<p class="muted">Sem saídas.</p>`}</div>
    </div>
    <div class="card bank-block"><h2>Evolução do saldo</h2>${balanceChart(x.balance)}</div>
    <div class="grid bank-cols">
      <div class="card"><h2>Para onde foi</h2>${Charts.hbars(x.top_destinations, { sub: (c) => `${c.count}x` })}</div>
      <div class="card"><h2>De onde veio</h2>${Charts.hbars(x.top_sources, { color: "#7cf0c9", sub: (c) => `${c.count}x` })}</div>
      <div class="card"><h2>Compras no débito por cidade</h2>${Charts.hbars(x.debit_cities, { color: "#5fb4ff" })}</div>
    </div>
    <div class="grid bank-cols">
      <div class="card"><h2>Recorrentes <em>3 meses ou mais</em></h2>${list(x.recurring, (r) => `<tr><td>${esc(r.name)}<div class="raw">${r.count}x em ${r.months} meses</div></td><td class="amt">${fmt.brl(r.monthly_avg)}/mês</td></tr>`)}</div>
      <div class="card"><h2>Por tipo de lançamento <em>saldo líquido</em></h2>${list(x.by_type, (t) => `<tr><td>${esc(t.name)}<div class="raw">${t.count}x</div></td><td class="amt">${fmt.brl(t.net)}</td></tr>`)}</div>
      <div class="card"><h2>Movimentações neutras</h2>${list(x.neutral, (n) => `<tr><td>${esc(n.name)}<div class="raw">entrou ${fmt.brl(n.inflow)}</div></td><td class="amt">saiu ${fmt.brl(n.outflow)}</td></tr>`, "Nenhuma marcada. Classifique transferências entre suas contas como 'Transferência própria'.")}</div>
    </div>
    <div class="card bank-block table-card">
      <h2>Lançamentos</h2>
      <div class="toolbar">
        <input type="search" id="bank-q" placeholder="Buscar nome ou tipo…" value="${esc(bankState.filters.q)}">
        <label class="check"><input type="checkbox" id="bank-rev" ${bankState.filters.review ? "checked" : ""}> Só a confirmar</label>
      </div>
      <div class="scroll tall"><table><thead><tr><th>Data</th><th>Nome</th><th>Categoria</th><th class="r">Valor</th><th class="r">Saldo</th></tr></thead><tbody id="bank-rows"></tbody></table></div>
    </div>
    ${importCard()}
    <div class="card bank-block"><h2>Importações</h2>${list(imports, (i) => `<tr><td>${fmt.dmy(i.period_start)} a ${fmt.dmy(i.period_end)}<div class="raw">${i.tx_count} lançamentos</div></td><td class="r"><button class="btn ghost" data-undo="${i.id}">Desfazer</button></td></tr>`)}</div>`;

  const guard = (fn) => async (...args) => { try { await fn(...args); } catch (e) { toast(e.message, true); } };
  let request = 0;
  const loadRows = guard(async () => {
    const mine = ++request;
    const rows = await api("/bank/transactions" + bankQuery({ q: bankState.filters.q, needs_review: bankState.filters.review ? "true" : "" }));
    if (mine !== request) return;
    $("#bank-rows").innerHTML = rows.length ? rows.map((t) => `<tr><td class="muted">${fmt.dmy(t.posted_on)}</td>
      <td><div class="m">${esc(t.counterparty)}</div><div class="raw">${esc(t.type)}${t.city ? " · " + esc(t.city) : ""}</div></td>
      <td><select class="catsel" data-row="${t.id}">${catOptions(t.category_id)}</select>${t.needs_review ? ` <span class="chip warn">confirmar</span>` : ""}</td>
      <td class="amt">${fmt.brl(t.amount_cents)}</td><td class="amt muted">${fmt.brl(t.balance_cents)}</td></tr>`).join("")
      : `<tr><td colspan="5" class="empty">Nenhum lançamento.</td></tr>`;
  });
  const save = async (id, categoryId, all) => {
    await api(`/bank/transactions/${id}`, { method: "PATCH", body: { category_id: categoryId, apply_to_counterparty: all } });
    toast(all ? "Aplicado a todos desse nome" : "Categoria atualizada");
    const scroll = window.scrollY;
    await viewBank();
    window.scrollTo(0, scroll);
  };

  $("#bank-account").addEventListener("change", guard(async (e) => { bankState.accountId = +e.target.value; bankState.month = ""; await viewBank(); Motion.enter(root); }));
  $("#bank-month").addEventListener("change", guard(async (e) => { bankState.month = e.target.value; await viewBank(); Motion.enter(root); }));
  root.querySelectorAll("[data-ok]").forEach((b) => b.addEventListener("click", guard(() =>
    save(b.dataset.ok, +root.querySelector(`[data-tx="${b.dataset.ok}"]`).value, true))));
  $("#bank-rows").addEventListener("change", guard(async (e) => {
    if (e.target.dataset.row) await save(e.target.dataset.row, +e.target.value, false);
  }));
  let timer;
  $("#bank-q").addEventListener("input", (e) => { bankState.filters.q = e.target.value; clearTimeout(timer); timer = setTimeout(loadRows, 220); });
  $("#bank-rev").addEventListener("change", (e) => { bankState.filters.review = e.target.checked; loadRows(); });
  root.querySelectorAll("[data-undo]").forEach((b) => b.addEventListener("click", guard(async () => {
    if (!confirm("Desfazer esta importação? Os lançamentos dela serão apagados.")) return;
    await api(`/bank/imports/${b.dataset.undo}`, { method: "DELETE" });
    toast("Importação desfeita");
    await viewBank();
  })));
  bindImport(root);
  await loadRows();
}
