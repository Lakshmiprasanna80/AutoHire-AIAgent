const DEFAULT_API_URL = "http://localhost:8000";

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function showToast(msg, isError = false) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = isError ? "toast error" : "toast";
  setTimeout(() => el.classList.add("hidden"), 4000);
}

async function getConfig() {
  const data = await chrome.storage.sync.get(["apiUrl", "apiKey"]);
  return {
    apiUrl: (data.apiUrl || DEFAULT_API_URL).replace(/\/$/, ""),
    apiKey: data.apiKey || "",
  };
}

async function apiFetch(path, options = {}) {
  const { apiUrl, apiKey } = await getConfig();
  const headers = { ...(options.headers || {}) };
  if (apiKey) headers["X-API-Key"] = apiKey;
  const resp = await fetch(`${apiUrl}${path}`, { ...options, headers });
  if (!resp.ok) {
    const errText = await resp.text();
    throw new Error(`${resp.status}: ${errText}`);
  }
  return resp.json();
}

function renderJobCard(job) {
  const skillsHtml = (job.matched_skills || [])
    .slice(0, 8)
    .map((s) => `<span class="chip match">${escapeHtml(s)}</span>`)
    .join("");
  const linkHtml =
    job.link_verified && job.official_apply_url
      ? `<a class="official-link" href="${escapeHtml(job.official_apply_url)}" target="_blank" rel="noopener noreferrer">Apply on Official Site &rarr;</a>`
      : `<span class="unverified-note">&#9888; Official link not verified (${escapeHtml(job.link_verification_status)})</span>`;

  return `
    <div class="job-card">
      <div class="job-card-head">
        <div>
          <div class="job-title">${escapeHtml(job.company_name)} &mdash; ${escapeHtml(job.job_title)}</div>
          <div class="job-meta">
            ${escapeHtml(job.location)} &bull; ${escapeHtml(job.experience_text)} &bull; Source: ${escapeHtml(job.source_channel_name || "Telegram")}
          </div>
        </div>
        <span class="score-pill">${Number(job.match_score || 0).toFixed(1)}% Match</span>
      </div>
      <div class="job-meta">${escapeHtml(job.match_reason)}</div>
      <div class="skills-wrap">${skillsHtml}</div>
      ${linkHtml}
    </div>
  `;
}

async function loadAllData() {
  const statusPill = document.getElementById("sidebarStatus");
  const cfg = await getConfig();
  document.getElementById("cfgApiUrl").value = cfg.apiUrl;
  document.getElementById("cfgApiKey").value = cfg.apiKey;

  try {
    const [stats, shortlisted, allJobs, profile, tgStatus, channels, reports, settings] = await Promise.all([
      apiFetch("/api/dashboard/stats"),
      apiFetch("/api/jobs?shortlisted_only=true&limit=50"),
      apiFetch("/api/jobs?include_duplicates=true&limit=150"),
      apiFetch("/api/resume/profile"),
      apiFetch("/api/telegram/status"),
      apiFetch("/api/telegram/channels"),
      apiFetch("/api/reports?limit=30"),
      apiFetch("/api/settings"),
    ]);

    statusPill.textContent = "Backend connected";
    statusPill.className = "status-pill online";

    // Overview metrics
    document.getElementById("ovTotal").textContent = stats.total_jobs_collected;
    document.getElementById("ovToday").textContent = stats.jobs_today;
    document.getElementById("ovShortlisted").textContent = stats.shortlisted_jobs;
    document.getElementById("ovShortlistedToday").textContent = stats.shortlisted_today;
    document.getElementById("ovDuplicates").textContent = stats.duplicates_removed;
    document.getElementById("ovVerified").textContent = stats.verified_official_links;
    document.getElementById("ovRejected").textContent = stats.rejected_jobs;
    document.getElementById("ovChannels").textContent = stats.monitored_channels;
    document.getElementById("ovTgText").textContent = stats.telegram_connected ? "Telegram live" : "Telegram offline";

    // Matches
    const matchHtml = shortlisted.length
      ? shortlisted.map(renderJobCard).join("")
      : `<p class="muted">No matching fresher jobs (&ge;60%) yet. Upload your resume and connect the Telegram worker.</p>`;
    document.getElementById("overviewMatchesList").innerHTML = shortlisted.slice(0, 5).map(renderJobCard).join("") || matchHtml;
    document.getElementById("matchesList").innerHTML = matchHtml;

    // All jobs table
    document.getElementById("allJobsTable").innerHTML = allJobs
      .map(
        (j) => `
      <tr>
        <td>${escapeHtml(j.company_name)}</td>
        <td>${escapeHtml(j.job_title)}</td>
        <td>${escapeHtml(j.source_channel_name)}</td>
        <td><strong>${Number(j.match_score || 0).toFixed(1)}%</strong></td>
        <td>${escapeHtml(j.experience_text)}</td>
        <td>${escapeHtml(j.eligibility_status)}</td>
        <td>${
          j.link_verified && j.official_apply_url
            ? `<a href="${escapeHtml(j.official_apply_url)}" target="_blank">Verified</a>`
            : escapeHtml(j.link_verification_status)
        }</td>
      </tr>`
      )
      .join("");

    // Resume profile
    if (profile) {
      document.getElementById("profileDetails").innerHTML = `
        <p><strong>Name:</strong> ${escapeHtml(profile.full_name)} &nbsp;|&nbsp; <strong>Email:</strong> ${escapeHtml(profile.email || "Not detected")}</p>
        <p><strong>Resume File:</strong> ${escapeHtml(profile.resume_filename)} &nbsp;|&nbsp; <strong>Experience:</strong> ${profile.total_experience_years} yrs &nbsp;|&nbsp; <strong>Graduation Year:</strong> ${profile.graduation_year || "N/A"}</p>
        <p style="margin-top:8px;"><strong>Extracted Skills (${(profile.skills || []).length}):</strong></p>
        <div class="skills-wrap">${(profile.skills || []).map((s) => `<span class="chip match">${escapeHtml(s)}</span>`).join("")}</div>
      `;
    } else {
      document.getElementById("profileDetails").innerHTML = `<p class="muted">No resume uploaded yet.</p>`;
    }

    // Telegram status & channels
    document.getElementById("telegramStatusBox").innerHTML = `
      <p><strong>Status:</strong> ${tgStatus.connected ? "Connected" : "Disconnected"} &nbsp;|&nbsp; <strong>Account:</strong> ${escapeHtml(tgStatus.account_name || "N/A")}</p>
      <p><strong>Channels Monitored:</strong> ${tgStatus.monitored_channels_count} &nbsp;|&nbsp; <strong>Note:</strong> ${escapeHtml(tgStatus.status_message)}</p>
    `;
    document.getElementById("channelsTable").innerHTML = channels.length
      ? channels
          .map(
            (c) => `
        <tr>
          <td>${escapeHtml(c.title)}</td>
          <td>${c.username ? "@" + escapeHtml(c.username) : "-"}</td>
          <td>${c.messages_collected}</td>
          <td>${c.is_monitored ? "Active" : "Paused"}</td>
        </tr>`
          )
          .join("")
      : `<tr><td colspan="4" class="muted">No channels reported yet by worker.</td></tr>`;

    // Reports
    document.getElementById("reportsTable").innerHTML = reports.length
      ? reports
          .map(
            (r) => `
        <tr>
          <td>${escapeHtml(r.report_date)}</td>
          <td>${r.total_collected}</td>
          <td>${r.total_duplicates}</td>
          <td>${r.total_rejected}</td>
          <td><strong>${r.total_shortlisted}</strong></td>
          <td>${r.total_verified_links}</td>
          <td>${escapeHtml(r.recipient_email || "-")}</td>
          <td>${escapeHtml(r.email_status)}</td>
        </tr>`
          )
          .join("")
      : `<tr><td colspan="8" class="muted">No reports sent yet.</td></tr>`;

    // Settings
    document.getElementById("setEmail").value = settings.recipient_email || "";
    document.getElementById("setMinScore").value = settings.min_match_score ?? 60;
    document.getElementById("setMaxExp").value = settings.max_required_experience_years ?? 1;
    document.getElementById("setTimezone").value = settings.timezone || "Asia/Kolkata";
    document.getElementById("setHour").value = settings.daily_email_hour ?? 20;
    document.getElementById("setMinute").value = settings.daily_email_minute ?? 0;
    document.getElementById("setEnabled").checked = Boolean(settings.daily_email_enabled);
    document.getElementById("setRequireVerified").checked = Boolean(settings.require_verified_official_link);
  } catch (err) {
    statusPill.textContent = "Backend disconnected";
    statusPill.className = "status-pill offline";
    showToast(`Could not reach backend: ${err.message}`, true);
  }
}

