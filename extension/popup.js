const DEFAULT_API_URL = "http://localhost:8000";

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
    throw new Error(`API error ${resp.status}`);
  }
  return resp.json();
}

async function loadStats() {
  const errBox = document.getElementById("errorBox");
  try {
    const stats = await apiFetch("/api/dashboard/stats");
    errBox.classList.add("hidden");
    document.getElementById("jobsToday").textContent = stats.jobs_today;
    document.getElementById("shortlistedToday").textContent = stats.shortlisted_today;
    document.getElementById("channelsCount").textContent = stats.monitored_channels;
    document.getElementById("verifiedCount").textContent = stats.verified_official_links;
    document.getElementById("resumeStatus").textContent = stats.has_active_resume ? "Active" : "Missing";

    const badge = document.getElementById("tgBadge");
    if (stats.telegram_connected) {
      badge.textContent = "Telegram Live";
      badge.className = "badge badge-on";
    } else {
      badge.textContent = "Offline";
      badge.className = "badge badge-off";
    }
  } catch (err) {
    errBox.textContent = `Cannot reach backend (${err.message}). Open dashboard to check API URL.`;
    errBox.classList.remove("hidden");
  }
}

document.getElementById("openDashboardBtn").addEventListener("click", () => {
  chrome.tabs.create({ url: chrome.runtime.getURL("dashboard.html") });
});

document.getElementById("sendDigestBtn").addEventListener("click", async () => {
  const btn = document.getElementById("sendDigestBtn");
  btn.disabled = true;
  btn.textContent = "Sending...";
  try {
    const res = await apiFetch("/api/reports/send-now?hours_back=24", { method: "POST" });
    btn.textContent = `Done (${res.email_status})`;
  } catch {
    btn.textContent = "Failed to send";
  } finally {
    setTimeout(() => {
      btn.disabled = false;
      btn.textContent = "Send Email Digest Now";
    }, 2500);
  }
});

loadStats();
