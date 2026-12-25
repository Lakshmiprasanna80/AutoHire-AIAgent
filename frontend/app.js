let allJobsCache = [];
let allChannelsCache = [];
let currentFilter = "shortlisted";

function esc(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function showToast(msg, isError = false) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = isError ? "toast error" : "toast";
  setTimeout(() => el.classList.add("hidden"), 4500);
}

function getApiKey() {
  return localStorage.getItem("aiautohire_api_key") || "";
}

async function apiFetch(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  const apiKey = getApiKey();
  if (apiKey) headers["X-API-Key"] = apiKey;

  const resp = await fetch(path, { ...options, headers });
  if (resp.status === 401) {
    showToast("API Key required. Enter your API_SECRET_KEY in Settings.", true);
    throw new Error("Unauthorized (401)");
  }
  if (!resp.ok) {
    const text = await resp.text();
    throw new Error(`${resp.status}: ${text}`);
  }
  return resp.json();
}

function relativeTime(isoStr) {
  if (!isoStr) return "just now";
  const diffSec = Math.max(1, Math.floor((Date.now() - new Date(isoStr).getTime()) / 1000));
  if (diffSec < 60) return `${diffSec}s ago`;
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m ago`;
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}h ago`;
  return `${Math.floor(diffSec / 86400)}d ago`;
}

function scoreColorClass(score) {
  if (score >= 75) return "";
  if (score >= 60) return "amber";
  return "red";
}

function switchTab(tabName) {
  document.querySelectorAll(".nav-item").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-panel").forEach((p) => {
    p.classList.toggle("active", p.id === `tab-${tabName}`);
  });
}

function renderWeeklyChart(jobs) {
  const days = [];
  const counts = {};
  for (let i = 6; i >= 0; i--) {
    const d = new Date();
    d.setDate(d.getDate() - i);
    const key = d.toISOString().slice(0, 10);
    const label = d.toLocaleDateString("en-US", { weekday: "short" });
    days.push({ key, label });
    counts[key] = 0;
  }

  let total7 = 0;
  for (const job of jobs) {
    if (!job.collected_at) continue;
    const key = new Date(job.collected_at).toISOString().slice(0, 10);
    if (key in counts) {
      counts[key] += 1;
      total7 += 1;
    }
  }

  const maxVal = Math.max(1, ...Object.values(counts));
  document.getElementById("chartTotalBadge").textContent = `${total7} total`;
  document.getElementById("weeklyChart").innerHTML = days
    .map((d) => {
      const c = counts[d.key];
      const pct = c > 0 ? Math.max(12, Math.round((c / maxVal) * 100)) : 4;
      return `
        <div class="bar-col">
          <span class="bar-count">${c}</span>
          <div class="bar-track">
            <div class="bar-fill" style="height:${pct}%"></div>
          </div>
          <span class="bar-day">${d.label}</span>
        </div>
      `;
    })
    .join("");
}

function renderTopMatches(jobs) {
  const shortlisted = jobs.filter((j) => j.is_shortlisted && !j.is_duplicate).slice(0, 4);
  const el = document.getElementById("topMatchesList");
  if (!shortlisted.length) {
    el.innerHTML = `<p class="sub">No shortlisted matches yet. Upload your resume and run the Telegram worker.</p>`;
    return;
  }
  el.innerHTML = shortlisted
    .map((j) => {
      const cls = scoreColorClass(j.match_score);
      return `
      <div class="mini-match">
        <div class="mini-left">
          <div class="score-square ${cls}">
            <strong>${Math.round(j.match_score)}</strong>
            <span>match</span>
          </div>
          <div>
            <div style="font-weight:600;font-size:14px;">${esc(j.job_title)}</div>
            <div class="sub">${esc(j.company_name)} &bull; ${esc(j.location)}</div>
          </div>
        </div>
        <div style="text-align:right;">
          <div class="${j.link_verified ? "badge-emerald" : "badge-pill badge-amber"}">${j.link_verified ? "Verified" : "Unverified"}</div>
          <div class="act-meta">${relativeTime(j.collected_at)}</div>
        </div>
      </div>`;
    })
    .join("");
}

