"use strict";

const state = {
  activeTopicId: null,
  activeTopic: null,
  brief: null,
  coverageStats: null,
  busy: false,
};

const els = {
  sidebar: document.getElementById("sidebar"),
  mobileMenuBtn: document.getElementById("mobileMenuBtn"),
  newTopicBtn: document.getElementById("newTopicBtn"),
  topicList: document.getElementById("topicList"),
  healthStatus: document.getElementById("healthStatus"),
  healthText: document.getElementById("healthText"),
  apiKeyBanner: document.getElementById("apiKeyBanner"),
  activeTopicTitle: document.getElementById("activeTopicTitle"),
  activeTopicMeta: document.getElementById("activeTopicMeta"),
  topicActions: document.getElementById("topicActions"),
  compareBtn: document.getElementById("compareBtn"),
  refreshBtn: document.getElementById("refreshBtn"),
  chatCanvas: document.getElementById("chatCanvas"),
  welcomeView: document.getElementById("welcomeView"),
  topicStream: document.getElementById("topicStream"),
  briefContainer: document.getElementById("briefContainer"),
  compareContainer: document.getElementById("compareContainer"),
  messagesContainer: document.getElementById("messagesContainer"),
  loadingCard: document.getElementById("loadingCard"),
  loadingTitle: document.getElementById("loadingTitle"),
  loadingSub: document.getElementById("loadingSub"),
  suggestedQuestions: document.getElementById("suggestedQuestions"),
  investigateOptions: document.getElementById("investigateOptions"),
  includeRedditCheckbox: document.getElementById("includeRedditCheckbox"),
  chatForm: document.getElementById("chatForm"),
  userInput: document.getElementById("userInput"),
  sendBtn: document.getElementById("sendBtn"),
  composerHint: document.getElementById("composerHint"),
  starterChips: document.getElementById("starterChips"),
};

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str == null ? "" : String(str);
  return div.innerHTML;
}

function safeUrl(url) {
  if (!url) return "";
  try {
    const parsed = new URL(url);
    if (parsed.protocol === "http:" || parsed.protocol === "https:") {
      return parsed.href;
    }
  } catch {
    return "";
  }
  return "";
}

function renderMarkdownSafe(text) {
  const escaped = escapeHtml(text || "");
  const lines = escaped.split("\n");
  let html = "";
  let inList = false;

  for (const rawLine of lines) {
    const line = rawLine.trim();
    const formatted = line
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/\*(.+?)\*/g, "<em>$1</em>");

    if (line.startsWith("- ") || line.startsWith("* ")) {
      if (!inList) {
        html += '<ul class="clean-list">';
        inList = true;
      }
      html += `<li>${formatted.slice(2)}</li>`;
    } else {
      if (inList) {
        html += "</ul>";
        inList = false;
      }
      if (line) {
        html += `<p>${formatted}</p>`;
      }
    }
  }
  if (inList) html += "</ul>";
  return html || `<p>${escaped}</p>`;
}

function setBusy(busy, title = "Working...", sub = "") {
  state.busy = busy;
  els.sendBtn.disabled = busy;
  els.userInput.disabled = busy;
  els.loadingCard.hidden = !busy;
  if (busy) {
    els.loadingTitle.textContent = title;
    els.loadingSub.textContent = sub;
    els.chatCanvas.scrollTop = els.chatCanvas.scrollHeight;
  }
}

function resetToWelcome() {
  state.activeTopicId = null;
  state.activeTopic = null;
  state.brief = null;
  state.coverageStats = null;

  els.welcomeView.hidden = false;
  els.topicStream.hidden = true;
  els.topicActions.hidden = true;
  els.suggestedQuestions.hidden = true;
  els.investigateOptions.hidden = false;
  els.briefContainer.innerHTML = "";
  els.compareContainer.innerHTML = "";
  els.messagesContainer.innerHTML = "";

  els.activeTopicTitle.textContent = "Explore Any News Story Without Bias";
  els.activeTopicMeta.textContent =
    "Fetches coverage across diverse news outlets & Reddit, audits framing bias, and answers your counter-questions.";
  els.userInput.placeholder =
    "Tell me what news you want to explore (even just vague details)...";
  els.composerHint.textContent =
    "Start a new investigation above, or pick a saved topic from the sidebar.";

  renderTopicListCache();
}

