"""What a file is by its first bytes. A name says nothing about what is inside."""

# (where, the bytes there, what it is)
MARKS = (
    (0, b"\x89PNG\r\n\x1a\n", "picture"),
    (0, b"\xff\xd8\xff", "picture"),
    (0, b"GIF8", "picture"),
    (8, b"WEBP", "picture"),
    (8, b"WAVE", "media"),
    (4, b"ftyp", "media"),
    (4, b"moov", "media"),
    (0, b"fLaC", "media"),
    (0, b"OggS", "media"),
    (0, b"ID3", "media"),
    (0, b"\x1aE\xdf\xa3", "media"),  # Matroska, WebM
    (0, b"%PDF-", "document"),
    (0, b"PK\x03\x04", "document"),  # docx, epub and other zip files
    (0, b"\x7fELF", "program"),
    (0, b"MZ", "program"),
    (0, b"#!", "program"),
)
ENDINGS = {
    "picture": {"png", "jpg", "jpeg", "gif", "webp"},
    "media": {"wav", "mp3", "m4a", "aac", "flac", "ogg", "opus", "mp4", "mov", "mkv", "webm", "m4v", "avi"},
    "document": {"pdf", "docx", "epub", "odt", "pptx", "xlsx", "zip"},
}


def kind(head: bytes) -> str | None:
    """picture, media, document or program; None when these bytes say nothing."""
    return next((what for at, mark, what in MARKS if head[at : at + len(mark)] == mark), None)


def fits(name: str, head: bytes) -> bool:
    """Whether a file may be what its name says: false for a program, and for another kind than the ending stands for.
    A recording that is called .mp3 and is an .m4a passes: that is common, and the tools read both."""
    is_, ending = kind(head), name.rpartition(".")[2].lower()
    said = next((what for what, all_ in ENDINGS.items() if ending in all_), None)
    return is_ != "program" and (is_ is None or said is None or is_ == said)
