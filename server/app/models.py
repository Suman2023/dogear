"""Pydantic request and response models."""

from pydantic import BaseModel, Field


class Bookmark(BaseModel):
    id: int
    url: str
    title: str
    description: str | None = None
    site_name: str | None = None
    domain: str | None = None
    preview_url: str | None = None
    favicon_url: str | None = None
    notes: str | None = None
    tags: list[str] = []
    favorite: bool = False
    archived: bool = False
    reading_time: int | None = None
    visit_count: int = 0
    last_visited_at: str | None = None
    http_status: int | None = None
    checked_at: str | None = None
    enriched: bool = False
    source_browser: str | None = None
    source_platform: str | None = None
    created_at: str
    updated_at: str | None = None


class BookmarkCreate(BaseModel):
    url: str = Field(min_length=1, max_length=10000)
    title: str = Field(default="", max_length=1000)
    description: str | None = Field(default=None, max_length=3000)
    site_name: str | None = Field(default=None, max_length=500)
    preview_image_url: str | None = Field(default=None, max_length=10000)
    favicon_url: str | None = Field(default=None, max_length=10000)
    notes: str | None = Field(default=None, max_length=10000)
    tags: list[str] = Field(default_factory=list, max_length=40)
    favorite: bool = False

    # Which browser and device this was saved from, e.g. "Zen" / "Linux".
    source_browser: str | None = Field(default=None, max_length=60)
    source_platform: str | None = Field(default=None, max_length=40)

    # When true the server fetches the page before responding, so the caller
    # gets a fully populated card straight away. The extension leaves this
    # off and lets enrichment happen in the background.
    fetch: bool = False


class BookmarkUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=1000)
    description: str | None = Field(default=None, max_length=3000)
    notes: str | None = Field(default=None, max_length=10000)
    url: str | None = Field(default=None, max_length=10000)
    tags: list[str] | None = Field(default=None, max_length=40)
    favorite: bool | None = None
    archived: bool | None = None


class BookmarkPage(BaseModel):
    items: list[Bookmark]
    total: int
    has_more: bool
    next_offset: int


class BulkAction(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=1000)
    action: str = Field(pattern="^(delete|favorite|unfavorite|archive|unarchive|add_tags|remove_tags|refresh|check)$")
    tags: list[str] = Field(default_factory=list, max_length=40)


class TagRename(BaseModel):
    name: str = Field(min_length=1, max_length=40)


class TagInfo(BaseModel):
    id: int
    name: str
    count: int


class DomainInfo(BaseModel):
    domain: str
    count: int


class ImportRequest(BaseModel):
    content: str = Field(min_length=1)
    tags: list[str] = Field(default_factory=list, max_length=40)
    fetch: bool = False


class Settings(BaseModel):
    """Appearance preferences, shared by every device."""

    theme: str | None = Field(default=None, pattern="^(auto|light|dark)$")
    scheme: str | None = Field(default=None, max_length=20)
    layout: str | None = Field(default=None, pattern="^(list|grid|compact)$")


class ImportResult(BaseModel):
    imported: int
    skipped: int
    failed: int
    total: int
