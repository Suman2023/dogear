/* Dogear options page. */

const { api } = Dogear;

const form = document.getElementById("server-form");
const serverInput = document.getElementById("server-url");
const apiKeyInput = document.getElementById("api-key");
const serverStatus = document.getElementById("server-status");
const testButton = document.getElementById("test");
const defaultTags = document.getElementById("default-tags");
const closeAfterSave = document.getElementById("close-after-save");
const autoSync = document.getElementById("auto-sync");
const syncDeletes = document.getElementById("sync-deletes");
const pushButton = document.getElementById("push-all");
const pushSummary = document.getElementById("push-summary");
const pushProgress = document.getElementById("push-progress");
const pushFill = document.getElementById("push-fill");
const pushStatus = document.getElementById("push-status");

function setStatus(node, message, kind = "") {
  node.textContent = message;
  node.className = `status${kind ? ` is-${kind}` : ""}`;
}

const grantButton = document.getElementById("grant");
const permissionStatus = document.getElementById("permission-status");

/* Show whether Firefox has actually granted access to the configured
 * address. Without this the only symptom is a failed save, which reads
 * like the server is down. */
async function refreshPermissionState() {
  const serverUrl = Dogear.normaliseServerUrl(serverInput.value);

  if (!serverUrl) {
    permissionStatus.textContent = "";
    grantButton.hidden = true;
    return false;
  }

  let allowed = false;

  try {
    allowed = await Dogear.hasServerPermission(serverUrl);
  } catch {
    /* treated as not granted */
  }

  grantButton.hidden = allowed;

  if (allowed) {
    setStatus(permissionStatus, `Firefox allows access to ${serverUrl}`, "success");
  } else {
    setStatus(
      permissionStatus,
      `Firefox has not granted access to ${serverUrl} yet.`,
      "error"
    );
  }

  return allowed;
}

/* Must be the first thing a tap handler does — the user-gesture that
 * permits the prompt does not survive an await. */
grantButton.addEventListener("click", async () => {
  const serverUrl = Dogear.normaliseServerUrl(serverInput.value);

  if (!serverUrl) return;

  try {
    const granted = await api.permissions.request({
      origins: [Dogear.originPattern(serverUrl)],
    });

    if (!granted) {
      setStatus(permissionStatus, "Firefox declined the request.", "error");
    }
  } catch (error) {
    // Some Firefox for Android builds do not implement the prompt.
    setStatus(
      permissionStatus,
      "This Firefox could not show the permission prompt. Grant it by hand: " +
        "about:addons → Dogear → Permissions.",
      "error"
    );
    return;
  }

  await refreshPermissionState();
});

serverInput.addEventListener("change", refreshPermissionState);

async function load() {
  const settings = await Dogear.getSettings();

  serverInput.value = settings.serverUrl;
  apiKeyInput.value = settings.apiKey;
  defaultTags.value = settings.defaultTags;
  closeAfterSave.checked = settings.closeAfterSave;
  autoSync.checked = settings.autoSync;
  syncDeletes.checked = settings.syncDeletes;

  if (settings.lastSyncAt) {
    const when = new Date(settings.lastSyncAt).toLocaleString();
    pushSummary.dataset.lastSync = `Last pushed ${when}.`;
  }

  countBookmarks();
  refreshPermissionState();
}

async function countBookmarks() {
  try {
    const response = await api.runtime.sendMessage({ type: "countBookmarks" });

    if (response?.ok) {
      const last = pushSummary.dataset.lastSync;

      pushSummary.textContent =
        `${response.result.count} bookmarks in Firefox.` +
        (last ? ` ${last}` : "");
      return;
    }

    // Nothing to push on Android, where add-ons get no bookmarks API.
    pushSummary.textContent = response?.error || "";
    pushButton.disabled = true;
  } catch {
    pushSummary.textContent = "";
  }
}

/* Firefox only grants access to a host after an explicit request.
 *
 * request() has to be reached without awaiting anything first: the user
 * gesture that permits the prompt does not survive an intervening await,
 * so checking contains() beforehand would break the call on Firefox.
 * Requesting a permission that is already held simply resolves true
 * without showing a prompt, so the check buys nothing anyway.
 */
