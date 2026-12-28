"""The shapes of what the parts of Hikma hand to one another and to the pages: names and kinds, no code.

A page reads these keys, so a key is added here first, and one that is removed breaks the type check and not a page."""

from typing import NotRequired, TypedDict


class Disk(TypedDict):
    """Bytes, counted as `df` does: the total leaves out what Linux keeps for root."""

    used: int
    free: int
    total: int


class ChatModel(TypedDict):
    """A chat model of the llama.cpp server, as the Models page lists it."""

    id: str
    status: str  # loaded, sleeping, loading, unloaded, failed, unknown
    name: str
    quant: str | None
    size: int | None
    ctx: int | str | None
    speed: float | None  # tokens a second, the median of its last answers
    vision: bool


class Claim(TypedDict):
    """A booking of the GPU (booking.py)."""

    id: str
    by: str
    why: str
    since: float
    until: float


class SavedTheme(TypedDict):
    """A person's theme and when it was last saved; nothing when they never chose one."""

    theme: dict | None
    at: float | None


class ToolRun(TypedDict):
    """One run of a tool, as the Tools page shows it."""

    id: str | None
    tool: str | None
    label: str | None
    icon: str | None
    status: str | None  # queued, running, done, failed, cancelled, interrupted
    started: float | None
    ended: float | None
    by: str | None
    progress: float | None
    text: str | None
    shown: dict | None
    detail: str | None
    resumes: int | None
    results: list[dict]
    can_resume: bool
    ask: NotRequired[dict]
    answered: NotRequired[dict]
    at: NotRequired[float]
    after: NotRequired[str]
