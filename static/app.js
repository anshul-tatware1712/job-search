const $ = (id) => document.getElementById(id);

const els = {
  company: $("company"),
  website: $("website"),
  jobDescription: $("job-description"),
  searchBtn: $("search-btn"),
  costEstimate: $("cost-estimate"),
  statusMsg: $("status-msg"),
  creditsIndicator: $("credits-indicator"),
  resultsTableBody: document.querySelector("#results-table tbody"),
  resultsEmpty: $("results-empty"),
  allTableBody: document.querySelector("#all-table tbody"),
  allEmpty: $("all-empty"),
  allCount: $("all-count"),
  refreshAllBtn: $("refresh-all-btn"),
  openFolderBtn: $("open-folder-btn"),
  clearAllBtn: $("clear-all-btn"),

  tabBtns: document.querySelectorAll(".tab-btn"),
  viewSearch: $("view-search"),
  viewSettings: $("view-settings"),

  firecrawlKeyInput: $("firecrawl-key-input"),
  saveFirecrawlBtn: $("save-firecrawl-btn"),
  firecrawlStatus: $("firecrawl-status"),

  aiBaseUrl: $("ai-base-url"),
  aiModel: $("ai-model"),
  aiKeyInput: $("ai-key-input"),
  saveAiBtn: $("save-ai-btn"),
  aiStatus: $("ai-status"),

  profileName: $("profile-name"),
  profileTitle: $("profile-title"),
  profileExperience: $("profile-experience"),
  profileResumeLink: $("profile-resume-link"),
  profileIntroLink: $("profile-intro-link"),
  profileHighlights: $("profile-highlights"),
  saveProfileBtn: $("save-profile-btn"),
  profileStatus: $("profile-status"),

  draftModal: $("draft-modal"),
  draftTitle: $("draft-title"),
  draftLoading: $("draft-loading"),
  draftError: $("draft-error"),
  draftContent: $("draft-content"),
  draftSubjectRow: $("draft-subject-row"),
  draftSubject: $("draft-subject"),
  draftBodyLabel: $("draft-body-label"),
  draftBody: $("draft-body"),
  copySubjectBtn: $("copy-subject-btn"),
  copyBodyBtn: $("copy-body-btn"),
  copyAllBtn: $("copy-all-btn"),
  closeDraftBtn: $("close-draft-btn"),
};

let latestContacts = []; // contacts from the most recent search, keyed by linkedin_url

function escapeHtml(str) {
  if (!str) return "";
  return String(str).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// --- Tabs -----------------------------------------------------------------

els.tabBtns.forEach((btn) => {
  btn.addEventListener("click", () => {
    els.tabBtns.forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    const view = btn.dataset.view;
    els.viewSearch.classList.toggle("hidden", view !== "search");
    els.viewSettings.classList.toggle("hidden", view !== "settings");
  });
});

// --- Credits / estimate -----------------------------------------------------

async function refreshEstimate() {
  try {
    const res = await fetch("/api/estimate");
    const data = await res.json();
    els.costEstimate.textContent = `~${data.best} credits (up to ${data.worst} for small companies needing the all-employees fallback)`;
  } catch (e) {
    els.costEstimate.textContent = "";
  }
}

async function refreshCredits() {
  try {
    const res = await fetch("/api/credits");
    const data = await res.json();
    if (data.error) {
      els.creditsIndicator.textContent = "Credits: unavailable";
      return;
    }
    els.creditsIndicator.textContent = `Credits: ${data.credits_used}/${data.credits_total}`;
  } catch (e) {
    els.creditsIndicator.textContent = "Credits: unavailable";
  }
}

// --- Results rendering ------------------------------------------------------

function rowActionsHtml(contact) {
  return `
    <div class="row-actions">
      <button class="btn btn-small btn-soft" data-action="email">Email</button>
      <button class="btn btn-small btn-soft" data-action="linkedin">LinkedIn</button>
    </div>`;
}

function attachRowActions(tr, contact) {
  tr.querySelector('[data-action="email"]').addEventListener("click", () => openDraft("email", contact));
  tr.querySelector('[data-action="linkedin"]').addEventListener("click", () => openDraft("linkedin", contact));
}

function renderResults(rows) {
  latestContacts = rows;
  els.resultsTableBody.innerHTML = "";
  rows.forEach((r) => {
    const tr = document.createElement("tr");
    const link = r.linkedin_url ? `<a class="linkedin-link" href="${r.linkedin_url}" target="_blank">Profile</a>` : "";
    tr.innerHTML = `<td>${escapeHtml(r.name)}</td><td>${escapeHtml(r.title)}</td><td>${escapeHtml(r.location)}</td><td>${link}</td><td>${rowActionsHtml(r)}</td>`;
    attachRowActions(tr, r);
    els.resultsTableBody.appendChild(tr);
  });
  els.resultsEmpty.style.display = rows.length ? "none" : "block";
}

function renderAllContacts(rows) {
  els.allTableBody.innerHTML = "";
  rows.forEach((r) => {
    const tr = document.createElement("tr");
    const link = r.linkedin_url ? `<a class="linkedin-link" href="${r.linkedin_url}" target="_blank">Profile</a>` : "";
    tr.innerHTML = `<td>${escapeHtml(r.company)}</td><td>${escapeHtml(r.name)}</td><td>${escapeHtml(r.title)}</td><td>${link}</td><td>${rowActionsHtml(r)}</td>`;
    attachRowActions(tr, r);
    els.allTableBody.appendChild(tr);
  });
  els.allEmpty.style.display = rows.length ? "none" : "block";
  els.allCount.textContent = rows.length;
}

async function loadAllContacts() {
  const res = await fetch("/api/contacts");
  const data = await res.json();
  renderAllContacts(data.rows || []);
}

function setStatus(msg, isError) {
  els.statusMsg.textContent = msg;
  els.statusMsg.classList.toggle("error", !!isError);
}

// --- Search -----------------------------------------------------------------

async function doSearch() {
  const company = els.company.value.trim();
  if (!company) {
    setStatus("Enter a company name first.", true);
    return;
  }
  els.searchBtn.disabled = true;
  setStatus("Searching...", false);
  try {
    const res = await fetch("/api/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ company, website: els.website.value.trim() }),
    });
    const data = await res.json();
    if (data.error) {
      setStatus(data.error, true);
      renderResults([]);
    } else {
      renderResults(data.rows);
      setStatus(`Found ${data.count} contact${data.count === 1 ? "" : "s"} for "${company}".`, data.count === 0);
      await loadAllContacts();
      await refreshCredits();
    }
  } catch (e) {
    setStatus("Search failed: " + e.message, true);
  } finally {
    els.searchBtn.disabled = false;
  }
}