let cachedTopics = [];

async function loadHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    if (data.llm_configured) {
      els.healthStatus.classList.remove("warn");
      els.healthText.textContent = `Ready • ${data.model}`;
      els.apiKeyBanner.hidden = true;
    } else {
      els.healthStatus.classList.add("warn");
      els.healthText.textContent = "API Key Needed (.env)";
      els.apiKeyBanner.hidden = false;
    }
  } catch {
    els.healthStatus.classList.add("warn");
    els.healthText.textContent = "Server Offline";
  }
}

async function loadTopics() {
  try {
    const res = await fetch("/api/topics");
    const data = await res.json();
    cachedTopics = data.topics || [];
    renderTopicListCache();
  } catch {
    // ignore silently on initial boot
  }
}

function renderTopicListCache() {
  if (!cachedTopics.length) {
    els.topicList.innerHTML =
      '<div class="empty-hint">No topics yet. Search your first news story!</div>';
    return;
  }

  els.topicList.innerHTML = "";
  for (const t of cachedTopics) {
    const item = document.createElement("div");
    item.className = `topic-item ${t.topic_id === state.activeTopicId ? "active" : ""}`;

    const mainBtn = document.createElement("div");
    mainBtn.className = "topic-item-main";
    mainBtn.innerHTML = `
      <div class="topic-item-title">${escapeHtml(t.topic_title || t.query)}</div>
      <div class="topic-item-meta">${t.article_count || 0} sources • ${t.message_count || 0} msgs</div>
    `;
    mainBtn.addEventListener("click", () => openTopic(t.topic_id));

    const delBtn = document.createElement("button");
    delBtn.className = "topic-del-btn";
    delBtn.type = "button";
    delBtn.title = "Delete topic";
    delBtn.textContent = "✕";
    delBtn.addEventListener("click", async (ev) => {
      ev.stopPropagation();
      await deleteTopicById(t.topic_id);
    });

    item.appendChild(mainBtn);
    item.appendChild(delBtn);
    els.topicList.appendChild(item);
  }
}

async function deleteTopicById(topicId) {
  await fetch(`/api/topics/${encodeURIComponent(topicId)}`, { method: "DELETE" });
  if (state.activeTopicId === topicId) {
    resetToWelcome();
  }
  await loadTopics();
}

async function openTopic(topicId) {
  setBusy(true, "Loading saved investigation...", "Restoring unbiased brief and chat history");
  try {
    const res = await fetch(`/api/topics/${encodeURIComponent(topicId)}`);
    if (!res.ok) throw new Error("Could not load topic");
    const data = await res.json();
    activateTopicView(data);
  } catch (err) {
    appendAssistantBubble(`Could not load topic: ${err.message}`, [], true);
  } finally {
    setBusy(false);
    els.sidebar.classList.remove("open");
  }
}

function activateTopicView(payload) {
  state.activeTopicId = payload.topic.topic_id;
  state.activeTopic = payload.topic;
  state.brief = payload.brief;
  state.coverageStats = payload.coverage_stats;

  els.welcomeView.hidden = true;
  els.topicStream.hidden = false;
  els.topicActions.hidden = false;
  els.investigateOptions.hidden = true;

  els.activeTopicTitle.textContent = payload.topic.topic_title || payload.topic.query;
  els.activeTopicMeta.textContent = `Search query: "${payload.topic.query}"`;
  els.userInput.placeholder =
    "Ask a follow-up or counter-question (e.g., 'What was the government's stand?')...";
  els.composerHint.textContent =
    "Answers are grounded in the collected news articles & Reddit discussions. Click '+ New News Topic' anytime to switch stories.";

  renderBriefCard(payload.brief, payload.coverage_stats);
  if (payload.compare) {
    renderCompareCard(payload.compare);
  } else {
    els.compareContainer.innerHTML = "";
  }
  renderMessages(payload.messages || []);
  renderSuggestedQuestions(payload.brief?.suggested_questions || []);
  renderTopicListCache();
}

