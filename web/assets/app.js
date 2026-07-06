const state = {
  leads: [],
  selectedLead: null,
  detailLeadIds: [],
  filter: "",
  query: "",
  page: 1,
  pageSize: Number(localStorage.getItem("signalReachPageSize") || 10),
  theme: localStorage.getItem("signalReachTheme") || "light",
};

const els = {
  leadInput: document.querySelector("#leadInput"),
  sourceUrl: document.querySelector("#sourceUrl"),
  smtpCheck: document.querySelector("#smtpCheck"),
  analyzeButton: document.querySelector("#analyzeButton"),
  sampleButton: document.querySelector("#sampleButton"),
  clearButton: document.querySelector("#clearButton"),
  themeToggle: document.querySelector("#themeToggle"),
  runState: document.querySelector("#runState"),
  metricTotal: document.querySelector("#metricTotal"),
  metricLikely: document.querySelector("#metricLikely"),
  metricRisky: document.querySelector("#metricRisky"),
  metricInvalid: document.querySelector("#metricInvalid"),
  metricConfidence: document.querySelector("#metricConfidence"),
  leadRows: document.querySelector("#leadRows"),
  searchInput: document.querySelector("#searchInput"),
  statusFilter: document.querySelector("#statusFilter"),
  pageSizeSelect: document.querySelector("#pageSizeSelect"),
  previousPageButton: document.querySelector("#previousPageButton"),
  nextPageButton: document.querySelector("#nextPageButton"),
  pageIndicator: document.querySelector("#pageIndicator"),
  paginationSummary: document.querySelector("#paginationSummary"),
  tableSubhead: document.querySelector("#tableSubhead"),
  detailSubhead: document.querySelector("#detailSubhead"),
  bestEmail: document.querySelector("#bestEmail"),
  bestStatus: document.querySelector("#bestStatus"),
  bestConfidence: document.querySelector("#bestConfidence"),
  confidenceBar: document.querySelector("#confidenceBar"),
  detailPerson: document.querySelector("#detailPerson"),
  detailCompany: document.querySelector("#detailCompany"),
  detailDomain: document.querySelector("#detailDomain"),
  detailDns: document.querySelector("#detailDns"),
  candidateList: document.querySelector("#candidateList"),
  candidateCount: document.querySelector("#candidateCount"),
  copyEmailButton: document.querySelector("#copyEmailButton"),
  previousLeadButton: document.querySelector("#previousLeadButton"),
  nextLeadButton: document.querySelector("#nextLeadButton"),
  leadPosition: document.querySelector("#leadPosition"),
};

const sampleInput = `Aaron Harris, Founder at Magical Labs, https://magical.com
Sarah Chen, Head of Talent at Orbital Materials, https://orbitalmaterials.com/jobs
Priya Shah, Founder, Finpilot, finpilot.com
Name: Marco Ruiz | Company: Apex Bio | Website: apexbio.com | Title: VP Growth`;

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

async function request(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) {
    throw new Error(data.error || "Request failed");
  }
  return data;
}

async function loadSummary() {
  const summary = await request("/api/summary");
  renderSummary(summary);
}

async function loadLeads(options = {}) {
  const params = new URLSearchParams();
  if (state.filter) params.set("status", state.filter);
  if (state.query) params.set("q", state.query);
  const data = await request(`/api/leads?${params.toString()}`);
  state.leads = data.leads || [];
  if (options.resetPage) {
    state.page = 1;
  }
  clampPage();

  const allIds = state.leads.map((lead) => String(lead.id));
  state.detailLeadIds = state.detailLeadIds.filter((id) => allIds.includes(String(id)));
  const selectedExists = state.selectedLead && allIds.includes(String(state.selectedLead.id));
  if (!selectedExists) {
    state.selectedLead = null;
  }
  renderRows();
  if (!options.skipAutoSelect && !state.selectedLead && state.leads[0]) {
    const pageIds = paginatedLeads().map((lead) => String(lead.id));
    await selectLead(state.leads[0].id, pageIds);
  } else if (!state.leads.length) {
    renderDetail();
  } else {
    renderDetail();
  }
}

