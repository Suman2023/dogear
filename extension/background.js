/* Dogear background event page.
 *
 * Responsibilities:
 *   - read page metadata out of the active tab (Open Graph, Twitter cards)
 *   - keep the toolbar icon showing whether the current page is already saved
 *   - context menu entries and the quick-save keyboard shortcut
 *   - mirror new Firefox bookmarks to the server
 *   - push the whole Firefox bookmark tree on demand
 */

const { api } = Dogear;

/* ------------------------------------------------------------------ */
/* Page metadata                                                      */
/* ------------------------------------------------------------------ */

/* Injected into the page. Must be fully self-contained: it is serialised
 * and re-parsed in the content context, so it cannot close over anything. */
function collectMetadata() {
  const meta = (selectors) => {
    for (const selector of selectors) {
      const node = document.querySelector(selector);
      const content = node?.content?.trim();

      if (content) return content;
    }

    return null;
  };

  const link = (selectors) => {
    for (const selector of selectors) {
      const node = document.querySelector(selector);

      if (node?.href) return node.href;
    }

    return null;
  };

  let preview =
    meta([
      'meta[property="og:image:secure_url"]',
      'meta[property="og:image:url"]',
      'meta[property="og:image"]',
      'meta[name="twitter:image"]',
      'meta[name="twitter:image:src"]',
      'meta[itemprop="image"]',
      'meta[name="thumbnail"]',
    ]) || link(['link[rel="image_src"]']);

  // Deliberately no "largest image on the page" fallback. It reliably
  // picks the wrong thing: on any page that lists articles it grabs some
  // unrelated thumbnail, which looks like a bug to anyone reading the
  // library later. If the page declares no preview, the server tries its
  // own conservative fallback, and failing that the card shows a
  // placeholder — an honest blank beats a confident wrong answer.

  const selection = String(window.getSelection() || "").trim();

  return {
    title:
      meta(['meta[property="og:title"]', 'meta[name="twitter:title"]']) ||
      document.title ||
      "",
    description: meta([
      'meta[property="og:description"]',
      'meta[name="description"]',
      'meta[name="twitter:description"]',
      'meta[itemprop="description"]',
    ]),
    site_name: meta([
      'meta[property="og:site_name"]',
      'meta[name="application-name"]',
    ]),
    preview_image_url: preview,
    favicon_url: link([
      'link[rel="apple-touch-icon"]',
      'link[rel="icon"]',
      'link[rel="shortcut icon"]',
    ]),
    canonical_url: link(['link[rel="canonical"]']),
    selection: selection ? selection.slice(0, 2000) : null,
  };
}

function absolute(value, base) {
  if (!value) return null;

  try {
    return new URL(value, base).href;
  } catch {
    return null;
  }
}

/* Reads the page, falling back to what the tab itself already tells us. */
async function readPage(tab) {
  const fallback = {
    title: tab.title || "",
    description: null,
    site_name: null,
    preview_image_url: null,
    favicon_url: tab.favIconUrl || null,
    canonical_url: null,
    selection: null,
  };

  if (!Dogear.isSaveable(tab.url)) return fallback;

  try {
    const results = await api.scripting.executeScript({
      target: { tabId: tab.id },
      func: collectMetadata,
    });

    const data = results?.[0]?.result;

    if (!data) return fallback;

    return {
      title: data.title || fallback.title,
      description: data.description,
      site_name: data.site_name,
      preview_image_url: absolute(data.preview_image_url, tab.url),
      favicon_url:
        absolute(data.favicon_url, tab.url) || fallback.favicon_url,
      canonical_url: absolute(data.canonical_url, tab.url),
      selection: data.selection,
    };
  } catch (error) {
    // Injection is blocked on about:, view-source:, addons.mozilla.org and
    // any page we lack permission for. The tab's own data still works.
    console.warn("Dogear: could not read the page —", error.message);
    return fallback;
  }
}

/* ------------------------------------------------------------------ */
/* Toolbar icon state                                                 */
/* ------------------------------------------------------------------ */