function renderBriefCard(brief, stats) {
  if (!brief) {
    els.briefContainer.innerHTML = "";
    return;
  }

  if (brief.error) {
    const sources = stats?.sources || [];
    els.briefContainer.innerHTML = `
      <div class="brief-card">
        <div class="brief-header">
          <strong>Collected Multi-Platform Sources</strong>
          <div class="brief-badge-row">
            <span class="stat-badge">${stats?.news_count ?? 0} News Articles</span>
            <span class="stat-badge reddit">${stats?.reddit_count ?? 0} Reddit Discussions</span>
          </div>
        </div>
        <div class="tab-panel">
          <p><strong>AI synthesis unavailable:</strong> ${escapeHtml(brief.error)}</p>
          ${
            sources.length
              ? `<div class="section-subhead">Fetched Sources (${sources.length})</div><div class="source-chip-list">` +
                sources
                  .map((s) => {
                    const href = safeUrl(s.url);
                    const linkHtml = href
                      ? `<a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${escapeHtml(s.title || s.url)}</a>`
                      : `<span>${escapeHtml(s.title || "Source")}</span>`;
                    return `<div class="source-card"><div><strong>${escapeHtml(s.outlet)}</strong><div>${linkHtml}</div></div></div>`;
                  })
                  .join("") +
                `</div>`
              : ""
          }
        </div>
      </div>`;
    return;
  }

  const newsCount = stats?.news_count ?? 0;
  const redditCount = stats?.reddit_count ?? 0;
  const uniqueSources = stats?.unique_sources ?? 0;
  const perspectives = brief.perspectives || {};
  const bias = brief.bias_analysis || {};
  const breakdown = bias.platform_breakdown || [];
  const loadedExamples = bias.loaded_language_examples || [];
  const sources = stats?.sources || [];

  const card = document.createElement("div");
  card.className = "brief-card";
  card.innerHTML = `
    <div class="brief-header">
      <strong>Unbiased Multi-Platform Analysis</strong>
      <div class="brief-badge-row">
        <span class="stat-badge neutral">Neutral Synthesis</span>
        <span class="stat-badge">${newsCount} News Articles</span>
        <span class="stat-badge reddit">${redditCount} Reddit Discussions</span>
        <span class="stat-badge">${uniqueSources} Unique Sources</span>
      </div>
    </div>
    <div class="brief-tabs" role="tablist">
      <button class="tab-btn active" type="button" data-tab="story">Unbiased Brief</button>
      <button class="tab-btn" type="button" data-tab="bias">Bias Audit (${breakdown.length})</button>
      <button class="tab-btn" type="button" data-tab="facts">Facts &amp; Glossary</button>
      <button class="tab-btn" type="button" data-tab="sources">Sources (${sources.length})</button>
    </div>
    <div class="tab-panel" data-panel="story">
      <div class="neutral-callout">
        ${renderMarkdownSafe(brief.unbiased_story || brief.summary || "")}
      </div>
      <div class="perspective-grid">
        <div class="perspective-box">
          <h4>Government / Official Stand</h4>
          <p>${escapeHtml(perspectives.government_or_official_stand || "Not prominently covered in retrieved sources.")}</p>
        </div>
        <div class="perspective-box">
          <h4>Critics / Opposition Stand</h4>
          <p>${escapeHtml(perspectives.opposition_or_critics_stand || "Not prominently covered in retrieved sources.")}</p>
        </div>
        <div class="perspective-box">
          <h4>Reddit Community Pulse</h4>
          <p>${escapeHtml(perspectives.reddit_community_pulse || "No Reddit discussion included for this topic.")}</p>
        </div>
      </div>
    </div>
    <div class="tab-panel" data-panel="bias" hidden>
      <p><strong>Cross-Platform Bias Assessment:</strong> ${escapeHtml(bias.overall_assessment || "No bias summary available.")}</p>
      <p class="topbar-meta">Note: Outlet stance labels are project reference categorizations, paired with actual framing analysis from the retrieved text.</p>
      ${
        breakdown.length
          ? `<div class="section-subhead">Platform Framing Breakdown</div>` +
            breakdown
              .map(
                (b) => `
            <div class="bias-row">
              <div><strong>${escapeHtml(b.source)}</strong><div class="topbar-meta">${escapeHtml(b.platform)}</div></div>
              <div><span class="tone-pill">${escapeHtml(b.observed_tone || "mixed")}</span></div>
              <div>${escapeHtml(b.framing_note || "")}</div>
            </div>`
              )
              .join("")
          : ""
      }
      ${
        loadedExamples.length
          ? `<div class="section-subhead">Loaded Language vs Neutral Phrasing</div><ul class="clean-list">` +
            loadedExamples
              .map(
                (ex) =>
                  `<li><strong>${escapeHtml(ex.source)}:</strong> "${escapeHtml(ex.loaded_phrase)}" → <em>Neutral:</em> ${escapeHtml(ex.neutral_alternative)}</li>`
              )
              .join("") +
            `</ul>`
          : ""
      }
    </div>
    <div class="tab-panel" data-panel="facts" hidden>
      <div class="section-subhead">Agreed Facts Across Sources</div>
      <ul class="clean-list">
        ${(brief.agreed_facts || []).map((f) => `<li>${escapeHtml(f)}</li>`).join("") || "<li>None listed.</li>"}
      </ul>
      <div class="section-subhead">Disputed or Single-Source Claims</div>
      <ul class="clean-list">
        ${(brief.disputed_or_partial_claims || []).map((c) => `<li>${escapeHtml(c)}</li>`).join("") || "<li>None identified.</li>"}
      </ul>
      <div class="section-subhead">Framing Differences</div>
      <ul class="clean-list">
        ${(brief.framing_differences || []).map((d) => `<li>${escapeHtml(d)}</li>`).join("") || "<li>None noted.</li>"}
      </ul>
      ${
        brief.glossary && Object.keys(brief.glossary).length
          ? `<div class="section-subhead">Glossary</div><ul class="clean-list">` +
            Object.entries(brief.glossary)
              .map(([k, v]) => `<li><strong>${escapeHtml(k)}:</strong> ${escapeHtml(v)}</li>`)
              .join("") +
            `</ul>`
          : ""
      }
    </div>
    <div class="tab-panel" data-panel="sources" hidden>
      <div class="source-chip-list">
        ${sources
          .map((s) => {
            const href = safeUrl(s.url);
            const titleHtml = href
              ? `<a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${escapeHtml(s.title || s.url)}</a>`
              : `<span>${escapeHtml(s.title || "Source")}</span>`;
            const badge =
              s.platform === "reddit"
                ? `<span class="stat-badge reddit">Reddit</span>`
                : `<span class="stat-badge">${escapeHtml(s.govt_stance)} / ${escapeHtml(s.editorial_lean)}</span>`;
            return `
              <div class="source-card">
                <div>
                  <strong>${escapeHtml(s.outlet)}</strong>
                  <div>${titleHtml}</div>
                </div>
                ${badge}
              </div>`;
          })
          .join("")}
      </div>
    </div>
  `;

  const tabBtns = card.querySelectorAll(".tab-btn");
  const tabPanels = card.querySelectorAll(".tab-panel");
  tabBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tab;
      tabBtns.forEach((b) => b.classList.toggle("active", b === btn));
      tabPanels.forEach((p) => {
        p.hidden = p.dataset.panel !== target;
      });
    });
  });

  els.briefContainer.innerHTML = "";
  els.briefContainer.appendChild(card);
}

