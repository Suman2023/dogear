/* Dogear popup. */

const { api } = Dogear;

const el = {
  setup: document.getElementById("setup"),
  main: document.getElementById("main"),
  savedBadge: document.getElementById("saved-badge"),
  thumb: document.getElementById("thumb"),
  thumbImage: document.getElementById("thumb-image"),
  thumbLetter: document.getElementById("thumb-letter"),
  siteIcon: document.getElementById("site-icon"),
  siteName: document.getElementById("site-name"),
  pageUrl: document.getElementById("page-url"),
  title: document.getElementById("title"),
  notes: document.getElementById("notes"),
  tagChips: document.getElementById("tag-chips"),
  tagEntry: document.getElementById("tag-entry"),
  tagOptions: document.getElementById("tag-options"),
  quickTags: document.getElementById("quick-tags"),
  favorite: document.getElementById("favorite"),
  status: document.getElementById("status"),
  save: document.getElementById("save"),
  remove: document.getElementById("remove"),
};

let tab = null;
let settings = null;
let existing = null;
let metadata = null;
let tags = [];

/* ------------------------------------------------------------------ */

function setStatus(message, kind = "") {
  el.status.textContent = message;
  el.status.className = `status${kind ? ` is-${kind}` : ""}`;
}

function hueFor(text) {
  let hash = 0;

  for (let index = 0; index < text.length; index += 1) {
    hash = (hash * 31 + text.charCodeAt(index)) % 360;
  }

  return hash;
}

function hostOf(url) {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url || "";
  }
}

/* <img src> can't carry an Authorization header, and the server's cached
 * previews live behind one — so a locally-cached image is fetched by hand
 * and handed to the <img> as a blob URL instead. */
async function loadAuthedImage(imgEl, absoluteUrl, apiKey) {
  try {
    const response = await fetch(absoluteUrl, {
      headers: apiKey ? { Authorization: `Bearer ${apiKey}` } : {},
    });

    if (!response.ok) return;

    imgEl.src = URL.createObjectURL(await response.blob());
    imgEl.hidden = false;
  } catch {
    /* leave the thumbnail hidden */
  }
}

function renderTags() {
  el.tagChips.innerHTML = "";

  for (const name of tags) {
    const chip = document.createElement("span");
    chip.className = "chip";
    chip.append(document.createTextNode(name));

    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "×";
    remove.setAttribute("aria-label", `Remove ${name}`);
    remove.addEventListener("click", () => {
      tags = tags.filter((item) => item !== name);
      renderTags();
    });

    chip.append(remove);
    el.tagChips.append(chip);
  }
}

function addTag(raw) {
  for (const part of String(raw).split(",")) {
    const name = part.trim().toLowerCase();

    if (name && !tags.includes(name)) tags.push(name);
  }

  renderTags();
}

el.tagEntry.addEventListener("keydown", (event) => {
  if (event.key === "Enter" || event.key === ",") {
    event.preventDefault();
    addTag(event.target.value);
    event.target.value = "";
  }

  if (event.key === "Backspace" && !event.target.value && tags.length) {
    tags.pop();
    renderTags();
  }
});

/* ------------------------------------------------------------------ */

function paintPage(url, title, site, favicon, preview) {
  const host = hostOf(url);

  el.pageUrl.textContent = url;
  el.siteName.textContent = site || host;
  el.thumb.style.setProperty("--hue", hueFor(host));
  el.thumbLetter.textContent = (site || host).charAt(0);

  if (title && !el.title.value) el.title.value = title;

  if (favicon) {
    el.siteIcon.src = favicon;
    el.siteIcon.hidden = false;
    el.siteIcon.addEventListener("error", () => {
      el.siteIcon.hidden = true;
    }, { once: true });
  }

  if (preview) {
    el.thumbImage.src = preview;
    el.thumbImage.hidden = false;
    el.thumbImage.addEventListener("error", () => {
      el.thumbImage.hidden = true;
    }, { once: true });
  }
}

function showSavedState(bookmark) {
  existing = bookmark;

  el.savedBadge.hidden = false;
  el.save.textContent = "Update";
  el.remove.hidden = false;

  if (bookmark.title) el.title.value = bookmark.title;
  if (bookmark.notes) el.notes.value = bookmark.notes;

  el.favorite.checked = Boolean(bookmark.favorite);

  // Defensive: an older or partial server response may omit tags.
  tags = [...new Set([...tags, ...(bookmark.tags || [])])];
  renderTags();

  setStatus(
    `Already saved ${new Date(bookmark.created_at).toLocaleDateString()}`
  );
}

async function loadTagSuggestions() {
  try {
    const all = await Dogear.tags();

    el.tagOptions.innerHTML = "";

    for (const tag of all) {
      const option = document.createElement("option");
      option.value = tag.name;
      el.tagOptions.append(option);
    }

    // A few one-tap shortcuts for the tags used most.
    el.quickTags.innerHTML = "";

    for (const tag of all.slice(0, 6)) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "quick-tag";
      button.textContent = `+ ${tag.name}`;
      button.addEventListener("click", () => addTag(tag.name));
      el.quickTags.append(button);
    }
  } catch {
    /* suggestions are a nicety */
  }
}

