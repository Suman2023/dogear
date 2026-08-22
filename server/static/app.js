/* Dogear — web client. No build step, no dependencies. */

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];

const el = {
  list: $("#bookmark-list"),
  skeletons: $("#skeletons"),
  sentinel: $("#sentinel"),
  empty: $("#empty"),
  emptyTitle: $("#empty-title"),
  emptyBody: $("#empty-body"),
  end: $("#end"),
  summary: $("#result-summary"),
  viewTitle: $("#view-title"),
  search: $("#search"),
  clearSearch: $("#clear-search"),
  sort: $("#sort"),
  filters: $("#active-filters"),
  tagCloud: $("#tag-cloud"),
  domainList: $("#domain-list"),
  sidebar: $("#sidebar"),
  scrim: $("#scrim"),
  toasts: $("#toasts"),
  selectionBar: $("#selection-bar"),
  selectionCount: $("#selection-count"),
  template: $("#card-template"),
  authGate: $("#auth-gate"),
  authForm: $("#auth-form"),
  authKey: $("#auth-key"),
  authStatus: $("#auth-status"),
  logoutButton: $("#logout-button"),
};

const VIEW_TITLES = {
  active: "All bookmarks",
  favorites: "Favorites",
  unread: "Unvisited",
  untagged: "Untagged",
  broken: "Broken links",
  archived: "Archive",
};

const PAGE_SIZE = 24;

const state = {
  view: "active",
  query: "",
  tag: "",
  domain: "",
  sort: "newest",
  layout: localStorage.getItem("dogear:layout") || "list",
  offset: 0,
  total: 0,
  hasMore: true,
  loading: false,
  shown: 0,
  lastDateLabel: null,
  selected: new Set(),
  tags: [],
};

/* ------------------------------------------------------------------ */
/* Utilities                                                          */
/* ------------------------------------------------------------------ */

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: options.body ? { "Content-Type": "application/json" } : {},
    ...options,
  });

  if (response.status === 401) {
    showAuthGate("Session expired — enter your key to continue.");
    throw new Error("Locked.");
  }

  if (!response.ok) {
    let message = `Request failed (${response.status})`;

    try {
      const data = await response.json();
      if (data.detail) message = data.detail;
    } catch {
      /* response had no JSON body */
    }

    throw new Error(message);
  }

  return response.status === 204 ? null : response.json();
}

function toast(message, { action, onAction, error = false, timeout = 5000 } = {}) {
  const node = document.createElement("div");
  node.className = `toast${error ? " is-error" : ""}`;

  const text = document.createElement("span");
  text.textContent = message;
  node.append(text);

  let timer = null;

  const dismiss = () => {
    clearTimeout(timer);
    node.remove();
  };

  if (action) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = action;
    button.addEventListener("click", () => {
      dismiss();
      onAction?.();
    });
    node.append(button);
  }

  el.toasts.append(node);
  timer = setTimeout(dismiss, timeout);

  return dismiss;
}

function dateLabel(value) {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) return "Undated";

  const startOf = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const days = Math.round((startOf(new Date()) - startOf(date)) / 86400000);

  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days < 7) return `${days} days ago`;

  return date.toLocaleDateString(undefined, {
    month: "long",
    day: "numeric",
    year:
      date.getFullYear() === new Date().getFullYear() ? undefined : "numeric",
  });
}

function relativeTime(value) {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) return "";

  const seconds = Math.round((Date.now() - date.getTime()) / 1000);
  const units = [
    ["year", 31536000],
    ["month", 2592000],
    ["week", 604800],
    ["day", 86400],
    ["hour", 3600],
    ["minute", 60],
  ];

  for (const [unit, size] of units) {
    if (Math.abs(seconds) >= size) {
      const formatter = new Intl.RelativeTimeFormat(undefined, {
        numeric: "auto",
      });
      return formatter.format(-Math.round(seconds / size), unit);
    }
  }

  return "just now";
}

/* host + path, the way a terminal would print it. */
function shortUrl(url) {
  try {
    const parsed = new URL(url);
    const tail = (parsed.pathname + parsed.search).replace(/\/$/, "");

    return `${parsed.hostname.replace(/^www\./, "")}${tail}`;
  } catch {
    return url;
  }
}

function hueFor(text) {
  let hash = 0;

  for (let index = 0; index < text.length; index += 1) {
    hash = (hash * 31 + text.charCodeAt(index)) % 360;
  }

  return hash;
}

/* ------------------------------------------------------------------ */
/* URL state                                                          */
/* ------------------------------------------------------------------ */

function readUrlState() {
  const params = new URLSearchParams(location.search);

  state.view = VIEW_TITLES[params.get("view")] ? params.get("view") : "active";
  state.query = params.get("q") || "";
  state.tag = params.get("tag") || "";
  state.domain = params.get("domain") || "";
  state.sort = params.get("sort") || "newest";

  el.search.value = state.query;
  el.sort.value = state.sort;
}

function writeUrlState() {
  const params = new URLSearchParams();

  if (state.view !== "active") params.set("view", state.view);
  if (state.query) params.set("q", state.query);
  if (state.tag) params.set("tag", state.tag);
  if (state.domain) params.set("domain", state.domain);
  if (state.sort !== "newest") params.set("sort", state.sort);

  const query = params.toString();

  history.replaceState(null, "", query ? `?${query}` : location.pathname);
}