async function selectLead(id, contextIds = null) {
  if (contextIds) {
    state.detailLeadIds = contextIds.map((item) => String(item));
  }
  const data = await request(`/api/leads/${id}`);
  state.selectedLead = data.lead;
  renderRows();
  renderDetail();
}

async function selectAdjacentLead(direction) {
  const index = selectedLeadIndex();
  if (index === -1) return;
  const nextIndex = index + direction;
  const detailIds = activeDetailLeadIds();
  if (nextIndex < 0 || nextIndex >= detailIds.length) return;
  await selectLead(detailIds[nextIndex], detailIds);
}

async function analyzeLeads() {
  const rawText = els.leadInput.value.trim();
  if (!rawText) {
    setRunState("Paste leads", "warn");
    return;
  }
  setBusy(true);
  try {
    const data = await request("/api/analyze", {
      method: "POST",
      body: JSON.stringify({
        raw_text: rawText,
        source_url: els.sourceUrl.value.trim(),
        smtp_check: els.smtpCheck.checked,
      }),
    });
    renderSummary(data.summary);
    const batchIds = (data.leads || []).map((lead) => String(lead.id));
    state.detailLeadIds = batchIds;
    state.selectedLead = null;
    await loadLeads({ resetPage: true, skipAutoSelect: true });
    if (data.leads?.[0]) {
      await selectLead(data.leads[0].id, batchIds);
    }
    setRunState(`Processed ${data.leads.length}`, "ok");
  } catch (error) {
    setRunState(error.message, "error");
  } finally {
    setBusy(false);
  }
}

async function clearLeads() {
  const confirmed = window.confirm("Clear all locally saved leads?");
  if (!confirmed) return;
  setBusy(true);
  try {
    const data = await request("/api/clear", { method: "POST", body: "{}" });
    state.leads = [];
    state.selectedLead = null;
    state.detailLeadIds = [];
    state.page = 1;
    renderSummary(data.summary);
    renderRows();
    renderDetail();
    setRunState("Cleared", "ok");
  } catch (error) {
    setRunState(error.message, "error");
  } finally {
    setBusy(false);
  }
}

function renderSummary(summary) {
  els.metricTotal.textContent = summary.total ?? 0;
  els.metricLikely.textContent = summary.likely ?? 0;
  els.metricRisky.textContent = summary.risky ?? 0;
  els.metricInvalid.textContent = summary.invalid ?? 0;
  els.metricConfidence.textContent = summary.average_confidence ?? 0;
}

function renderRows() {
  clampPage();
  const pageRows = paginatedLeads();
  const total = state.leads.length;
  const totalPages = pageCount();
  els.tableSubhead.textContent = `${total} lead${total === 1 ? "" : "s"} visible`;
  if (!state.leads.length) {
    els.leadRows.innerHTML = `<tr><td colspan="6" class="empty-cell">No leads match this view.</td></tr>`;
    renderPagination();
    return;
  }

  els.leadRows.innerHTML = pageRows
    .map((lead) => {
      const selected = state.selectedLead?.id === lead.id ? "selected" : "";
      const confidence = Number(lead.confidence || 0);
      return `
        <tr class="${selected}" data-id="${lead.id}">
          <td class="person-cell">
            <strong>${escapeHtml(lead.person_name || "Unknown person")}</strong>
            <span>${escapeHtml(lead.title || lead.source_url || "No title")}</span>
          </td>
          <td class="company-cell">
            <strong>${escapeHtml(lead.company_name || "Unknown company")}</strong>
            <span>${escapeHtml(lead.domain || "No domain")}</span>
          </td>
          <td class="email-cell"><strong>${escapeHtml(lead.primary_email || "-")}</strong></td>
          <td>${statusPill(lead.status)}</td>
          <td class="confidence-cell">
            <strong>${confidence}%</strong>
            <div class="mini-rail"><span style="width:${confidence}%"></span></div>
          </td>
          <td>${riskPill(lead.risk)}</td>
        </tr>`;
    })
    .join("");

  const pageIds = pageRows.map((lead) => String(lead.id));
  els.leadRows.querySelectorAll("tr[data-id]").forEach((row) => {
    row.addEventListener("click", () => selectLead(row.dataset.id, pageIds));
  });
  renderPagination(total, totalPages, pageRows.length);
}

