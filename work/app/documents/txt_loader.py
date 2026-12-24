def decode_text(raw: bytes) -> str:
    """Text files come in many encodings: UTF-8 (with or without a BOM), UTF-16 from Windows tools, or older
    Windows code pages. Read them all instead of failing on the first unusual character."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            pass
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def load_txt(filepath: str):
    with open(filepath, "rb") as file:
        text = decode_text(file.read())

    return {
        "type": "txt",
        "content": text,
        "metadata": {},
    }