/* ------------------------------------------------------------------ */
/* Cards                                                              */
/* ------------------------------------------------------------------ */

function buildCard(bookmark) {
  const fragment = el.template.content.cloneNode(true);
  const card = fragment.querySelector(".card");

  card.dataset.id = bookmark.id;

  const thumb = fragment.querySelector(".card-thumb");
  const preview = fragment.querySelector(".preview");
  const fallback = fragment.querySelector(".thumb-fallback");
  const readingTime = fragment.querySelector(".reading-time");
  const favicon = fragment.querySelector(".favicon");
  const siteName = fragment.querySelector(".site-name");
  const time = fragment.querySelector(".time");
  const brokenFlag = fragment.querySelector(".broken-flag");
  const title = fragment.querySelector(".card-title");
  const description = fragment.querySelector(".card-description");
  const tagRow = fragment.querySelector(".card-tags");
  const urlLink = fragment.querySelector(".card-url");
  const checkbox = fragment.querySelector(".card-select input");

  const site = bookmark.site_name || bookmark.domain || "";

  thumb.href = bookmark.url;
  title.href = bookmark.url;
  urlLink.href = bookmark.url;

  title.textContent = bookmark.title || bookmark.url;
  urlLink.textContent = shortUrl(bookmark.url);
  siteName.textContent = site;

  time.textContent = relativeTime(bookmark.created_at);
  time.dateTime = bookmark.created_at;
  time.title = new Date(bookmark.created_at).toLocaleString();

  // Kept in the DOM even when empty: the grid reserves two lines for it so
  // every card ends up the same height.
  description.textContent = bookmark.description || "";

  fallback.style.setProperty("--hue", hueFor(bookmark.domain || bookmark.url));
  fallback.textContent = (site || bookmark.url).replace(/^www\./, "").charAt(0);

  if (bookmark.preview_url) {
    preview.src = bookmark.preview_url;
    preview.alt = "";
    preview.addEventListener("load", () => preview.classList.add("is-loaded"), {
      once: true,
    });
    preview.addEventListener("error", () => preview.remove(), { once: true });
  } else {
    preview.remove();
  }

  if (bookmark.favicon_url) {
    favicon.src = bookmark.favicon_url;
    favicon.addEventListener("error", () => favicon.remove(), { once: true });
  } else {
    favicon.remove();
  }

  if (bookmark.reading_time) {
    readingTime.textContent = `${bookmark.reading_time} min read`;
    readingTime.hidden = false;
  }

  // Which browser and device it was saved from, e.g. "Zen (Linux)".
  if (bookmark.source_browser || bookmark.source_platform) {
    const source = fragment.querySelector(".card-source");

    source.textContent = bookmark.source_platform
      ? `${bookmark.source_browser || "?"} (${bookmark.source_platform})`
      : bookmark.source_browser;

    source.hidden = false;
  }

  if (bookmark.http_status !== null && (bookmark.http_status >= 400 || bookmark.http_status === 0)) {
    brokenFlag.hidden = false;
  }

  for (const name of bookmark.tags) {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "card-tag";
    chip.textContent = `#${name}`;
    chip.addEventListener("click", (event) => {
      event.preventDefault();
      setFilter({ tag: state.tag === name ? "" : name });
    });
    tagRow.append(chip);
  }

  const favoriteButton = fragment.querySelector(".favorite-toggle");
  favoriteButton.classList.toggle("is-on", bookmark.favorite);

  favoriteButton.addEventListener("click", async () => {
    const next = !card.dataset.favorite || card.dataset.favorite === "false";

    favoriteButton.classList.toggle("is-on", next);
    card.dataset.favorite = String(next);

    try {
      await api(`/api/bookmarks/${bookmark.id}`, {
        method: "PATCH",
        body: JSON.stringify({ favorite: next }),
      });
      refreshCounts();
    } catch (error) {
      favoriteButton.classList.toggle("is-on", !next);
      toast(error.message, { error: true });
    }
  });

  card.dataset.favorite = String(bookmark.favorite);

  fragment.querySelector(".edit").addEventListener("click", () => {
    openEditor(bookmark);
  });

  fragment.querySelector(".archive").addEventListener("click", async () => {
    const next = !bookmark.archived;

    try {
      await api(`/api/bookmarks/${bookmark.id}`, {
        method: "PATCH",
        body: JSON.stringify({ archived: next }),
      });

      removeCard(card);
      toast(next ? "Archived" : "Restored", {
        action: "Undo",
        onAction: async () => {
          await api(`/api/bookmarks/${bookmark.id}`, {
            method: "PATCH",
            body: JSON.stringify({ archived: !next }),
          });
          reload();
        },
      });
      refreshCounts();
    } catch (error) {
      toast(error.message, { error: true });
    }
  });

  fragment.querySelector(".delete").addEventListener("click", () => {
    deleteBookmark(bookmark, card);
  });

  checkbox.addEventListener("change", () => {
    if (checkbox.checked) {
      state.selected.add(bookmark.id);
    } else {
      state.selected.delete(bookmark.id);
    }

    card.classList.toggle("is-selected", checkbox.checked);
    updateSelectionBar();
  });

  // Count a visit when the link is actually opened.
  for (const link of [thumb, title, urlLink]) {
    link.addEventListener("click", () => {
      navigator.sendBeacon?.(`/api/bookmarks/${bookmark.id}/visit`) ||
        fetch(`/api/bookmarks/${bookmark.id}/visit`, {
          method: "POST",
          keepalive: true,
        }).catch(() => {});
    });
  }

  return fragment;
}

