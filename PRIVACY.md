# Privacy policy

**Dogear** — browser extension and bookmark server.

Last updated: 17 August 2026

## The short version

Dogear does not collect, transmit, or store any personal information for
its developer. There is no analytics, no telemetry, no tracking, no error
reporting, and no account. The only server the extension ever talks to is
the one you enter in its settings, which is a server you run and control.

## What the extension sends, and where

When you save a page, the extension sends the following to **your own
server address, and nowhere else**:

- the page URL
- the page title
- the page description, as published by the page itself
- the address of the page's preview image and favicon
- any tags, notes, or favourite flag you typed in

The extension reads the content of a web page only at the moment you ask
it to save that page, and only to read the metadata the page already
publishes for link previews (`og:title`, `og:image`, `description` and
similar). It does not read, log, or transmit pages you do not save.

## What is stored on your device

Firefox's extension storage holds your server address and your
preferences (default tags, sync switches). This never leaves your browser
except as the address the extension connects to.

## What the server stores

The server keeps everything in a single SQLite database and a folder of
cached images, both on the machine you installed it on:

- the bookmarks you saved, with their titles, descriptions, tags and notes
- a downloaded copy of each preview image and favicon, so your library
  keeps working when the original site removes or blocks them
- a count of how many times you opened each bookmark

To fetch that metadata, the server requests the pages you bookmark,
directly from those sites. Those sites will see that request, in the same
way they would see your browser visiting them.

The server sends nothing to the developer. It has no outbound connections
other than fetching the pages and images you asked it to save, and — only
when a site publishes no icon of its own — a favicon lookup to Google's
public favicon service for that site's domain.

## Third parties

There are none. No advertising, no data brokers, no cloud services, no
third-party scripts in either the extension or the web interface.

## Your data

It is on your machine. Delete a bookmark from the interface, or delete the
whole database:

```bash
./scripts/uninstall.sh --purge
```

Export everything at any time from **Import & export**, in JSON or in the
standard browser bookmark format.

## Contact

Open an issue at <https://github.com/Suman2023/dogear/issues>.
