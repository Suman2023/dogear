/* Shared helpers for the popup, options page, and background script.
 *
 * Loaded as a plain script (not a module) so the same file works in the
 * background event page and in the extension's HTML pages.
 */

globalThis.Dogear = (() => {
  const api = globalThis.browser || globalThis.chrome;

  const DEFAULTS = {
    serverUrl: "",
    defaultTags: "",
    autoSync: true,
    syncDeletes: false,
    closeAfterSave: true,
    lastSyncAt: null,
  };

  async function getSettings() {
    const stored = await api.storage.local.get(DEFAULTS);

    return { ...DEFAULTS, ...stored };
  }

  async function setSettings(values) {
    await api.storage.local.set(values);
  }

  function normaliseServerUrl(value) {
    const trimmed = String(value || "").trim().replace(/\/+$/, "");

    if (!trimmed) return "";

    return /^https?:\/\//i.test(trimmed) ? trimmed : `http://${trimmed}`;
  }

  function originPattern(serverUrl) {
    const parsed = new URL(serverUrl);

    return `${parsed.protocol}//${parsed.host}/*`;
  }

  async function hasServerPermission(serverUrl) {
    try {
      return await api.permissions.contains({
        origins: [originPattern(serverUrl)],
      });
    } catch {
      return false;
    }
  }

  /* Any request to the configured server. Throws with a readable message. */
  async function request(path, options = {}) {
    const { serverUrl } = await getSettings();

    if (!serverUrl) {
      const error = new Error("No server configured yet.");
      error.code = "no-server";
      throw error;
    }

    let response;

    try {
      response = await fetch(`${serverUrl}${path}`, {
        ...options,
        headers: options.body
          ? { "Content-Type": "application/json", ...options.headers }
          : options.headers,
      });
    } catch (cause) {
      const error = new Error(
        "Could not reach the server. Check that it is running and that " +
          "the address in settings is correct."
      );
      error.code = "unreachable";
      error.cause = cause;
      throw error;
    }

    if (!response.ok) {
      let detail = `Server returned HTTP ${response.status}`;

      try {
        const data = await response.json();

        if (data?.detail) detail = data.detail;
      } catch {
        /* no JSON body */
      }

      const error = new Error(detail);
      error.status = response.status;
      throw error;
    }

    if (response.status === 204) return null;

    const text = await response.text();

    return text ? JSON.parse(text) : null;
  }

  const save = (payload) =>
    request("/api/bookmarks", {
      method: "POST",
      body: JSON.stringify(payload),
    });

  const update = (id, payload) =>
    request(`/api/bookmarks/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });

  const remove = (id) =>
    request(`/api/bookmarks/${id}`, { method: "DELETE" });

  const lookup = (url) =>
    request(`/api/bookmarks/lookup?url=${encodeURIComponent(url)}`);

  const tags = () => request("/api/tags");

  const health = () => request("/health");

  const importMany = (items, fetchMetadata) =>
    request("/api/import", {
      method: "POST",
      body: JSON.stringify({
        content: JSON.stringify(items),
        fetch: Boolean(fetchMetadata),
      }),
    });

  const PLATFORM_NAMES = {
    android: "Android",
    cros: "ChromeOS",
    linux: "Linux",
    mac: "macOS",
    openbsd: "OpenBSD",
    win: "Windows",
  };

  let sourceCache = null;

  /* Which browser and device this save came from.
   *
   * getBrowserInfo() reports the real product name, so Firefox forks such
   * as Zen or LibreWolf identify themselves rather than all claiming to be
   * Firefox. It is Firefox-only, hence the fallbacks. */
  async function describeSource() {
    if (sourceCache) return sourceCache;

    let browserName = "Firefox";
    let platform = null;

    try {
      const info = await api.runtime.getBrowserInfo();

      if (info?.name) browserName = info.name;
    } catch {
      /* not available; the default stands */
    }

    try {
      const info = await api.runtime.getPlatformInfo();

      platform = PLATFORM_NAMES[info?.os] || info?.os || null;
    } catch {
      /* leave it unknown */
    }

    // Firefox for Android reports os "android"; desktop builds never do,
    // so this is enough to tell the two apart.
    sourceCache = {
      source_browser: browserName,
      source_platform: platform,
    };

    return sourceCache;
  }

  function isSaveable(url) {
    return typeof url === "string" && /^https?:\/\//i.test(url);
  }

  function parseTags(value) {
    return String(value || "")
      .split(",")
      .map((item) => item.trim().toLowerCase())
      .filter(Boolean);
  }

  return {
    api,
    DEFAULTS,
    getSettings,
    setSettings,
    normaliseServerUrl,
    originPattern,
    hasServerPermission,
    request,
    save,
    update,
    remove,
    lookup,
    tags,
    health,
    importMany,
    isSaveable,
    parseTags,
    describeSource,
  };
})();