function removeCard(card) {
  card.classList.add("is-removing");

  setTimeout(() => {
    const heading = card.previousElementSibling;
    card.remove();

    // Drop a date heading that no longer has anything under it.
    if (
      heading?.classList.contains("date-heading") &&
      !heading.nextElementSibling?.classList.contains("card")
    ) {
      heading.remove();
    }

    state.shown -= 1;
    state.total = Math.max(0, state.total - 1);
    updateSummary();

    if (state.shown === 0) showEmpty();
  }, 180);
}

async function deleteBookmark(bookmark, card) {
  try {
    await api(`/api/bookmarks/${bookmark.id}`, { method: "DELETE" });

    removeCard(card);
    state.selected.delete(bookmark.id);
    updateSelectionBar();
    refreshCounts();

    toast(`Deleted "${bookmark.title.slice(0, 40)}"`, {
      action: "Undo",
      timeout: 8000,
      onAction: async () => {
        // Recreate from the copy we still hold in memory.
        try {
          await api("/api/bookmarks", {
            method: "POST",
            body: JSON.stringify({
              url: bookmark.url,
              title: bookmark.title,
              description: bookmark.description,
              site_name: bookmark.site_name,
              notes: bookmark.notes,
              tags: bookmark.tags,
              favorite: bookmark.favorite,
            }),
          });
          reload();
        } catch (error) {
          toast(error.message, { error: true });
        }
      },
    });
  } catch (error) {
    toast(error.message, { error: true });
  }
}

/* ------------------------------------------------------------------ */
/* Loading                                                            */
/* ------------------------------------------------------------------ */

function showEmpty() {
  const filtered = state.query || state.tag || state.domain;

  el.emptyTitle.textContent = filtered
    ? "No matches"
    : state.view === "active"
      ? "Nothing saved yet"
      : `Nothing in ${VIEW_TITLES[state.view].toLowerCase()}`;

  el.emptyBody.textContent = filtered
    ? "Try a different search, or clear the filters."
    : "Save a page from Firefox, or add one by hand.";

  el.empty.hidden = false;
}

function updateSummary() {
  if (!state.shown) {
    el.summary.textContent = state.query
      ? "No bookmarks match your search."
      : "Nothing here.";
    return;
  }

  const parts = [`${state.shown} of ${state.total}`];

  if (state.query) parts.push(`matching “${state.query}”`);
  if (state.tag) parts.push(`tagged #${state.tag}`);
  if (state.domain) parts.push(`from ${state.domain}`);

  el.summary.textContent = parts.join(" · ");
}

function showSkeletons(count) {
  el.skeletons.innerHTML = "";

  for (let index = 0; index < count; index += 1) {
    const node = document.createElement("div");
    node.className = "skeleton";
    el.skeletons.append(node);
  }

  el.skeletons.hidden = false;
}

/* Load another page if the end of the list is still within reach. */
function topUp() {
  if (state.loading || !state.hasMore) return;

  const { top } = el.sentinel.getBoundingClientRect();

  if (top <= window.innerHeight + 400) loadPage();
}

async function loadPage(reset = false) {
  if (state.loading) return;
  if (!state.hasMore && !reset) return;

  state.loading = true;

  if (reset) {
    state.offset = 0;
    state.hasMore = true;
    state.shown = 0;
    state.lastDateLabel = null;
    state.selected.clear();
    updateSelectionBar();
    el.list.innerHTML = "";
    el.empty.hidden = true;
    el.end.hidden = true;
    showSkeletons(state.layout === "grid" ? 8 : 7);
  }

  const params = new URLSearchParams({
    limit: String(PAGE_SIZE),
    offset: String(state.offset),
    view: state.view,
    sort: state.sort,
  });

  if (state.query) params.set("q", state.query);
  if (state.tag) params.set("tag", state.tag);
  if (state.domain) params.set("domain", state.domain);

  try {
    const data = await api(`/api/bookmarks?${params}`);

    el.skeletons.hidden = true;
    state.total = data.total;

    const groupByDate = state.sort === "newest" || state.sort === "oldest";

    for (const bookmark of data.items) {
      if (groupByDate) {
        const label = dateLabel(bookmark.created_at);

        if (label !== state.lastDateLabel) {
          const heading = document.createElement("div");
          heading.className = "date-heading";
          heading.textContent = label;
          el.list.append(heading);
          state.lastDateLabel = label;
        }
      }

      el.list.append(buildCard(bookmark));
      state.shown += 1;
    }

    state.offset = data.next_offset;
    // An empty page means we are done regardless of what the flag says.
    state.hasMore = data.has_more && data.items.length > 0;

    updateSummary();

    if (state.shown === 0) showEmpty();
    if (!state.hasMore && state.shown > 0) el.end.hidden = false;

    // IntersectionObserver only fires when the intersection *changes*. If
    // this page did not push the sentinel below the fold, it stays
    // intersecting, no callback arrives, and loading stalls. So top up
    // explicitly until the viewport is full.
    requestAnimationFrame(topUp);
  } catch (error) {
    el.skeletons.hidden = true;
    el.summary.textContent = error.message;
    toast(error.message, { error: true });
  } finally {
    state.loading = false;
  }
}

