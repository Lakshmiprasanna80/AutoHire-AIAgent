const DEFAULT_API_URL = "http://localhost:8000";

chrome.runtime.onInstalled.addListener(() => {
  chrome.storage.sync.get(["apiUrl"], (data) => {
    if (!data.apiUrl) {
      chrome.storage.sync.set({ apiUrl: DEFAULT_API_URL, apiKey: "" });
    }
  });
  chrome.alarms.create("refreshBadge", { periodInMinutes: 15 });
  refreshBadgeCount();
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "refreshBadge") {
    refreshBadgeCount();
  }
});

async function refreshBadgeCount() {
  try {
    const { apiUrl = DEFAULT_API_URL, apiKey = "" } = await chrome.storage.sync.get(["apiUrl", "apiKey"]);
    const headers = {};
    if (apiKey) headers["X-API-Key"] = apiKey;
    const resp = await fetch(`${apiUrl.replace(/\/$/, "")}/api/dashboard/stats`, { headers });
    if (!resp.ok) {
      chrome.action.setBadgeText({ text: "!" });
      chrome.action.setBadgeBackgroundColor({ color: "#dc2626" });
      return;
    }
    const stats = await resp.json();
    const count = stats.shortlisted_today || 0;
    chrome.action.setBadgeText({ text: count > 0 ? String(count) : "" });
    chrome.action.setBadgeBackgroundColor({ color: "#16a34a" });
  } catch {
    chrome.action.setBadgeText({ text: "" });
  }
}