function renderCompareCard(compareData) {
  if (!compareData || compareData.error) {
    els.compareContainer.innerHTML = "";
    return;
  }
  const pos = compareData.positive || {};
  const neg = compareData.negative || {};
  const diff = compareData.diff || {};

  els.compareContainer.innerHTML = `
    <div class="brief-card">
      <div class="brief-header">
        <strong>Positive vs. Critical Framing Comparison</strong>
      </div>
      <div class="tab-panel">
        <div class="perspective-grid">
          <div class="perspective-box">
            <h4>Favorable / Supportive Framing</h4>
            <p>${escapeHtml(pos.summary || "")}</p>
            <ul class="clean-list" style="margin-top:8px;">
              ${(pos.key_points || []).map((p) => `<li>${escapeHtml(p)}</li>`).join("")}
            </ul>
          </div>
          <div class="perspective-box">
            <h4>Critical / Unfavorable Framing</h4>
            <p>${escapeHtml(neg.summary || "")}</p>
            <ul class="clean-list" style="margin-top:8px;">
              ${(neg.key_points || []).map((p) => `<li>${escapeHtml(p)}</li>`).join("")}
            </ul>
          </div>
        </div>
        ${
          (diff.shared_ground || []).length
            ? `<div class="section-subhead">Shared Ground</div><ul class="clean-list">${diff.shared_ground
                .map((g) => `<li>${escapeHtml(g)}</li>`)
                .join("")}</ul>`
            : ""
        }
      </div>
    </div>
  `;
}