function reload() {
  writeUrlState();
  renderFilterChips();
  el.viewTitle.textContent = VIEW_TITLES[state.view];
  loadPage(true);
}

function setFilter(changes) {
  Object.assign(state, changes);
  closeSidebar();
  reload();
  refreshSidebar();
}

/* ------------------------------------------------------------------ */
/* Filter chips and sidebar                                           */
/* ------------------------------------------------------------------ */

function renderFilterChips() {
  el.filters.innerHTML = "";

  const chips = [];

  if (state.tag) chips.push(["tag", `#${state.tag}`, () => setFilter({ tag: "" })]);
  if (state.domain)
    chips.push(["domain", state.domain, () => setFilter({ domain: "" })]);
  if (state.query)
    chips.push([
      "query",
      `“${state.query}”`,
      () => {
        el.search.value = "";
        el.clearSearch.hidden = true;
        setFilter({ query: "" });
      },
    ]);

  for (const [key, label, clear] of chips) {
    const chip = document.createElement("span");
    chip.className = "filter-chip";
    chip.dataset.key = key;
    chip.append(document.createTextNode(label));

    const button = document.createElement("button");
    button.type = "button";
    button.setAttribute("aria-label", `Remove ${label} filter`);
    button.innerHTML =
      '<svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18" ' +
      'stroke="currentColor" stroke-width="2.5" stroke-linecap="round"/></svg>';
    button.addEventListener("click", clear);

    chip.append(button);
    el.filters.append(chip);
  }
}

async function refreshSidebar() {
  try {
    const [tags, domains] = await Promise.all([
      api("/api/tags"),
      api("/api/domains?limit=12"),
    ]);

    state.tags = tags;

    el.tagCloud.innerHTML = "";

    for (const tag of tags.slice(0, 30)) {
      const pill = document.createElement("button");
      pill.type = "button";
      pill.className = `tag-pill${state.tag === tag.name ? " is-active" : ""}`;
      pill.append(document.createTextNode(tag.name));

      const count = document.createElement("b");
      count.textContent = String(tag.count);
      pill.append(count);

      pill.addEventListener("click", () =>
        setFilter({ tag: state.tag === tag.name ? "" : tag.name })
      );

      el.tagCloud.append(pill);
    }

    $("#tag-block").hidden = tags.length === 0;

    el.domainList.innerHTML = "";

    for (const item of domains) {
      const row = document.createElement("button");
      row.type = "button";
      row.className = `domain-item${
        state.domain === item.domain ? " is-active" : ""
      }`;

      const label = document.createElement("span");
      label.textContent = item.domain;

      const count = document.createElement("b");
      count.textContent = String(item.count);

      row.append(label, count);
      row.addEventListener("click", () =>
        setFilter({ domain: state.domain === item.domain ? "" : item.domain })
      );

      el.domainList.append(row);
    }

    $("#domain-block").hidden = domains.length === 0;

    const suggestions = $("#tag-suggestions");
    suggestions.innerHTML = "";

    for (const tag of tags) {
      const option = document.createElement("option");
      option.value = tag.name;
      suggestions.append(option);
    }
  } catch {
    /* sidebar is decorative; a failure here should not break the list */
  }
}

async function refreshCounts() {
  try {
    const stats = await api("/api/stats");

    const counts = {
      total: stats.total - stats.archived,
      favorites: stats.favorites,
      unread: stats.unread,
      untagged: null,
      broken: stats.broken,
      archived: stats.archived,
    };

    for (const node of $$("[data-count]")) {
      const value = counts[node.dataset.count];
      node.textContent = value ? String(value) : "";
    }
  } catch {
    /* counts are advisory */
  }
}

/* ------------------------------------------------------------------ */
/* Selection                                                          */
/* ------------------------------------------------------------------ */

function updateSelectionBar() {
  const count = state.selected.size;

  el.selectionBar.hidden = count === 0;
  document.body.classList.toggle("is-selecting", count > 0);
  el.selectionCount.textContent = `${count} selected`;
}

async function runBulk(action) {
  const ids = [...state.selected];

  if (!ids.length) return;

  let tags = [];

  if (action === "add_tags") {
    const input = prompt("Tags to add (comma separated)");

    if (!input) return;

    tags = input.split(",").map((item) => item.trim()).filter(Boolean);
  }

  if (action === "delete" && !confirm(`Delete ${ids.length} bookmarks?`)) {
    return;
  }

  try {
    await api("/api/bookmarks/bulk", {
      method: "POST",
      body: JSON.stringify({ ids, action, tags }),
    });

    toast(
      action === "refresh"
        ? `Refreshing ${ids.length} bookmarks in the background`
        : `Updated ${ids.length} bookmarks`
    );

    state.selected.clear();
    updateSelectionBar();

    if (action === "refresh") return;

    reload();
    refreshSidebar();
    refreshCounts();
  } catch (error) {
    toast(error.message, { error: true });
  }
}

