/* Shared helpers for the popup, options page, and background script.
 *
 * Loaded as a plain script (not a module) so the same file works in the
 * background event page and in the extension's HTML pages.
 */

globalThis.Dogear = (() => {
  const api = globalThis.browser || globalThis.chrome;

  const DEFAULTS = {
    serverUrl: "",
    apiKey: "",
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
    const { serverUrl, apiKey } = await getSettings();

    if (!serverUrl) {
      const error = new Error("No server configured yet.");
      error.code = "no-server";
      throw error;
    }

    const headers = {
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...(apiKey ? { Authorization: `Bearer ${apiKey}` } : {}),
      ...options.headers,
    };

    let response;

    try {
      response = await fetch(`${serverUrl}${path}`, { ...options, headers });
    } catch (cause) {
      // A blocked fetch and a dead server look identical from here, so ask
      // Firefox which it was. Telling someone to check their server when
      // the real problem is a missing permission sends them hunting in
      // entirely the wrong place.
      const allowed = await hasServerPermission(serverUrl);

      // Firefox reports what actually went wrong here — HTTPS-Only Mode
      // upgrading the request, DNS failure, connection refused. Hiding it
      // behind a generic message costs far more time than it saves.
      const detail = cause?.message ? ` (${cause.message})` : "";

      const error = new Error(
        allowed
          ? `Could not reach ${serverUrl}${detail}. If Firefox is set to ` +
            "HTTPS-Only Mode it will refuse a plain http:// address — add " +
            "an exception for this server, or turn it off."
          : `Firefox has not granted this extension access to ${serverUrl}. ` +
            "Open settings and press “Grant access”."
      );

      error.code = allowed ? "unreachable" : "no-permission";
      error.cause = cause;

      console.warn("Dogear: request to", serverUrl + path, "failed —", cause);

      throw error;
    }

    if (response.status === 401) {
      const error = new Error(
        apiKey
          ? "Dogear rejected this key. Check it in settings."
          : "This server needs an access key. Add it in settings."
      );
      error.code = "unauthorized";
      error.status = 401;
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