els.searchBtn.addEventListener("click", doSearch);
els.company.addEventListener("keydown", (e) => { if (e.key === "Enter") doSearch(); });

els.refreshAllBtn.addEventListener("click", loadAllContacts);
els.clearAllBtn.addEventListener("click", async () => {
  if (!confirm("Clear the full contacts.csv list? This can't be undone.")) return;
  await fetch("/api/contacts/clear", { method: "POST" });
  await loadAllContacts();
});
els.openFolderBtn.addEventListener("click", () => fetch("/api/contacts/open-folder", { method: "POST" }));

// --- Settings: Firecrawl -----------------------------------------------------

async function loadConfig() {
  const res = await fetch("/api/config");
  const data = await res.json();
  els.firecrawlKeyInput.placeholder = data.has_api_key ? `Saved (${data.masked_key})` : "fc-...";
  if (data.ai_configured) {
    els.aiBaseUrl.value = data.ai_base_url;
    els.aiModel.value = data.ai_model;
    els.aiKeyInput.placeholder = "Saved (hidden)";
  }
  return data;
}

els.saveFirecrawlBtn.addEventListener("click", async () => {
  const apiKey = els.firecrawlKeyInput.value.trim();
  if (!apiKey) {
    els.firecrawlStatus.textContent = "Enter an API key first.";
    els.firecrawlStatus.classList.add("error");
    return;
  }
  const res = await fetch("/api/config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ api_key: apiKey }),
  });
  const data = await res.json();
  if (data.error) {
    els.firecrawlStatus.textContent = data.error;
    els.firecrawlStatus.classList.add("error");
  } else {
    els.firecrawlStatus.textContent = "Saved.";
    els.firecrawlStatus.classList.remove("error");
    await refreshCredits();
    await loadConfig();
  }
});

// --- Settings: AI provider ----------------------------------------------