/* ------------------------------------------------------------------ */
/* Editor dialog                                                      */
/* ------------------------------------------------------------------ */

const editDialog = $("#edit-dialog");
let editingId = null;
let editorTags = [];

function renderEditorTags() {
  const container = $("#tag-chips");
  container.innerHTML = "";

  for (const name of editorTags) {
    const chip = document.createElement("span");
    chip.className = "tag-chip";
    chip.append(document.createTextNode(name));

    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "×";
    remove.setAttribute("aria-label", `Remove ${name}`);
    remove.addEventListener("click", () => {
      editorTags = editorTags.filter((item) => item !== name);
      renderEditorTags();
    });

    chip.append(remove);
    container.append(chip);
  }
}

function addEditorTag(raw) {
  for (const part of String(raw).split(",")) {
    const name = part.trim().toLowerCase();

    if (name && !editorTags.includes(name)) editorTags.push(name);
  }

  renderEditorTags();
}

function openEditor(bookmark = null) {
  editingId = bookmark?.id ?? null;
  editorTags = bookmark ? [...bookmark.tags] : [];

  $("#edit-heading").textContent = bookmark ? "Edit bookmark" : "Add bookmark";
  $("#edit-url").value = bookmark?.url || "";
  $("#edit-title").value = bookmark?.title || "";
  $("#edit-description").value = bookmark?.description || "";
  $("#edit-notes").value = bookmark?.notes || "";
  $("#edit-favorite").checked = Boolean(bookmark?.favorite);
  $("#edit-status").textContent = "";
  $("#edit-status").className = "sheet-status";
  $("#tag-entry").value = "";

  renderEditorTags();
  editDialog.showModal();

  // No clipboard read here on purpose: Firefox answers readText() with its
  // own "Paste" confirmation button, so every Add needed a second click to
  // dismiss it. The URL field is focused instead — Ctrl+V is one keystroke.
  setTimeout(() => $(bookmark ? "#edit-title" : "#edit-url").focus(), 50);
}

// Cancel and the × close the dialog outright. They must not be submit
// buttons, or the required URL field refuses to let the form close.
for (const button of $$("#edit-dialog [data-close]")) {
  button.addEventListener("click", () => editDialog.close());
}