async function ensurePermission(serverUrl) {
  const granted = await api.permissions.request({
    origins: [Dogear.originPattern(serverUrl)],
  });

  if (!granted) {
    throw new Error(
      "Firefox did not grant access to that address, so saving would fail."
    );
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  setStatus(serverStatus, "");

  const serverUrl = Dogear.normaliseServerUrl(serverInput.value);

  if (!serverUrl) {
    setStatus(serverStatus, "Enter your server address.", "error");
    return;
  }

  try {
    // Validates the shape before we ask Firefox for permission.
    new URL(serverUrl);
  } catch {
    setStatus(serverStatus, "That does not look like a valid address.", "error");
    return;
  }

  try {
    await ensurePermission(serverUrl);
    await Dogear.setSettings({ serverUrl, apiKey: apiKeyInput.value.trim() });

    serverInput.value = serverUrl;

    const health = await Dogear.health();

    // health is public, so this is the call that actually proves the key
    // is right — a wrong or missing one throws before reaching setStatus.
    await Dogear.tags();

    setStatus(
      serverStatus,
      `Connected. ${health.bookmarks} bookmarks on the server.`,
      "success"
    );
  } catch (error) {
    setStatus(serverStatus, error.message, "error");
  }

  refreshPermissionState();
});

testButton.addEventListener("click", async () => {
  const serverUrl = Dogear.normaliseServerUrl(serverInput.value);

  if (!serverUrl) {
    setStatus(serverStatus, "Enter your server address first.", "error");
    return;
  }

  testButton.disabled = true;
  setStatus(serverStatus, "Testing…");

  try {
    await ensurePermission(serverUrl);

    // Test the address in the box, not whatever was saved before.
    const response = await fetch(`${serverUrl}/health`);

    if (!response.ok) throw new Error(`Server returned HTTP ${response.status}`);

    const health = await response.json();

    // Testing deliberately does not save, so say so — otherwise a green
    // message here reads as "done" and the address is never stored.
    setStatus(
      serverStatus,
      `Reached Dogear ${health.version}, ${health.bookmarks} bookmarks. ` +
        `Now press "Save and connect" to start using it.`,
      "success"
    );
  } catch (error) {
    setStatus(
      serverStatus,
      error.message.includes("NetworkError") ||
        error.message.includes("Failed to fetch")
        ? "Could not reach that address. Is the server running?"
        : error.message,
      "error"
    );
  } finally {
    testButton.disabled = false;
  }
});

for (const [node, key] of [
  [defaultTags, "defaultTags"],
  [closeAfterSave, "closeAfterSave"],
  [autoSync, "autoSync"],
  [syncDeletes, "syncDeletes"],
]) {
  node.addEventListener("change", async () => {
    const value = node.type === "checkbox" ? node.checked : node.value;

    await Dogear.setSettings({ [key]: value });
  });
}

pushButton.addEventListener("click", async () => {
  const { serverUrl } = await Dogear.getSettings();

  if (!serverUrl) {
    setStatus(serverStatus, "Connect a server first.", "error");
    return;
  }

  pushButton.disabled = true;
  pushProgress.hidden = false;
  pushFill.style.width = "0%";
  setStatus(pushStatus, "Collecting bookmarks…");

  try {
    const response = await api.runtime.sendMessage({ type: "pushAll" });

    if (!response?.ok) throw new Error(response?.error || "Push failed.");

    const { imported, skipped, total } = response.result;

    pushFill.style.width = "100%";
    setStatus(
      pushStatus,
      `Done. ${imported} added, ${skipped} already there, ${total} checked.`,
      "success"
    );

    countBookmarks();
  } catch (error) {
    setStatus(pushStatus, error.message, "error");
  } finally {
    pushButton.disabled = false;
  }
});

api.runtime.onMessage.addListener((message) => {
  if (message?.type !== "pushProgress") return;

  const { done, total, imported, skipped } = message.progress;
  const percent = total ? Math.round((done / total) * 100) : 0;

  pushFill.style.width = `${percent}%`;
  setStatus(
    pushStatus,
    `${done} of ${total} — ${imported} added, ${skipped} already there.`
  );
});

load();