// Navigation tabs
document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".nav-item").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    const tab = btn.dataset.tab;
    document.getElementById(`tab-${tab}`).classList.add("active");
    document.getElementById("pageTitle").textContent = btn.textContent;
  });
});

document.getElementById("refreshBtn").addEventListener("click", loadAllData);

document.getElementById("triggerEmailBtn").addEventListener("click", async () => {
  try {
    const res = await apiFetch("/api/reports/send-now?hours_back=24", { method: "POST" });
    showToast(`Daily report generated (${res.total_shortlisted} shortlisted, status: ${res.email_status}).`);
    loadAllData();
  } catch (err) {
    showToast(`Failed to send digest: ${err.message}`, true);
  }
});

document.getElementById("uploadResumeBtn").addEventListener("click", async () => {
  const input = document.getElementById("resumeFile");
  if (!input.files.length) {
    showToast("Please select a PDF resume file first.", true);
    return;
  }
  const formData = new FormData();
  formData.append("file", input.files[0]);
  try {
    const profile = await apiFetch("/api/resume/upload", { method: "POST", body: formData });
    showToast(`Resume parsed! Found ${(profile.skills || []).length} skills.`);
    loadAllData();
  } catch (err) {
    showToast(`Upload failed: ${err.message}`, true);
  }
});

document.getElementById("saveConnBtn").addEventListener("click", async () => {
  const apiUrl = document.getElementById("cfgApiUrl").value.trim() || DEFAULT_API_URL;
  const apiKey = document.getElementById("cfgApiKey").value.trim();
  await chrome.storage.sync.set({ apiUrl, apiKey });
  showToast("Connection settings saved.");
  loadAllData();
});

document.getElementById("saveSettingsBtn").addEventListener("click", async () => {
  const payload = {
    recipient_email: document.getElementById("setEmail").value.trim(),
    min_match_score: Number(document.getElementById("setMinScore").value),
    max_required_experience_years: Number(document.getElementById("setMaxExp").value),
    timezone: document.getElementById("setTimezone").value.trim() || "Asia/Kolkata",
    daily_email_hour: Number(document.getElementById("setHour").value),
    daily_email_minute: Number(document.getElementById("setMinute").value),
    daily_email_enabled: document.getElementById("setEnabled").checked,
    require_verified_official_link: document.getElementById("setRequireVerified").checked,
  };
  try {
    await apiFetch("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    showToast("Schedule & matching settings updated.");
  } catch (err) {
    showToast(`Failed to save settings: ${err.message}`, true);
  }
});

loadAllData();