const ICONS = {
  plain: {
    16: "icons/icon-16.png",
    32: "icons/icon-32.png",
    48: "icons/icon-48.png",
  },
  saved: {
    16: "icons/icon-saved-16.png",
    32: "icons/icon-saved-32.png",
    48: "icons/icon-saved-48.png",
  },
};

const tabState = new Map();
const lookupTimers = new Map();

async function paintIcon(tabId, saved) {
  try {
    await api.action.setIcon({
      tabId,
      path: saved ? ICONS.saved : ICONS.plain,
    });
  } catch {
    /* per-tab icons are unsupported on some Android builds */
  }

  try {
    await api.action.setBadgeText({ tabId, text: saved ? "✓" : "" });

    if (saved) {
      await api.action.setBadgeBackgroundColor({ tabId, color: "#b4530a" });
      await api.action.setBadgeTextColor?.({ tabId, color: "#ffffff" });
    }
  } catch {
    /* badges are optional */
  }

  try {
    await api.action.setTitle({
      tabId,
      title: saved ? "Already in Dogear" : "Save to Dogear",
    });
  } catch {
    /* ignore */
  }
}

async function refreshTabState(tabId, url, { force = false } = {}) {
  if (!Dogear.isSaveable(url)) {
    tabState.delete(tabId);
    await paintIcon(tabId, false);
    return;
  }

  const cached = tabState.get(tabId);

  if (!force && cached?.url === url) {
    await paintIcon(tabId, cached.saved);
    return;
  }

  const settings = await Dogear.getSettings();

  if (!settings.serverUrl) return;

  if (!(await Dogear.hasServerPermission(settings.serverUrl))) return;

  try {
    const found = await Dogear.lookup(url);
    const saved = Boolean(found);

    tabState.set(tabId, { url, saved, id: found?.id ?? null });
    await paintIcon(tabId, saved);
  } catch {
    // Server unreachable — leave the icon in its neutral state rather than
    // claiming the page is unsaved.
    tabState.delete(tabId);
  }
}

function scheduleRefresh(tabId, url) {
  clearTimeout(lookupTimers.get(tabId));

  lookupTimers.set(
    tabId,
    setTimeout(() => {
      lookupTimers.delete(tabId);
      refreshTabState(tabId, url).catch(() => {});
    }, 350)
  );
}

api.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  if (changeInfo.url || changeInfo.status === "complete") {
    scheduleRefresh(tabId, changeInfo.url || tab.url);
  }
});

api.tabs.onActivated.addListener(async ({ tabId }) => {
  try {
    const tab = await api.tabs.get(tabId);
    scheduleRefresh(tabId, tab.url);
  } catch {
    /* tab vanished */
  }
});

api.tabs.onRemoved.addListener((tabId) => {
  tabState.delete(tabId);
  clearTimeout(lookupTimers.get(tabId));
  lookupTimers.delete(tabId);
});

/* ------------------------------------------------------------------ */
/* Saving                                                             */
/* ------------------------------------------------------------------ */

async function savePage(tab, extra = {}) {
  if (!Dogear.isSaveable(tab.url)) {
    throw new Error("Only ordinary http(s) pages can be saved.");
  }

  const settings = await Dogear.getSettings();
  const page = await readPage(tab);

  const payload = {
    url: page.canonical_url || tab.url,
    title: page.title || tab.title || "",
    description: page.description,
    site_name: page.site_name,
    preview_image_url: page.preview_image_url,
    favicon_url: page.favicon_url,
    tags: Dogear.parseTags(settings.defaultTags),
    ...(await Dogear.describeSource()),
    ...extra,
  };

  const bookmark = await Dogear.save(payload);

  tabState.set(tab.id, { url: tab.url, saved: true, id: bookmark.id });
  await paintIcon(tab.id, true);

  return bookmark;
}

async function activeTab() {
  const [tab] = await api.tabs.query({ active: true, currentWindow: true });

  return tab;
}

