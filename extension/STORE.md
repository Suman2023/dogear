# Publishing Dogear on addons.mozilla.org

Everything needed to get the extension listed for **Firefox desktop and
Firefox for Android**, including the exact text to paste into each field.

The extension is already built to pass review cleanly:

- `web-ext lint` reports **0 errors, 0 warnings, 0 notices**
- no minified or bundled code, so **no source code submission is required**
- no remote scripts, no `eval`, no analytics, no third-party servers
- host access is requested at runtime, not granted at install time

---

## 1. Before you upload

### Extension ID — already set

```json
"id": "{8c6040ad-f314-457a-914a-10755349e76d}"
```

A GUID, so the ID gives away nothing about who publishes it. AMO accepts
either this form or an email-shaped one like `name@yourdomain.com`; the
email form is never an address and needs no mailbox, but it does put your
domain in a public identifier.

**It can never change once published.** Changing it later creates a
separate add-on, and existing users are not carried across — so settle on
it before the first submission.

### Homepage

`manifest.json` points `homepage_url` at `https://github.com/Suman2023/dogear`. If you
later put up a page about the project, change it to that; or delete the
key entirely if you would rather not link anywhere.

### Decide your minimum Firefox version

`strict_min_version` is **142.0** for desktop and Android. That is required
by the `data_collection_permissions` key, which AMO now expects on new
submissions.

If you need to support older Firefox, you can lower it to `128.0` and
remove the `data_collection_permissions` block — but you will then have to
answer the data collection questions in the submission form instead, and
`web-ext lint` will emit a warning. Keeping 142 is the smoother path.

### Build the package

```bash
./scripts/package-extension.sh
```

This regenerates the icons, zips the extension, and runs `web-ext lint`.
It refuses to finish if the lint fails. The result is
`dist/dogear-<version>.zip`.

---

## 2. Create the listing

Go to <https://addons.mozilla.org/developers/addon/submit/distribution>
and sign in with a Firefox account.

1. **Distribution** — choose **On this site** (listed publicly). Pick
   *On your own* only if you want a self-distributed signed build.
2. **Upload** — drop in `dist/dogear-<version>.zip`.
3. **Compatibility** — tick **Firefox** and **Firefox for Android**.
   Both are supported; the manifest already declares `gecko_android`.
4. Fill in the fields below.

---

## 3. Listing fields, ready to paste

### Name (50 characters max)

```
Dogear
```

If that name is taken, `Dogear Bookmarks` also fits.

### Add-on URL slug

```
dogear
```

### Summary (250 characters max)

```
Save pages to a bookmark server you run yourself. Dogear grabs the title, description and preview image, keeps a local copy of every thumbnail, and syncs your Firefox bookmarks. Your reading list stays on your own machine.
```

*(223 characters.)*

### Description

Markdown is not supported; AMO accepts a limited set of HTML tags. Plain
text with blank lines between paragraphs works everywhere.

```
Dogear saves the pages you want to keep to a bookmark server that runs on your own machine. Nothing is sent to anyone else.

Click the toolbar button and the current page is filed away with its title, description, preview image and favicon already filled in. Add tags and a note before saving if you want to find it again by topic rather than by memory.

WHAT IT DOES

• Saves the page you are looking at in one click, on desktop and on Android.
• Reads the page's own metadata, so cards show a real preview image and summary.
• Shows a checkmark on the toolbar icon when the page is already saved, so you never save the same thing twice.
• Tag as you save, with suggestions from the tags you already use.
• Add a private note, or select text on the page and save it as the note.
• Right-click any link to save it without opening it.
• Mirrors bookmarks you star in Firefox to your server automatically, tagged with the folder you filed them under.
• Pushes your entire existing Firefox bookmark library to the server in one go.
• Keyboard shortcuts for saving without touching the mouse.

YOU NEED YOUR OWN SERVER

Dogear is the browser half of a two-part tool. It speaks a small, open HTTP protocol, documented in full at:

https://github.com/Suman2023/dogear/blob/main/API.md

Any server that implements it works. The same repository also has a ready-to-run reference server — a lightweight open source option you can set up on a spare machine, a home server, or a Raspberry Pi in a few minutes, storing bookmarks in a single SQLite file and keeping its own copy of every preview image so links never go blank:

https://github.com/Suman2023/dogear

Use that one, or point this extension at a server you write yourself against the protocol above — either way, once it's running, enter its address and, if it requires one, an access key in this extension's settings.

PRIVACY

This extension talks to one server: the one you enter in settings. It has no analytics, no telemetry, and no connection to the developer. It cannot read pages you do not save, because it only reads the page when you ask it to.
```