function renderActivity(jobs, reports) {
  const events = [];
  for (const j of jobs.slice(0, 12)) {
    if (j.is_duplicate) {
      events.push({
        type: "info",
        icon: "&#8644;",
        text: `Duplicate skipped: ${j.company_name} — ${j.job_title}`,
        meta: `${relativeTime(j.collected_at)} · ${j.source_channel_name || "Telegram"}`,
        ts: new Date(j.collected_at || 0).getTime(),
      });
    } else if (j.is_shortlisted) {
      events.push({
        type: "ok",
        icon: "&#10003;",
        text: `${j.company_name} — ${j.job_title} (${Math.round(j.match_score)}%)`,
        meta: `${relativeTime(j.collected_at)} · ${j.source_channel_name || "Telegram"}`,
        ts: new Date(j.collected_at || 0).getTime(),
      });
    } else {
      events.push({
        type: "err",
        icon: "&#10005;",
        text: `Rejected: ${j.company_name} — ${j.job_title} (${j.eligibility_status})`,
        meta: `${relativeTime(j.collected_at)} · ${j.source_channel_name || "Telegram"}`,
        ts: new Date(j.collected_at || 0).getTime(),
      });
    }
  }
  for (const r of reports.slice(0, 5)) {
    events.push({
      type: r.email_status === "failed" ? "err" : "info",
      icon: "&#9993;",
      text: `Daily report (${r.report_date}): ${r.total_shortlisted} jobs (${r.email_status})`,
      meta: relativeTime(r.created_at),
      ts: new Date(r.created_at || 0).getTime(),
    });
  }
  events.sort((a, b) => b.ts - a.ts);

  const html = events.length
    ? events
        .slice(0, 12)
        .map(
          (ev) => `
        <div class="activity-item">
          <span class="act-dot ${ev.type}">${ev.icon}</span>
          <div>
            <div>${esc(ev.text)}</div>
            <div class="act-meta">${esc(ev.meta)}</div>
          </div>
        </div>`
        )
        .join("")
    : `<p class="sub">No agent activity recorded yet.</p>`;

  document.getElementById("agentActivityList").innerHTML = html;
  document.getElementById("processingLogList").innerHTML = html;
}

function renderResumeProfile(profile) {
  const card = document.getElementById("resumeProfileCard");
  if (!profile) {
    card.classList.add("hidden");
    return;
  }
  card.classList.remove("hidden");
  document.getElementById("profileExpBadge").textContent =
    profile.total_experience_years <= 1
      ? `Fresher (${profile.total_experience_years} yrs)`
      : `${profile.total_experience_years} yrs`;

  const skillsHtml = (profile.skills || [])
    .map((s) => `<span class="chip emerald">${esc(s)}</span>`)
    .join("");
  const eduHtml = (profile.education || []).map((e) => `<li>${esc(e)}</li>`).join("");
  const projHtml = (profile.projects || []).map((p) => `<li>${esc(p)}</li>`).join("");

  document.getElementById("resumeProfileBody").innerHTML = `
    <div class="info-3">
      <div class="info-box"><span>Candidate</span><strong>${esc(profile.full_name)}</strong></div>
      <div class="info-box"><span>Email</span><strong>${esc(profile.email || "Not detected")}</strong></div>
      <div class="info-box"><span>Graduation Year</span><strong>${profile.graduation_year || "Not detected"}</strong></div>
    </div>
    <div style="margin-top:8px;">
      <span class="sub">Extracted Technical Skills (${(profile.skills || []).length})</span>
      <div class="skills-grid">${skillsHtml || '<span class="sub">None detected</span>'}</div>
    </div>
    ${eduHtml ? `<div style="margin-top:14px;"><span class="sub">Education</span><ul style="margin:6px 0 0 18px;font-size:13px;color:#cbd5e1;">${eduHtml}</ul></div>` : ""}
    ${projHtml ? `<div style="margin-top:14px;"><span class="sub">Projects</span><ul style="margin:6px 0 0 18px;font-size:13px;color:#cbd5e1;">${projHtml}</ul></div>` : ""}
  `;
}

