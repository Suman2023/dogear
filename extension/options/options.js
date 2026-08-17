/* Dogear options page. */

const { api } = Dogear;

const form = document.getElementById("server-form");
const serverInput = document.getElementById("server-url");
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

async function load() {
  const settings = await Dogear.getSettings();

  serverInput.value = settings.serverUrl;
  defaultTags.value = settings.defaultTags;
  closeAfterSave.checked = settings.closeAfterSave;
  autoSync.checked = settings.autoSync;
  syncDeletes.checked = settings.syncDeletes;

  if (settings.lastSyncAt) {
    const when = new Date(settings.lastSyncAt).toLocaleString();
    pushSummary.dataset.lastSync = `Last pushed ${when}.`;
  }

  countBookmarks();
}

async function countBookmarks() {
  try {
    const response = await api.runtime.sendMessage({ type: "countBookmarks" });

    if (response?.ok) {
      const last = pushSummary.dataset.lastSync;

      pushSummary.textContent =
        `${response.result.count} bookmarks in Firefox.` +
        (last ? ` ${last}` : "");
    }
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
    await Dogear.setSettings({ serverUrl });

    serverInput.value = serverUrl;

    const health = await Dogear.health();

    setStatus(
      serverStatus,
      `Connected. ${health.bookmarks} bookmarks on the server.`,
      "success"
    );
  } catch (error) {
    setStatus(serverStatus, error.message, "error");
  }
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