function renderDetail() {
  const lead = state.selectedLead;
  if (!lead) {
    els.detailSubhead.textContent = "Choose a row to inspect candidates.";
    els.bestEmail.textContent = "No lead selected";
    els.bestStatus.textContent = "waiting";
    els.bestConfidence.textContent = "0%";
    els.confidenceBar.style.width = "0%";
    els.detailPerson.textContent = "-";
    els.detailCompany.textContent = "-";
    els.detailDomain.textContent = "-";
    els.detailDns.textContent = "-";
    els.candidateCount.textContent = "0 options";
    els.candidateList.innerHTML = "";
    renderLeadNav();
    return;
  }

  const confidence = Number(lead.confidence || 0);
  els.detailSubhead.textContent = `${lead.company_name || "Company"} candidate profile`;
  els.bestEmail.textContent = lead.primary_email || "No candidate";
  els.bestStatus.textContent = lead.status || "unknown";
  els.bestConfidence.textContent = `${confidence}%`;
  els.confidenceBar.style.width = `${confidence}%`;
  els.detailPerson.textContent = lead.person_name || "-";
  els.detailCompany.textContent = lead.company_name || "-";
  els.detailDomain.textContent = lead.domain || "-";
  els.detailDns.textContent = lead.dns_status || "-";
  els.candidateCount.textContent = `${lead.candidates?.length || 0} option${lead.candidates?.length === 1 ? "" : "s"}`;
  els.candidateList.innerHTML = renderCandidates(lead.candidates || []);
  renderLeadNav();
}

function renderCandidates(candidates) {
  if (!candidates.length) {
    return `<div class="candidate"><div><div class="candidate-email">No candidates</div></div><span class="candidate-score">0%</span></div>`;
  }
  return candidates
    .map(
      (candidate) => `
      <div class="candidate">
        <div>
          <div class="candidate-email">${escapeHtml(candidate.email)}</div>
          <div class="candidate-reason">${escapeHtml(candidate.reasons || candidate.pattern)}</div>
        </div>
        <div class="candidate-actions">
          <button class="candidate-copy" type="button" data-copy-email="${escapeHtml(candidate.email)}">Copy</button>
          <span class="candidate-score">${Number(candidate.score || 0)}%</span>
        </div>
      </div>`,
    )
    .join("");
}

function renderLeadNav() {
  const index = selectedLeadIndex();
  const total = activeDetailLeadIds().length;
  const hasSelection = index >= 0;
  els.leadPosition.textContent = hasSelection ? `${index + 1} / ${total}` : `0 / ${total}`;
  els.previousLeadButton.disabled = !hasSelection || index === 0;
  els.nextLeadButton.disabled = !hasSelection || index === total - 1;
}

function selectedLeadIndex() {
  if (!state.selectedLead) return -1;
  return activeDetailLeadIds().findIndex((id) => String(id) === String(state.selectedLead.id));
}

function activeDetailLeadIds() {
  const available = new Set(state.leads.map((lead) => String(lead.id)));
  const scopedIds = state.detailLeadIds.filter((id) => available.has(String(id)));
  if (scopedIds.length) return scopedIds;
  return paginatedLeads().map((lead) => String(lead.id));
}

function paginatedLeads() {
  const start = (state.page - 1) * state.pageSize;
  return state.leads.slice(start, start + state.pageSize);
}

function pageCount() {
  return Math.max(1, Math.ceil(state.leads.length / state.pageSize));
}

function clampPage() {
  state.page = Math.min(Math.max(1, state.page), pageCount());
}