els.saveAiBtn.addEventListener("click", async () => {
  const body = {
    base_url: els.aiBaseUrl.value.trim(),
    model: els.aiModel.value.trim(),
    api_key: els.aiKeyInput.value.trim(),
  };
  const res = await fetch("/api/ai-config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json();
  if (data.error) {
    els.aiStatus.textContent = data.error;
    els.aiStatus.classList.add("error");
  } else {
    els.aiStatus.textContent = "Saved.";
    els.aiStatus.classList.remove("error");
    await loadConfig();
  }
});

// --- Settings: Profile --------------------------------------------------

async function loadProfile() {
  const res = await fetch("/api/profile");
  const data = await res.json();
  els.profileName.value = data.full_name || "";
  els.profileTitle.value = data.title || "";
  els.profileExperience.value = data.years_experience || "";
  els.profileResumeLink.value = data.resume_link || "";
  els.profileIntroLink.value = data.intro_link || "";
  els.profileHighlights.value = data.highlights || "";
}

els.saveProfileBtn.addEventListener("click", async () => {
  const body = {
    full_name: els.profileName.value.trim(),
    title: els.profileTitle.value.trim(),
    years_experience: els.profileExperience.value.trim(),
    resume_link: els.profileResumeLink.value.trim(),
    intro_link: els.profileIntroLink.value.trim(),
    highlights: els.profileHighlights.value.trim(),
  };
  await fetch("/api/profile", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  els.profileStatus.textContent = "Saved.";
  els.profileStatus.classList.remove("error");
});

// --- Draft modal (Generate Email / LinkedIn) ---------------------------

let currentDraft = null; // { subject, body }

function resetDraftModal() {
  els.draftLoading.classList.add("hidden");
  els.draftError.classList.add("hidden");
  els.draftContent.classList.add("hidden");
  els.copySubjectBtn.classList.add("hidden");
  els.copyBodyBtn.classList.add("hidden");
  els.copyAllBtn.classList.add("hidden");
  els.draftSubjectRow.classList.add("hidden");
}

// Turns plain text with blank-line paragraphs and "- " bullet lines into
// readable HTML (bullet lists render as actual <ul><li>, not raw dashes).
function renderBodyHtml(text) {
  if (!text) return "";
  const blocks = text.split(/\n\s*\n/);
  let html = "";
  for (const block of blocks) {
    const lines = block.split("\n").map((l) => l.trim()).filter(Boolean);
    let paraLines = [];
    let bulletLines = [];
    const flushPara = () => {
      if (paraLines.length) { html += `<p>${escapeHtml(paraLines.join(" "))}</p>`; paraLines = []; }
    };
    const flushBullets = () => {
      if (bulletLines.length) { html += "<ul>" + bulletLines.map((b) => `<li>${escapeHtml(b)}</li>`).join("") + "</ul>"; bulletLines = []; }
    };
    for (const line of lines) {
      if (line.startsWith("- ") || line.startsWith("• ")) {
        flushPara();
        bulletLines.push(line.replace(/^[-•]\s*/, ""));
      } else {
        flushBullets();
        paraLines.push(line);
      }
    }
    flushBullets();
    flushPara();
  }
  return html || `<p>${escapeHtml(text)}</p>`;
}

async function openDraft(type, contact) {
  resetDraftModal();
  els.draftModal.classList.remove("hidden");
  els.draftTitle.textContent = type === "email" ? `Email draft — ${contact.name}` : `LinkedIn message — ${contact.name}`;
  els.draftLoading.classList.remove("hidden");
  els.draftBodyLabel.textContent = type === "email" ? "Body" : "Message";

  try {
    const res = await fetch(`/api/generate/${type}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ contact, job_description: els.jobDescription.value.trim() }),
    });
    const data = await res.json();
    els.draftLoading.classList.add("hidden");
    if (data.error) {
      els.draftError.textContent = data.error;
      els.draftError.classList.remove("hidden");
      return;
    }
    if (type === "email") {
      els.draftSubjectRow.classList.remove("hidden");
      els.draftSubject.textContent = data.subject || "";
      els.draftBody.innerHTML = renderBodyHtml(data.body || "");
      els.copySubjectBtn.classList.remove("hidden");
      currentDraft = { subject: data.subject || "", body: data.body || "" };
    } else {
      els.draftBody.innerHTML = renderBodyHtml(data.message || "");
      currentDraft = { subject: "", body: data.message || "" };
    }
    els.draftContent.classList.remove("hidden");
    els.copyBodyBtn.classList.remove("hidden");
    els.copyAllBtn.classList.remove("hidden");
  } catch (e) {
    els.draftLoading.classList.add("hidden");
    els.draftError.textContent = "Request failed: " + e.message;
    els.draftError.classList.remove("hidden");
  }
}

async function copyText(text, btn) {
  try {
    await navigator.clipboard.writeText(text);
    const original = btn.textContent;
    btn.textContent = "Copied!";
    setTimeout(() => (btn.textContent = original), 1200);
  } catch (e) { /* ignore */ }
}

els.closeDraftBtn.addEventListener("click", () => els.draftModal.classList.add("hidden"));
els.copySubjectBtn.addEventListener("click", () => currentDraft && copyText(currentDraft.subject, els.copySubjectBtn));
els.copyBodyBtn.addEventListener("click", () => currentDraft && copyText(currentDraft.body, els.copyBodyBtn));
els.copyAllBtn.addEventListener("click", () => {
  if (!currentDraft) return;
  const text = currentDraft.subject ? `Subject: ${currentDraft.subject}\n\n${currentDraft.body}` : currentDraft.body;
  copyText(text, els.copyAllBtn);
});

// --- Init ----------------------------------------------------------------

(async function init() {
  refreshEstimate();
  await refreshCredits();
  await loadAllContacts();
  await loadConfig();
  await loadProfile();
})();