function renderChannels(channels) {
  const query = document.getElementById("channelSearch").value.trim().toLowerCase();
  const filtered = channels.filter(
    (c) =>
      c.title.toLowerCase().includes(query) ||
      (c.username || "").toLowerCase().includes(query)
  );
  const activeCount = channels.filter((c) => c.is_monitored).length;
  document.getElementById("channelsSubtitle").textContent = `${activeCount} of ${channels.length} joined channels are being monitored`;

  const grid = document.getElementById("channelsGrid");
  if (!filtered.length) {
    grid.innerHTML = `<div class="card"><p class="sub">No Telegram channels reported yet. Start <code>python worker/telegram_worker.py</code> to sync your joined IT channels.</p></div>`;
    return;
  }

  grid.innerHTML = filtered
    .map(
      (c) => `
    <div class="channel-card">
      <div>
        <div class="channel-title">${esc(c.title)}</div>
        <div class="channel-handle">${c.username ? "@" + esc(c.username) : "Private / ID " + esc(c.channel_id)}</div>
      </div>
      <div class="skills-grid">
        <span class="chip">${c.messages_collected} msgs</span>
      </div>
      <div class="channel-foot">
        <span>${c.last_message_at ? relativeTime(c.last_message_at) : "Idle"}</span>
        <label class="monitor-toggle">
          <span>Monitor</span>
          <input type="checkbox" ${c.is_monitored ? "checked" : ""} data-channel-id="${esc(c.channel_id)}" class="ch-toggle-input" />
        </label>
      </div>
    </div>`
    )
    .join("");

  document.querySelectorAll(".ch-toggle-input").forEach((inp) => {
    inp.addEventListener("change", async (e) => {
      const cid = e.target.dataset.channelId;
      try {
        await apiFetch(`/api/telegram/channels/${encodeURIComponent(cid)}/toggle`, { method: "PATCH" });
        await loadAll();
      } catch (err) {
        showToast(`Failed to toggle channel: ${err.message}`, true);
      }
    });
  });
}

function renderJobMatches(jobs) {
  let list = jobs.filter((j) => !j.is_duplicate);
  if (currentFilter === "shortlisted") list = list.filter((j) => j.is_shortlisted);
  else if (currentFilter === "eligible") list = list.filter((j) => j.is_fresher_eligible);
  else if (currentFilter === "rejected") list = list.filter((j) => !j.is_shortlisted);

  const container = document.getElementById("jobMatchesList");
  if (!list.length) {
    container.innerHTML = `<div class="card"><p class="sub">No jobs in this filter yet.</p></div>`;
    return;
  }

  container.innerHTML = list
    .map((j) => {
      const cls = scoreColorClass(j.match_score);
      const skills = (j.required_skills || []).slice(0, 8).map((s) => `<span class="chip">${esc(s)}</span>`).join("");
      const eligBadge = j.is_fresher_eligible
        ? `<span class="badge-pill badge-emerald">&#10003; Eligible</span>`
        : `<span class="badge-pill badge-red">&#10005; Ineligible</span>`;
      const linkBadge = j.link_verified
        ? `<span class="badge-pill badge-blue">&#128737; Official link verified</span>`
        : `<span class="badge-pill badge-amber">&#128279; Link unverified</span>`;
      const applyBtn =
        j.link_verified && j.official_apply_url
          ? `<a class="btn btn-emerald" href="${esc(j.official_apply_url)}" target="_blank" rel="noopener noreferrer">Apply on company site &#8599;</a>`
          : `<span class="badge-pill badge-amber">Official apply link withheld (unverified)</span>`;

      const whyClass = j.is_shortlisted ? "why-box" : "why-box rejected";
      const whyTitle = j.is_shortlisted ? "Why this matches" : "Rejection reason";
      const whyText = j.is_shortlisted ? j.match_reason : (j.rejection_reason || j.match_reason);

      return `
      <div class="job-match-card">
        <div class="job-score-col">
          <div class="score-square ${cls}" style="width:60px;height:60px;">
            <strong style="font-size:20px;">${Math.round(j.match_score)}</strong>
            <span>match</span>
          </div>
          <div class="progress-bar"><div class="progress-fill ${cls}" style="width:${Math.min(100, Math.round(j.match_score))}%"></div></div>
          <div class="act-meta">${relativeTime(j.collected_at)} &bull; via ${esc(j.source_channel_name || "Telegram")}</div>
        </div>

        <div class="job-main-col">
          <div class="job-top-row">
            <div>
              <div class="job-title-lg">${esc(j.job_title)}</div>
              <div class="sub">${esc(j.company_name)} &bull; ${esc(j.location)}</div>
            </div>
            <div class="job-badges">${eligBadge}${linkBadge}</div>
          </div>

          <p class="job-desc">${esc((j.job_description || j.source_message_text || "").slice(0, 220))}</p>
          <div class="skills-grid" style="margin-bottom:10px;">${skills}</div>

          <div class="info-3">
            <div class="info-box"><span>Experience required</span><strong>${esc(j.experience_text || "Not specified")}</strong></div>
            <div class="info-box"><span>Qualifications</span><strong>${esc(j.education_requirements || "Not specified")}</strong></div>
            <div class="info-box"><span>Eligibility check</span><strong>${esc(j.eligibility_status)}</strong></div>
          </div>

          <div class="${whyClass}">
            <strong>${whyTitle}</strong>
            <p>${esc(whyText)}</p>
          </div>

          <div class="job-actions">
            ${applyBtn}
            <button class="link-btn view-raw-btn" data-id="${j.id}" style="color:#94a3b8;">View original Telegram message</button>
          </div>
        </div>
      </div>`;
    })
    .join("");

  document.querySelectorAll(".view-raw-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const job = allJobsCache.find((x) => x.id === Number(btn.dataset.id));
      if (!job) return;
      document.getElementById("modalTitle").textContent = `${job.company_name} — ${job.job_title}`;
      document.getElementById("modalBody").textContent = job.source_message_text || job.job_description || "No raw message saved.";
      document.getElementById("msgModal").classList.remove("hidden");
    });
  });
}