### Category

- Firefox: **Bookmarks** (secondary: *Other*)
- Firefox for Android: **Bookmarks**

### Tags (up to 10, chosen from AMO's list)

```
bookmarks, productivity, self-hosted, sync, privacy
```

### Support email — optional, leave it blank

You do not need an email address to publish. This field is optional, and
anything you put here is shown publicly on the listing.

Mozilla contacts you about the review, and about any policy issues,
through **the email on your Firefox Account** — which is a separate thing
from this field and is never shown to users. So you can safely leave the
public support email empty and fill in a support site instead.

### Support site

```
https://github.com/Suman2023/dogear/issues
```

The repository issues page: it gives users somewhere to report problems
without you needing a public mailbox.

### License

Select **Mozilla Public License 2.0** from the dropdown — that is what
the `LICENSE` file in the repository root already contains.

### Privacy policy — required

Because the extension transmits URLs to a server, fill this in. Paste
`PRIVACY.md` from the repo root, or this short version:

```
Dogear does not collect, transmit or store any personal information for the developer.

The extension communicates with exactly one server: the address you enter in its settings. That server is one you run and control. When you save a page, the extension sends that page's URL, title, description, preview image address and any tags or notes you typed to your own server, and nothing else.

The extension stores your server address, access key and preferences locally in Firefox using the storage API. The access key is sent as a request header to your own server, to prove requests come from you, and nowhere else. No analytics, telemetry, tracking or error reporting is included. No data is sent to the developer or to any third party. The extension requires no account.

The extension reads the content of a page only at the moment you ask it to save that page, and only to read the metadata the page already publishes for link previews.
```

---

## 4. Screenshots

AMO shows up to 10. PNG or JPG; **1280×800** is the recommended size.
Take these from a real session with data in it:

| # | Shot | Caption |
|---|------|---------|
| 1 | The popup over an article, tags filled in | "Save the page you are on, with tags and a note" |
| 2 | Toolbar icon showing the saved checkmark | "The icon tells you when a page is already saved" |
| 3 | The web library, grid view | "Your library, with real preview images" |
| 4 | Library filtered by a tag | "Find things again by topic" |
| 5 | The library on a phone-width screen | "Works on your phone too" |
| 6 | The settings page with sync switched on | "Mirror your Firefox bookmarks automatically" |

To capture the library at listing size:

```bash
./scripts/dev.sh                     # then, in another terminal
python3 scripts/seed.py              # give it something to show
chromium --headless --window-size=1280,800 \
  --screenshot=shot.png http://127.0.0.1:8000/
```

---

## 5. Notes for the reviewer

There is a box called **"Notes to Reviewer"**. Filling it in properly is
the single biggest thing you can do to avoid a slow review, because a
reviewer who cannot test the extension will reject it. Paste this:

```
Thanks for reviewing.

WHAT THIS EXTENSION DOES
Dogear saves the current page to a self-hosted bookmark server that the user runs themselves. The extension is a generic HTTP client for a small, documented protocol (API.md in the repository) — it has no dependency on any particular server implementation. For convenience there is also a reference server, a small Python application in the same repository, which is what these notes use for testing below.

HOW TO TEST IT WITHOUT RUNNING THE SERVER
The extension can be exercised without any server:
1. Install it and open the toolbar popup on any ordinary web page.
2. It will show "Connect your server" and offer to open its settings.
This confirms the permission flow and the popup UI.

HOW TO TEST IT FULLY
The server is a single Python process with no external services:
    git clone https://github.com/Suman2023/dogear.git
    cd <repo>
    ./scripts/dev.sh
It listens on http://127.0.0.1:8000 and needs no account. On first run it generates a random access key and writes it to server/data/.api_key — read it with `cat server/data/.api_key`. Enter the server address and that key in the extension's settings, click "Save and connect", grant the host permission when Firefox asks, then click the toolbar button on any page.

ABOUT THE PERMISSIONS
- storage: saves the user's server address, access key and preferences.
- activeTab + scripting: reads the current page's <meta> tags (og:title, og:image, description) so the saved bookmark has a title and preview. Injection happens only in response to the user clicking the toolbar button or a context menu item. The injected function is collectMetadata() at the top of background.js; it reads metadata and the current text selection, and sends nothing anywhere by itself.
- tabs: needed to read the active tab's URL so the toolbar icon can show whether the page is already saved.
- bookmarks: powers the two optional sync features — mirroring newly starred Firefox bookmarks to the user's server, and the "Push all bookmarks" button on the settings page. Both are user-controlled and off unless enabled.
- contextMenus: the "Save this page" / "Save link" right-click entries.
- notifications: the keyboard shortcut and the context menu entries save without opening any UI, so a notification is the only way to report the result — in particular a failure, such as the server being unreachable.
- optional_host_permissions "*://*/*": requested at runtime, never at install. The user is prompted only for the origin of the server address they typed, e.g. http://192.168.1.20:8000/*. The extension never requests access to all sites in practice; the broad pattern exists only because the server address is not known ahead of time.

DATA HANDLING
No analytics, no telemetry, no remote code, no eval, no third-party endpoints. The only network destination is the server address the user enters, and the only credential involved is an access key the user pastes in from their own server — sent as a request header to that same server, never anywhere else. Source is unminified and unbundled, so no source code submission should be needed.
```

The repository URL above is already correct — paste as is.

---

## 6. Android compatibility

Firefox for Android does not run every extension. Dogear is built for it:

- `browser_specific_settings.gecko_android` is declared, which is what
  makes AMO offer the Android checkbox.
- The popup CSS is fluid — Android opens the popup as a full screen page
  rather than a small panel, and the layout expands to fill it.
- Every API that Android does not implement is wrapped in a guard:
  `contextMenus`, `commands`, `notifications` and per-tab
  `action.setIcon` all fail softly. On Android you get a badge instead of
  a per-tab icon.
- `options_ui.open_in_tab` is `true`, because the embedded options panel
  is awkward on a phone.

**Testing on a real phone** before you publish:

```bash
# once, on your machine
npm install --global web-ext

# with the phone connected over USB and USB debugging on
web-ext run --target=firefox-android \
  --android-device=<device id from `adb devices`> \
  --source-dir extension
```

If you do not have a device handy, Firefox for Android's Nightly build
lets you install any add-on from a custom collection, which is the usual
way people test before listing.

---

## 7. After you submit

- **Automated validation** runs immediately. With a clean `web-ext lint`
  this passes in under a minute.
- **Listing on AMO** happens right after validation. The add-on is
  downloadable straight away in most cases.
- **Human review** happens afterwards, usually within a few days. Because
  this extension requests `bookmarks` and `tabs`, expect it to be looked
  at by a person rather than auto-approved. The reviewer notes above
  address exactly what they will ask about.
- If something is rejected, you get a specific reason by email. Fix it,
  bump `"version"` in `manifest.json`, re-run
  `./scripts/package-extension.sh`, and upload the new zip as a new
  version.

### Shipping an update

1. Bump `"version"` in `manifest.json` (AMO refuses a version it has seen).
2. `./scripts/package-extension.sh`
3. Upload at *Manage Status & Versions → Upload a New Version*.
4. Write release notes — users see these in the add-ons manager.

---

## 8. Self-distribution instead

If you would rather not list publicly but still want a signed build that
installs permanently in release Firefox, choose **"On your own"** at the
distribution step. AMO signs the zip and hands it back as an `.xpi` you
can host anywhere. It is still reviewed, but it does not appear in search.

For quick local testing with no signing at all, use `about:debugging` →
*This Firefox* → *Load Temporary Add-on* → pick
`extension/manifest.json`. Temporary add-ons are removed when Firefox
closes.