function renderMessages(messages) {
  els.messagesContainer.innerHTML = "";
  // Skip duplicating the very first assistant TL;DR if brief card is already shown cleanly,
  // or show follow-up turns after the opening prompt.
  const followUps = messages.length > 2 ? messages.slice(2) : [];
  for (const m of followUps) {
    if (m.role === "user") {
      appendUserBubble(m.content);
    } else {
      appendAssistantBubble(m.content, m.citations || [], false);
    }
  }
}

function appendUserBubble(text) {
  const row = document.createElement("div");
  row.className = "msg-row user";
  const bubble = document.createElement("div");
  bubble.className = "msg-bubble";
  bubble.textContent = text;
  row.appendChild(bubble);
  els.messagesContainer.appendChild(row);
  els.chatCanvas.scrollTop = els.chatCanvas.scrollHeight;
}

function appendAssistantBubble(text, citations = [], blocked = false) {
  const row = document.createElement("div");
  row.className = `msg-row assistant ${blocked ? "blocked" : ""}`;
  const bubble = document.createElement("div");
  bubble.className = "msg-bubble";
  bubble.innerHTML = renderMarkdownSafe(text);
  row.appendChild(bubble);

  if (citations && citations.length) {
    const citWrap = document.createElement("div");
    citWrap.className = "msg-citations";
    for (const c of citations.slice(0, 6)) {
      const href = safeUrl(c.url);
      const label = `${c.outlet}${c.platform === "reddit" ? " (Reddit)" : ""}`;
      if (href) {
        const a = document.createElement("a");
        a.className = "citation-tag";
        a.href = href;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = label;
        citWrap.appendChild(a);
      } else {
        const span = document.createElement("span");
        span.className = "citation-tag";
        span.textContent = label;
        citWrap.appendChild(span);
      }
    }
    row.appendChild(citWrap);
  }

  els.messagesContainer.appendChild(row);
  els.chatCanvas.scrollTop = els.chatCanvas.scrollHeight;
}