function renderReports(reports) {
  const totalSent = reports.length;
  const totalDelivered = reports.reduce((acc, r) => acc + (r.total_shortlisted || 0), 0);
  document.getElementById("reportsSubtitle").textContent = `${totalSent} daily reports sent, ${totalDelivered} jobs delivered so far`;

  const el = document.getElementById("reportHistoryList");
  if (!reports.length) {
    el.innerHTML = `<p class="sub">No daily reports sent yet. Click "Send Digest Now" to test.</p>`;
    return;
  }
  el.innerHTML = reports
    .map(
      (r) => `
    <div class="mini-match">
      <div>
        <div style="font-weight:600;font-size:14px;">${esc(r.report_date)}</div>
        <div class="sub">${r.total_shortlisted} matching jobs &bull; ${esc(r.recipient_email || "console")}</div>
      </div>
      <span class="badge-pill ${r.email_status === "failed" ? "badge-red" : "badge-emerald"}">${esc(r.email_status)}</span>
    </div>`
    )
    .join("");
}

async function loadAll() {
  try {
    const [stats, jobs, profile, channels, reports, settings] = await Promise.all([
      apiFetch("/api/dashboard/stats"),
      apiFetch("/api/jobs?include_duplicates=true&limit=200"),
      apiFetch("/api/resume/profile"),
      apiFetch("/api/telegram/channels"),
      apiFetch("/api/reports?limit=30"),
      apiFetch("/api/settings"),
    ]);

    allJobsCache = jobs;
    allChannelsCache = channels;

    // Sidebar Telegram pill
    const tgPill = document.getElementById("tgStatusPill");
    const tgText = document.getElementById("tgStatusText");
    tgPill.className = stats.telegram_connected ? "tg-pill online" : "tg-pill offline";
    tgText.textContent = stats.telegram_connected ? "Telegram connected" : "Telegram disconnected";

    // Dashboard KPIs
    document.getElementById("kpiCollected").textContent = stats.total_jobs_collected;
    document.getElementById("kpiShortlisted").textContent = stats.shortlisted_jobs;
    document.getElementById("kpiVerified").textContent = stats.verified_official_links;
    document.getElementById("kpiChannels").textContent = stats.monitored_channels;

    renderWeeklyChart(jobs);
    renderTopMatches(jobs);
    renderActivity(jobs, reports);
    renderResumeProfile(profile);
    renderChannels(channels);
    renderJobMatches(jobs);
    renderReports(reports);

    // Settings
    document.getElementById("setAgentActive").checked = Boolean(settings.daily_email_enabled);
    document.getElementById("setEmail").value = settings.recipient_email || "";
    const hh = String(settings.daily_email_hour ?? 20).padStart(2, "0");
    const mm = String(settings.daily_email_minute ?? 0).padStart(2, "0");
    document.getElementById("setDeliveryTime").value = `${hh}:${mm}`;
    document.getElementById("setMinScore").value = settings.min_match_score ?? 60;
    document.getElementById("sliderScoreVal").textContent = settings.min_match_score ?? 60;
    document.getElementById("minScoreLabel").textContent = settings.min_match_score ?? 60;
    document.getElementById("setMaxExp").value = settings.max_required_experience_years ?? 1;
    document.getElementById("setRequireVerified").checked = Boolean(settings.require_verified_official_link);
    document.getElementById("setApiKey").value = getApiKey();
  } catch (err) {
    console.error(err);
  }
}