$("#edit-form").addEventListener("submit", async (event) => {
  event.preventDefault();

  const status = $("#edit-status");
  const saveButton = $("#edit-save");

  const payload = {
    url: $("#edit-url").value.trim(),
    title: $("#edit-title").value.trim(),
    description: $("#edit-description").value.trim() || null,
    notes: $("#edit-notes").value.trim() || null,
    tags: editorTags,
    favorite: $("#edit-favorite").checked,
  };

  if (!payload.url) {
    status.textContent = "A URL is required.";
    status.className = "sheet-status is-error";
    $("#edit-url").focus();
    return;
  }

  saveButton.disabled = true;
  status.className = "sheet-status";
  status.textContent = editingId ? "Saving…" : "Fetching the page…";

  try {
    if (editingId) {
      await api(`/api/bookmarks/${editingId}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      });
    } else {
      await api("/api/bookmarks", {
        method: "POST",
        body: JSON.stringify({ ...payload, fetch: true }),
      });
    }

    editDialog.close();
    toast(editingId ? "Bookmark updated" : "Bookmark saved");
    reload();
    refreshSidebar();
    refreshCounts();
  } catch (error) {
    status.textContent = error.message;
    status.className = "sheet-status is-error";
  } finally {
    saveButton.disabled = false;
  }
});

$("#tag-entry").addEventListener("keydown", (event) => {
  if (event.key === "Enter" || event.key === ",") {
    event.preventDefault();
    addEditorTag(event.target.value);
    event.target.value = "";
  }

  if (event.key === "Backspace" && !event.target.value && editorTags.length) {
    editorTags.pop();
    renderEditorTags();
  }
});

$("#tag-entry").addEventListener("blur", (event) => {
  if (event.target.value.trim()) {
    addEditorTag(event.target.value);
    event.target.value = "";
  }
});

/* ------------------------------------------------------------------ */
/* Stats dialog                                                       */
/* ------------------------------------------------------------------ */

const statsDialog = $("#stats-dialog");

async function openStats() {
  const body = $("#stats-body");
  body.innerHTML = "<p class='sheet-status'>Loading…</p>";
  statsDialog.showModal();

  try {
    const stats = await api("/api/stats");

    body.innerHTML = "";

    const grid = document.createElement("div");
    grid.className = "stat-grid";

    const hours = Math.round((stats.reading_minutes / 60) * 10) / 10;

    const tiles = [
      [stats.total, "bookmarks"],
      [stats.tags, "tags"],
      [stats.domains, "sites"],
      [stats.favorites, "favorites"],
      [stats.unread, "unvisited"],
      [stats.broken, "broken"],
      [hours, "hours of reading"],
      [stats.archived, "archived"],
    ];

    for (const [value, label] of tiles) {
      const tile = document.createElement("div");
      tile.className = "stat-tile";

      const number = document.createElement("b");
      number.textContent = String(value);

      const caption = document.createElement("span");
      caption.textContent = label;

      tile.append(number, caption);
      grid.append(tile);
    }

    body.append(grid);

    if (stats.per_day.length) {
      const heading = document.createElement("h3");
      heading.textContent = "Saved over the last 30 days";
      body.append(heading);

      const spark = document.createElement("div");
      spark.className = "spark";

      const peak = Math.max(...stats.per_day.map((item) => item.count), 1);

      for (const item of stats.per_day) {
        const bar = document.createElement("div");
        bar.style.height = `${Math.max(4, (item.count / peak) * 100)}%`;
        bar.title = `${item.day}: ${item.count}`;
        spark.append(bar);
      }

      body.append(spark);
    }

    if (stats.top_domains.length) {
      const heading = document.createElement("h3");
      heading.textContent = "Most saved sites";
      body.append(heading);

      const list = document.createElement("div");
      list.className = "bar-list";

      const peak = Math.max(...stats.top_domains.map((item) => item.count), 1);

      for (const item of stats.top_domains) {
        const row = document.createElement("div");
        row.className = "bar-row";

        const label = document.createElement("span");
        label.className = "label";
        label.textContent = item.domain;

        const value = document.createElement("span");
        value.className = "value";
        value.textContent = String(item.count);

        const track = document.createElement("div");
        track.className = "track";

        const fill = document.createElement("div");
        fill.className = "fill";
        fill.style.width = `${(item.count / peak) * 100}%`;

        track.append(fill);
        row.append(label, value, track);
        list.append(row);
      }

      body.append(list);
    }
  } catch (error) {
    body.innerHTML = "";
    const message = document.createElement("p");
    message.className = "sheet-status is-error";
    message.textContent = error.message;
    body.append(message);
  }
}

/* ------------------------------------------------------------------ */
/* Transfer dialog                                                    */
/* ------------------------------------------------------------------ */

const transferDialog = $("#transfer-dialog");

async function importFile(file) {
  if (!file) return;

  const status = $("#import-status");
  status.className = "sheet-status";
  status.textContent = `Reading ${file.name}…`;

  try {
    const content = await file.text();

    status.textContent = "Importing…";

    const result = await api("/api/import", {
      method: "POST",
      body: JSON.stringify({
        content,
        fetch: $("#import-fetch").checked,
      }),
    });

    status.className = "sheet-status is-success";
    status.textContent =
      `Imported ${result.imported}, skipped ${result.skipped} duplicates` +
      (result.failed ? `, ${result.failed} unreadable` : "") + ".";

    reload();
    refreshSidebar();
    refreshCounts();
  } catch (error) {
    status.className = "sheet-status is-error";
    status.textContent = error.message;
  }
}

$("#import-file").addEventListener("change", (event) => {
  importFile(event.target.files[0]);
});

const dropzone = $("#dropzone");

for (const type of ["dragenter", "dragover"]) {
  dropzone.addEventListener(type, (event) => {
    event.preventDefault();
    dropzone.classList.add("is-hot");
  });
}

for (const type of ["dragleave", "drop"]) {
  dropzone.addEventListener(type, (event) => {
    event.preventDefault();
    dropzone.classList.remove("is-hot");
  });
}

dropzone.addEventListener("drop", (event) => {
  importFile(event.dataTransfer?.files?.[0]);
});

$("#run-enrich").addEventListener("click", async () => {
  try {
    const result = await api("/api/maintenance/enrich", { method: "POST" });
    toast(`Rebuilding previews for ${result.queued} bookmarks…`);
  } catch (error) {
    toast(error.message, { error: true });
  }
});

$("#run-check").addEventListener("click", async () => {
  try {
    const result = await api("/api/maintenance/check", { method: "POST" });
    toast(`Checking ${result.queued} links in the background…`);
  } catch (error) {
    toast(error.message, { error: true });
  }
});

/* ------------------------------------------------------------------ */
/* Tag manager                                                        */
/* ------------------------------------------------------------------ */

const tagsDialog = $("#tags-dialog");

async function openTagManager() {
  const body = $("#tags-body");
  body.innerHTML = "<p class='sheet-status'>Loading…</p>";
  tagsDialog.showModal();

  try {
    const tags = await api("/api/tags");

    body.innerHTML = "";

    if (!tags.length) {
      body.innerHTML = "<p class='sheet-status'>No tags yet.</p>";
      return;
    }

    for (const tag of tags) {
      const row = document.createElement("div");
      row.className = "tag-row";

      const input = document.createElement("input");
      input.value = tag.name;
      input.setAttribute("aria-label", `Rename tag ${tag.name}`);

      input.addEventListener("change", async () => {
        const name = input.value.trim();

        if (!name || name === tag.name) return;

        try {
          await api(`/api/tags/${tag.id}`, {
            method: "PATCH",
            body: JSON.stringify({ name }),
          });
          toast(`Renamed to “${name}”`);
          refreshSidebar();
          reload();
        } catch (error) {
          input.value = tag.name;
          toast(error.message, { error: true });
        }
      });

      const count = document.createElement("span");
      count.className = "count";
      count.textContent = `${tag.count}`;

      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "Delete";

      remove.addEventListener("click", async () => {
        if (!confirm(`Delete the tag “${tag.name}”? Bookmarks are kept.`)) return;

        try {
          await api(`/api/tags/${tag.id}`, { method: "DELETE" });
          row.remove();

          if (state.tag === tag.name) setFilter({ tag: "" });

          refreshSidebar();
        } catch (error) {
          toast(error.message, { error: true });
        }
      });

      row.append(input, count, remove);
      body.append(row);
    }
  } catch (error) {
    body.innerHTML = "";
    const message = document.createElement("p");
    message.className = "sheet-status is-error";
    message.textContent = error.message;
    body.append(message);
  }
}

/* ------------------------------------------------------------------ */
/* Theme                                                              */
/* ------------------------------------------------------------------ */

const darkQuery = matchMedia("(prefers-color-scheme: dark)");

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  document.documentElement.classList.toggle(
    "prefers-dark",
    theme === "auto" && darkQuery.matches
  );
  localStorage.setItem("dogear:theme", theme);
  markAppearance();
}

function applyScheme(scheme) {
  document.documentElement.dataset.scheme = scheme;
  localStorage.setItem("dogear:scheme", scheme);
  markAppearance();
}

/* Highlight whichever options are currently in force. */
function markAppearance() {
  const theme = localStorage.getItem("dogear:theme") || "dark";
  const scheme = localStorage.getItem("dogear:scheme") || "amber";

  for (const button of $$("[data-theme-choice]")) {
    button.classList.toggle("is-on", button.dataset.themeChoice === theme);
  }

  for (const button of $$("[data-scheme-choice]")) {
    button.classList.toggle("is-on", button.dataset.schemeChoice === scheme);
  }

  for (const button of $$("[data-layout-choice]")) {
    button.classList.toggle("is-on", button.dataset.layoutChoice === state.layout);
  }
}

/* Preferences live on the server so every device agrees. */
async function saveAppearance(values) {
  const status = $("#appearance-status");

  try {
    await api("/api/settings", {
      method: "PUT",
      body: JSON.stringify(values),
    });

    if (status) {
      status.className = "sheet-status is-success";
      status.textContent = "Saved for every device.";
    }
  } catch (error) {
    if (status) {
      status.className = "sheet-status is-error";
      status.textContent = `Not saved to the server: ${error.message}`;
    }
  }
}

/* Pull the shared preferences at startup, after the cached local ones have
   already been applied so there is no flash of the wrong colours. */
async function loadAppearance() {
  try {
    const settings = await api("/api/settings");

    if (settings.theme) applyTheme(settings.theme);
    if (settings.scheme) applyScheme(settings.scheme);

    if (settings.layout && settings.layout !== state.layout && !requestedLayout) {
      applyLayout(settings.layout);
      loadPage(true);
    }

    markAppearance();
  } catch {
    /* offline or older server — the local settings stand */
  }
}

const appearanceDialog = $("#appearance-dialog");

$("#open-appearance").addEventListener("click", () => {
  $("#appearance-status").textContent = "";
  markAppearance();
  appearanceDialog.showModal();
});

$("#appearance-close").addEventListener("click", () => appearanceDialog.close());

for (const button of $$("[data-theme-choice]")) {
  button.addEventListener("click", () => {
    applyTheme(button.dataset.themeChoice);
    saveAppearance({ theme: button.dataset.themeChoice });
  });
}

for (const button of $$("[data-scheme-choice]")) {
  button.addEventListener("click", () => {
    applyScheme(button.dataset.schemeChoice);
    saveAppearance({ scheme: button.dataset.schemeChoice });
  });
}

for (const button of $$("[data-layout-choice]")) {
  button.addEventListener("click", () => {
    applyLayout(button.dataset.layoutChoice);
    markAppearance();
    saveAppearance({ layout: button.dataset.layoutChoice });
  });
}

darkQuery.addEventListener("change", () => {
  if ((localStorage.getItem("dogear:theme") || "auto") === "auto") {
    applyTheme("auto");
  }
});

$("#theme-toggle").addEventListener("click", () => {
  const order = ["auto", "light", "dark"];
  const current = localStorage.getItem("dogear:theme") || "dark";
  const next = order[(order.indexOf(current) + 1) % order.length];

  applyTheme(next);
  saveAppearance({ theme: next });
  toast(`Theme: ${next}`, { timeout: 1400 });
});

/* ------------------------------------------------------------------ */
/* Layout switch                                                      */
/* ------------------------------------------------------------------ */

function applyLayout(layout) {
  state.layout = layout;
  el.list.className = `layout-${layout}`;
  localStorage.setItem("dogear:layout", layout);

  for (const button of $$(".view-switch button")) {
    button.classList.toggle("is-active", button.dataset.layout === layout);
  }
}

for (const button of $$(".view-switch button")) {
  button.addEventListener("click", () => applyLayout(button.dataset.layout));
}

/* ------------------------------------------------------------------ */
/* Sidebar drawer                                                     */
/* ------------------------------------------------------------------ */

function openSidebar() {
  el.sidebar.classList.add("is-open");
  el.scrim.hidden = false;
}

function closeSidebar() {
  el.sidebar.classList.remove("is-open");
  el.scrim.hidden = true;
}

$("#menu-button").addEventListener("click", openSidebar);
$("#sidebar-close").addEventListener("click", closeSidebar);
el.scrim.addEventListener("click", closeSidebar);

/* ------------------------------------------------------------------ */
/* Wiring                                                             */
/* ------------------------------------------------------------------ */

for (const button of $$(".nav-item")) {
  button.addEventListener("click", () => {
    for (const item of $$(".nav-item")) item.classList.remove("is-active");

    button.classList.add("is-active");
    setFilter({ view: button.dataset.view });
  });
}

let searchTimer = null;

el.search.addEventListener("input", () => {
  el.clearSearch.hidden = !el.search.value;

  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    state.query = el.search.value.trim();
    reload();
  }, 220);
});

el.clearSearch.addEventListener("click", () => {
  el.search.value = "";
  el.clearSearch.hidden = true;
  state.query = "";
  reload();
  el.search.focus();
});

el.sort.addEventListener("change", () => {
  state.sort = el.sort.value;
  reload();
});

$("#add-button").addEventListener("click", () => openEditor());
$("#fab").addEventListener("click", () => openEditor());
$("#empty-add").addEventListener("click", () => openEditor());
$("#open-stats").addEventListener("click", openStats);
$("#open-transfer").addEventListener("click", () => transferDialog.showModal());
$("#manage-tags").addEventListener("click", openTagManager);
$("#stats-close").addEventListener("click", () => statsDialog.close());
$("#transfer-close").addEventListener("click", () => transferDialog.close());
$("#tags-close").addEventListener("click", () => tagsDialog.close());
$("#selection-clear").addEventListener("click", () => {
  state.selected.clear();

  for (const box of $$(".card-select input")) box.checked = false;
  for (const card of $$(".card")) card.classList.remove("is-selected");

  updateSelectionBar();
});

for (const button of $$("[data-bulk]")) {
  button.addEventListener("click", () => runBulk(button.dataset.bulk));
}

document.addEventListener("keydown", (event) => {
  const typing = ["INPUT", "TEXTAREA", "SELECT"].includes(
    document.activeElement?.tagName
  );

  if (event.key === "/" && !typing && !event.ctrlKey && !event.metaKey) {
    event.preventDefault();
    el.search.focus();
    el.search.select();
  }

  if (event.key.toLowerCase() === "n" && !typing && !event.ctrlKey && !event.metaKey) {
    event.preventDefault();
    openEditor();
  }

  if (event.key === "Escape") {
    if (document.activeElement === el.search) {
      el.search.value = "";
      el.clearSearch.hidden = true;
      el.search.blur();
      state.query = "";
      reload();
    } else if (el.sidebar.classList.contains("is-open")) {
      closeSidebar();
    } else if (state.selected.size) {
      $("#selection-clear").click();
    }
  }
});

/* ------------------------------------------------------------------ */
/* Start                                                              */
/* ------------------------------------------------------------------ */

// ?theme=light|dark|auto overrides the stored choice, which makes the theme
// linkable and gives screenshots a way in.
const requestedTheme = new URLSearchParams(location.search).get("theme");

// The Console design is dark-native, so that is the out-of-the-box choice.
applyTheme(
  ["light", "dark", "auto"].includes(requestedTheme)
    ? requestedTheme
    : localStorage.getItem("dogear:theme") || "dark"
);

applyScheme(localStorage.getItem("dogear:scheme") || "amber");
// ?layout=list|grid|compact, same idea as ?theme= — linkable and testable.
const requestedLayout = new URLSearchParams(location.search).get("layout");

applyLayout(
  ["list", "grid", "compact"].includes(requestedLayout)
    ? requestedLayout
    : state.layout
);

readUrlState();

el.clearSearch.hidden = !el.search.value;

for (const button of $$(".nav-item")) {
  button.classList.toggle("is-active", button.dataset.view === state.view);
}

/* ------------------------------------------------------------------ */
/* Access gate                                                        */
/* ------------------------------------------------------------------ */
/* Everything above only touches localStorage, so it runs before we know
 * whether the visitor is who they say they are. Everything that reads or
 * writes bookmarks waits behind boot(), which only runs once the server
 * has accepted a key — either from an existing session cookie or one
 * typed into the gate below. */

function boot() {
  new IntersectionObserver(
    (entries) => {
      if (entries.some((entry) => entry.isIntersecting)) loadPage();
    },
    { rootMargin: "800px 0px" }
  ).observe(el.sentinel);

  reload();
  refreshSidebar();
  refreshCounts();

  // Local settings are already applied above, so this only corrects them if
  // another device changed the shared preferences.
  loadAppearance();

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
}

function showAuthGate(message = "") {
  el.authGate.hidden = false;
  el.authKey.value = "";
  el.authStatus.textContent = message;
  requestAnimationFrame(() => el.authKey.focus());
}

function hideAuthGate() {
  el.authGate.hidden = true;
}

el.authForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  el.authStatus.textContent = "";

  let response;

  try {
    response = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ api_key: el.authKey.value.trim() }),
    });
  } catch {
    el.authStatus.textContent = "Could not reach the server.";
    return;
  }

  if (!response.ok) {
    el.authStatus.textContent = "That key wasn't right.";
    return;
  }

  hideAuthGate();
  boot();
});

el.logoutButton.addEventListener("click", async () => {
  try {
    await fetch("/api/auth/logout", { method: "POST" });
  } finally {
    location.reload();
  }
});

fetch("/api/auth/status")
  .then((response) => response.json())
  .then((data) => (data.authenticated ? boot() : showAuthGate()))
  .catch(() => showAuthGate("Could not reach the server."));