async function notify(title, message) {
  try {
    await api.notifications?.create({
      type: "basic",
      iconUrl: api.runtime.getURL("icons/icon-96.png"),
      title,
      message,
    });
  } catch {
    /* notifications permission not granted; silence is fine */
  }
}

api.commands?.onCommand.addListener(async (command) => {
  if (command !== "quick-save") return;

  try {
    const tab = await activeTab();
    const bookmark = await savePage(tab);

    await notify("Saved to Dogear", bookmark.title || bookmark.url);
  } catch (error) {
    await notify("Dogear could not save", error.message);
  }
});

/* ------------------------------------------------------------------ */
/* Context menus                                                      */
/* ------------------------------------------------------------------ */

const MENU_ITEMS = [
  { id: "save-page", title: "Save this page to Dogear", contexts: ["page"] },
  { id: "save-link", title: "Save link to Dogear", contexts: ["link"] },
  {
    id: "save-selection",
    title: "Save page with selection as a note",
    contexts: ["selection"],
  },
  { id: "open-library", title: "Open my Dogear library", contexts: ["action"] },
];

function buildMenus() {
  if (!api.contextMenus) return;

  try {
    api.contextMenus.removeAll(() => {
      for (const item of MENU_ITEMS) {
        try {
          api.contextMenus.create(item);
        } catch {
          /* some contexts are unavailable on Android */
        }
      }
    });
  } catch {
    /* menus API missing entirely (Firefox for Android) */
  }
}

api.runtime.onInstalled.addListener(buildMenus);
api.runtime.onStartup?.addListener(buildMenus);

api.contextMenus?.onClicked.addListener(async (info, tab) => {
  try {
    if (info.menuItemId === "open-library") {
      const { serverUrl } = await Dogear.getSettings();

      if (serverUrl) {
        await api.tabs.create({ url: serverUrl });
      } else {
        await api.runtime.openOptionsPage();
      }

      return;
    }

    if (info.menuItemId === "save-link" && info.linkUrl) {
      const settings = await Dogear.getSettings();

      await Dogear.save({
        url: info.linkUrl,
        title: info.linkText || "",
        tags: Dogear.parseTags(settings.defaultTags),
        ...(await Dogear.describeSource()),
        fetch: true,
      });

      await notify("Saved to Dogear", info.linkUrl);
      return;
    }

    if (info.menuItemId === "save-selection") {
      const bookmark = await savePage(tab, {
        notes: info.selectionText?.slice(0, 5000) || null,
      });

      await notify("Saved with note", bookmark.title);
      return;
    }

    const bookmark = await savePage(tab);
    await notify("Saved to Dogear", bookmark.title);
  } catch (error) {
    await notify("Dogear could not save", error.message);
  }
});

/* ------------------------------------------------------------------ */
/* Mirroring Firefox bookmarks                                        */
/* ------------------------------------------------------------------ */

async function folderTagFor(parentId) {
  if (!parentId) return [];

  try {
    const [parent] = await api.bookmarks.get(parentId);
    const name = (parent?.title || "").trim();

    const generic = [
      "bookmarks menu",
      "bookmarks toolbar",
      "other bookmarks",
      "mobile bookmarks",
      "bookmarks",
    ];

    if (!name || generic.includes(name.toLowerCase())) return [];

    return [name.toLowerCase()];
  } catch {
    return [];
  }
}

/* Firefox for Android grants no bookmarks API — the permission is dropped
 * from the manifest silently, leaving api.bookmarks undefined. Reaching
 * through it here would throw while the script is still loading and take
 * every listener below with it, including the message handler the popup
 * talks to. */
api.bookmarks?.onCreated.addListener(async (id, node) => {
  const settings = await Dogear.getSettings();

  if (!settings.autoSync || !settings.serverUrl) return;
  if (!Dogear.isSaveable(node.url)) return;

  try {
    const tags = [
      ...Dogear.parseTags(settings.defaultTags),
      ...(await folderTagFor(node.parentId)),
    ];

    await Dogear.save({
      url: node.url,
      title: node.title || "",
      tags,
      ...(await Dogear.describeSource()),
      fetch: false,
    });

    // The starred page is very likely the one in front of the user.
    const tab = await activeTab();

    if (tab && tab.url === node.url) {
      tabState.set(tab.id, { url: tab.url, saved: true, id: null });
      await paintIcon(tab.id, true);
    }
  } catch (error) {
    console.warn("Dogear: auto-sync failed —", error.message);
  }
});