function renderPagination(total = state.leads.length, totalPages = pageCount(), pageRowCount = paginatedLeads().length) {
  clampPage();
  const start = total ? (state.page - 1) * state.pageSize + 1 : 0;
  const end = total ? start + pageRowCount - 1 : 0;
  els.paginationSummary.textContent = total
    ? `Showing ${start}-${end} of ${total} leads`
    : "Showing 0 leads";
  els.pageIndicator.textContent = `Page ${state.page} of ${totalPages}`;
  els.previousPageButton.disabled = state.page <= 1;
  els.nextPageButton.disabled = state.page >= totalPages;
}

function statusPill(status) {
  const normalized = String(status || "unknown").toLowerCase();
  return `<span class="status-pill status-${escapeHtml(normalized)}">${escapeHtml(normalized)}</span>`;
}

function riskPill(risk) {
  const normalized = String(risk || "medium").toLowerCase();
  return `<span class="risk-pill risk-${escapeHtml(normalized)}">${escapeHtml(normalized)}</span>`;
}

function setBusy(isBusy) {
  els.analyzeButton.disabled = isBusy;
  els.sampleButton.disabled = isBusy;
  els.clearButton.disabled = isBusy;
  if (isBusy) {
    setRunState("Working", "busy");
  }
}

function setRunState(text, tone = "") {
  els.runState.textContent = text;
  els.runState.dataset.tone = tone;
}

function applyTheme(theme) {
  state.theme = theme === "dark" ? "dark" : "light";
  document.documentElement.dataset.theme = state.theme;
  els.themeToggle.checked = state.theme === "dark";
  localStorage.setItem("signalReachTheme", state.theme);
}

async function copyText(value, label = "Copied") {
  if (!value) return;
  try {
    await navigator.clipboard.writeText(value);
  } catch (_error) {
    const fallback = document.createElement("textarea");
    fallback.value = value;
    fallback.setAttribute("readonly", "");
    fallback.style.position = "fixed";
    fallback.style.left = "-9999px";
    document.body.appendChild(fallback);
    fallback.select();
    document.execCommand("copy");
    fallback.remove();
  }
  setRunState(label, "ok");
}

function debounce(fn, delay = 220) {
  let timer;
  return (...args) => {
    window.clearTimeout(timer);
    timer = window.setTimeout(() => fn(...args), delay);
  };
}

els.analyzeButton.addEventListener("click", analyzeLeads);
els.sampleButton.addEventListener("click", () => {
  els.leadInput.value = sampleInput;
  setRunState("Sample loaded", "ok");
});
els.clearButton.addEventListener("click", clearLeads);
els.themeToggle.addEventListener("change", (event) => {
  applyTheme(event.target.checked ? "dark" : "light");
});
els.previousLeadButton.addEventListener("click", () => selectAdjacentLead(-1));
els.nextLeadButton.addEventListener("click", () => selectAdjacentLead(1));
els.previousPageButton.addEventListener("click", () => {
  state.page -= 1;
  clampPage();
  renderRows();
});
els.nextPageButton.addEventListener("click", () => {
  state.page += 1;
  clampPage();
  renderRows();
});
els.pageSizeSelect.value = String(state.pageSize);
els.pageSizeSelect.addEventListener("change", (event) => {
  state.pageSize = Number(event.target.value);
  localStorage.setItem("signalReachPageSize", String(state.pageSize));
  state.page = 1;
  renderRows();
});
els.statusFilter.addEventListener("change", async (event) => {
  state.filter = event.target.value;
  await loadLeads({ resetPage: true });
});
els.searchInput.addEventListener(
  "input",
  debounce(async (event) => {
    state.query = event.target.value.trim();
    await loadLeads({ resetPage: true });
  }),
);
els.copyEmailButton.addEventListener("click", async () => {
  const email = state.selectedLead?.primary_email;
  await copyText(email, "Email copied");
});
els.candidateList.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-copy-email]");
  if (!button) return;
  await copyText(button.dataset.copyEmail, "Candidate copied");
});

applyTheme(state.theme);
Promise.all([loadSummary(), loadLeads()]).catch((error) => setRunState(error.message, "error"));