/* ------------------------------------------------------------------ */

async function start() {
  settings = await Dogear.getSettings();

  if (!settings.serverUrl) {
    el.setup.hidden = false;
    return;
  }

  el.main.hidden = false;

  const tabs = await api.tabs.query({ active: true, currentWindow: true });
  tab = tabs[0];

  if (!tab?.url) {
    setStatus("Could not read the current tab.", "error");
    el.save.disabled = true;
    return;
  }

  if (!Dogear.isSaveable(tab.url)) {
    paintPage(tab.url, tab.title, hostOf(tab.url), tab.favIconUrl, null);
    setStatus("Only ordinary http(s) pages can be saved.", "error");
    el.save.disabled = true;
    return;
  }

  paintPage(
    tab.url,
    tab.title,
    hostOf(tab.url),
    tab.favIconUrl,
    null
  );

  tags = Dogear.parseTags(settings.defaultTags);
  renderTags();

  loadTagSuggestions();

  // Read the page and check the server at the same time.
  const [pageResult, savedResult] = await Promise.allSettled([
    api.runtime.sendMessage({ type: "readPage", tab }),
    Dogear.lookup(tab.url),
  ]);

  if (pageResult.status === "fulfilled" && pageResult.value?.ok) {
    metadata = pageResult.value.result;

    paintPage(
      metadata.canonical_url || tab.url,
      metadata.title,
      metadata.site_name || hostOf(tab.url),
      metadata.favicon_url || tab.favIconUrl,
      metadata.preview_image_url
    );

    if (metadata.selection && !el.notes.value) {
      el.notes.value = metadata.selection.slice(0, 500);
    }
  }

  if (savedResult.status === "fulfilled" && savedResult.value) {
    showSavedState(savedResult.value);

    if (savedResult.value.preview_url) {
      const local = savedResult.value.preview_url.startsWith("/");
      const absolute = local
        ? `${settings.serverUrl}${savedResult.value.preview_url}`
        : savedResult.value.preview_url;

      if (local) {
        loadAuthedImage(el.thumbImage, absolute, settings.apiKey);
      } else {
        el.thumbImage.src = absolute;
        el.thumbImage.hidden = false;
      }
    }
  } else if (savedResult.status === "rejected") {
    const error = savedResult.reason;

    if (error.code === "unreachable") {
      setStatus("Server unreachable — saving will not work.", "error");
    }
  }
}

/* ------------------------------------------------------------------ */

el.save.addEventListener("click", async () => {
  el.save.disabled = true;
  setStatus(existing ? "Updating…" : "Saving…");

  // Anything still sitting in the tag box counts.
  if (el.tagEntry.value.trim()) {
    addTag(el.tagEntry.value);
    el.tagEntry.value = "";
  }

  try {
    if (existing) {
      await Dogear.update(existing.id, {
        title: el.title.value.trim(),
        notes: el.notes.value.trim() || null,
        tags,
        favorite: el.favorite.checked,
      });

      setStatus("Updated.", "success");
    } else {
      const bookmark = await Dogear.save({
        url: metadata?.canonical_url || tab.url,
        title: el.title.value.trim() || tab.title || "",
        description: metadata?.description || null,
        site_name: metadata?.site_name || null,
        preview_image_url: metadata?.preview_image_url || null,
        favicon_url: metadata?.favicon_url || tab.favIconUrl || null,
        notes: el.notes.value.trim() || null,
        tags,
        favorite: el.favorite.checked,
        ...(await Dogear.describeSource()),
      });

      showSavedState(bookmark);
      setStatus("Saved.", "success");
    }

    api.runtime.sendMessage({ type: "refreshIcon" }).catch(() => {});

    if (settings.closeAfterSave) {
      setTimeout(() => window.close(), 650);
    }
  } catch (error) {
    setStatus(error.message, "error");
  } finally {
    el.save.disabled = false;
  }
});

el.remove.addEventListener("click", async () => {
  if (!existing) return;

  el.remove.disabled = true;
  setStatus("Removing…");

  try {
    await Dogear.remove(existing.id);

    existing = null;
    el.savedBadge.hidden = true;
    el.remove.hidden = true;
    el.save.textContent = "Save page";

    setStatus("Removed from Dogear.", "success");

    api.runtime.sendMessage({ type: "refreshIcon" }).catch(() => {});
  } catch (error) {
    setStatus(error.message, "error");
  } finally {
    el.remove.disabled = false;
  }
});

document.getElementById("open-settings").addEventListener("click", () => {
  api.runtime.openOptionsPage();
  window.close();
});

document.getElementById("setup-button").addEventListener("click", () => {
  api.runtime.openOptionsPage();
  window.close();
});

document.getElementById("open-library").addEventListener("click", async () => {
  const { serverUrl } = await Dogear.getSettings();

  if (serverUrl) {
    await api.tabs.create({ url: serverUrl });
    window.close();
  } else {
    api.runtime.openOptionsPage();
  }
});

// Ctrl/Cmd+Enter saves without reaching for the mouse.
document.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    el.save.click();
  }
});

start().catch((error) => {
  setStatus(error.message || "Something went wrong.", "error");
});