function renderSuggestedQuestions(questions) {
  if (!questions || !questions.length) {
    els.suggestedQuestions.hidden = true;
    els.suggestedQuestions.innerHTML = "";
    return;
  }
  els.suggestedQuestions.innerHTML = "";
  for (const q of questions.slice(0, 4)) {
    const btn = document.createElement("button");
    btn.className = "chip-btn";
    btn.type = "button";
    btn.textContent = q;
    btn.addEventListener("click", () => {
      if (state.busy) return;
      sendFollowUpQuestion(q);
    });
    els.suggestedQuestions.appendChild(btn);
  }
  els.suggestedQuestions.hidden = false;
}

async function investigateTopic(rawInput, forceRefetch = false) {
  setBusy(
    true,
    "Searching News Platforms & Reddit...",
    "Extracting neutral query → Fetching articles & Reddit threads → Auditing bias → Generating unbiased brief"
  );
  try {
    const res = await fetch("/api/investigate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user_input: rawInput,
        include_reddit: els.includeRedditCheckbox.checked,
        force_refetch: forceRefetch,
      }),
    });

    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Investigation failed");
    }

    if (data.status === "blocked" || data.status === "assistant_reply") {
      els.welcomeView.hidden = true;
      els.topicStream.hidden = false;
      appendUserBubble(rawInput);
      appendAssistantBubble(data.message || "Unable to process request.", [], data.status === "blocked");
      return;
    }

    activateTopicView(data);
    await loadTopics();
  } catch (err) {
    els.welcomeView.hidden = true;
    els.topicStream.hidden = false;
    appendAssistantBubble(`Could not complete investigation: ${err.message}`, [], true);
  } finally {
    setBusy(false);
  }
}

async function sendFollowUpQuestion(question) {
  if (!state.activeTopicId) return;
  appendUserBubble(question);
  setBusy(true, "Searching stored articles & Reddit threads...", "Generating a strictly neutral, cited answer");

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        topic_id: state.activeTopicId,
        question,
      }),
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Chat request failed");
    }
    appendAssistantBubble(data.answer, data.citations || [], Boolean(data.blocked));
    await loadTopics();
  } catch (err) {
    appendAssistantBubble(`Error: ${err.message}`, [], true);
  } finally {
    setBusy(false);
  }
}

// Event Wiring
els.mobileMenuBtn.addEventListener("click", () => {
  els.sidebar.classList.toggle("open");
});

els.newTopicBtn.addEventListener("click", () => {
  resetToWelcome();
  els.sidebar.classList.remove("open");
  els.userInput.focus();
});

els.starterChips.querySelectorAll(".chip-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    if (state.busy) return;
    const prompt = btn.dataset.prompt;
    if (prompt) investigateTopic(prompt, false);
  });
});

els.compareBtn.addEventListener("click", async () => {
  if (!state.activeTopicId || state.busy) return;
  setBusy(true, "Comparing positive vs. critical framing...", "Extracting arguments across sources");
  try {
    const res = await fetch(`/api/topics/${encodeURIComponent(state.activeTopicId)}/compare`, {
      method: "POST",
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Comparison failed");
    renderCompareCard(data);
  } catch (err) {
    appendAssistantBubble(`Compare error: ${err.message}`, [], true);
  } finally {
    setBusy(false);
  }
});

els.refreshBtn.addEventListener("click", () => {
  if (!state.activeTopic || state.busy) return;
  investigateTopic(state.activeTopic.user_input || state.activeTopic.query, true);
});

els.userInput.addEventListener("keydown", (ev) => {
  if (ev.key === "Enter" && !ev.shiftKey) {
    ev.preventDefault();
    els.chatForm.requestSubmit();
  }
});

els.chatForm.addEventListener("submit", (ev) => {
  ev.preventDefault();
  if (state.busy) return;
  const text = els.userInput.value.trim();
  if (!text) return;
  els.userInput.value = "";

  if (!state.activeTopicId) {
    investigateTopic(text, false);
  } else {
    sendFollowUpQuestion(text);
  }
});

// Boot
loadHealth();
loadTopics();