api.bookmarks?.onRemoved.addListener(async (id, info) => {
  const settings = await Dogear.getSettings();

  if (!settings.syncDeletes || !settings.serverUrl) return;
  if (!Dogear.isSaveable(info.node?.url)) return;

  try {
    const found = await Dogear.lookup(info.node.url);

    if (found) await Dogear.remove(found.id);
  } catch (error) {
    console.warn("Dogear: delete sync failed —", error.message);
  }
});

/* Flatten the Firefox bookmark tree, using folder names as tags. */
function flattenTree(nodes, trail = [], collected = []) {
  const generic = new Set([
    "",
    "bookmarks menu",
    "bookmarks toolbar",
    "other bookmarks",
    "mobile bookmarks",
    "bookmarks",
  ]);

  for (const node of nodes) {
    if (node.url) {
      if (Dogear.isSaveable(node.url)) {
        collected.push({
          url: node.url,
          title: node.title || node.url,
          tags: trail,
          created_at: node.dateAdded
            ? new Date(node.dateAdded).toISOString()
            : null,
        });
      }

      continue;
    }

    const name = (node.title || "").trim().toLowerCase();
    const nextTrail = generic.has(name) ? trail : [...trail, name];

    if (node.children) flattenTree(node.children, nextTrail, collected);
  }

  return collected;
}

/* Reading the tree is desktop-only. Saying why beats letting the popup
 * report "api.bookmarks is undefined". */
function requireBookmarks() {
  if (api.bookmarks) return;

  throw new Error(
    "Firefox for Android does not give add-ons access to its bookmarks, " +
      "so they cannot be pushed from this device."
  );
}

async function pushAllBookmarks(onProgress) {
  requireBookmarks();

  const tree = await api.bookmarks.getTree();
  const items = flattenTree(tree);

  const CHUNK = 150;
  const totals = { imported: 0, skipped: 0, failed: 0, total: items.length };

  for (let index = 0; index < items.length; index += CHUNK) {
    const batch = items.slice(index, index + CHUNK);
    const result = await Dogear.importMany(batch, true);

    totals.imported += result.imported;
    totals.skipped += result.skipped;
    totals.failed += result.failed;

    onProgress?.({
      done: Math.min(index + CHUNK, items.length),
      total: items.length,
      ...totals,
    });
  }

  await Dogear.setSettings({ lastSyncAt: new Date().toISOString() });

  return totals;
}

/* ------------------------------------------------------------------ */
/* Messages from the popup and options page                           */
/* ------------------------------------------------------------------ */

api.runtime.onMessage.addListener((message, sender, sendResponse) => {
  const handlers = {
    async readPage() {
      const tab = message.tab || (await activeTab());

      return readPage(tab);
    },

    async savePage() {
      const tab = await activeTab();

      return savePage(tab, message.extra || {});
    },

    async refreshIcon() {
      const tab = await activeTab();

      if (tab) await refreshTabState(tab.id, tab.url, { force: true });

      return { ok: true };
    },

    async pushAll() {
      return pushAllBookmarks((progress) => {
        api.runtime.sendMessage({ type: "pushProgress", progress }).catch(
          () => {}
        );
      });
    },

    async countBookmarks() {
      requireBookmarks();

      const tree = await api.bookmarks.getTree();

      return { count: flattenTree(tree).length };
    },
  };

  const handler = handlers[message?.type];

  if (!handler) return false;

  handler()
    .then((result) => sendResponse({ ok: true, result }))
    .catch((error) =>
      sendResponse({ ok: false, error: error.message || String(error) })
    );

  // Keeps the message channel open for the async response.
  return true;
});

buildMenus();