// Event wiring
document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

document.getElementById("viewAllMatchesBtn").addEventListener("click", () => switchTab("matches"));
document.getElementById("refreshAllBtn").addEventListener("click", loadAll);

document.querySelectorAll(".filter-pill").forEach((pill) => {
  pill.addEventListener("click", () => {
    document.querySelectorAll(".filter-pill").forEach((p) => p.classList.remove("active"));
    pill.classList.add("active");
    currentFilter = pill.dataset.filter;
    renderJobMatches(allJobsCache);
  });
});

document.getElementById("channelSearch").addEventListener("input", () => renderChannels(allChannelsCache));

document.getElementById("choosePdfBtn").addEventListener("click", () => {
  document.getElementById("resumeInput").click();
});

document.getElementById("resumeInput").addEventListener("change", async (e) => {
  if (!e.target.files.length) return;
  const formData = new FormData();
  formData.append("file", e.target.files[0]);
  try {
    const profile = await apiFetch("/api/resume/upload", { method: "POST", body: formData });
    showToast(`Resume parsed! Extracted ${(profile.skills || []).length} skills.`);
    await loadAll();
  } catch (err) {
    showToast(`Resume upload failed: ${err.message}`, true);
  }
});

document.getElementById("sendReportNowBtn").addEventListener("click", async () => {
  try {
    const res = await apiFetch("/api/reports/send-now?hours_back=24", { method: "POST" });
    showToast(`Daily report sent (${res.total_shortlisted} jobs, status: ${res.email_status}).`);
    await loadAll();
  } catch (err) {
    showToast(`Failed to send digest: ${err.message}`, true);
  }
});

document.getElementById("setMinScore").addEventListener("input", (e) => {
  document.getElementById("sliderScoreVal").textContent = e.target.value;
});

document.getElementById("saveSettingsBtn").addEventListener("click", async () => {
  const apiKey = document.getElementById("setApiKey").value.trim();
  localStorage.setItem("aiautohire_api_key", apiKey);

  const [hh, mm] = (document.getElementById("setDeliveryTime").value || "20:00").split(":");
  const payload = {
    daily_email_enabled: document.getElementById("setAgentActive").checked,
    recipient_email: document.getElementById("setEmail").value.trim(),
    daily_email_hour: Number(hh),
    daily_email_minute: Number(mm),
    min_match_score: Number(document.getElementById("setMinScore").value),
    max_required_experience_years: Number(document.getElementById("setMaxExp").value),
    require_verified_official_link: document.getElementById("setRequireVerified").checked,
  };

  try {
    await apiFetch("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    showToast("Settings saved successfully.");
    await loadAll();
  } catch (err) {
    showToast(`Failed to save settings: ${err.message}`, true);
  }
});

document.getElementById("closeModalBtn").addEventListener("click", () => {
  document.getElementById("msgModal").classList.add("hidden");
});

loadAll();
