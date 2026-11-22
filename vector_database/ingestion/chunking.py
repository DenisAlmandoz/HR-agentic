def chunk_text(text: str, max_chars: int = 1200, overlap: int = 150) -> list[str]:
    if max_chars <= 0:
        msg = "max_chars must be positive"
        raise ValueError(msg)
    overlap = max(0, min(overlap, max_chars // 2))

    words = text.split()
    if not words:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(words):
        current: list[str] = []
        length = 0
        while start < len(words):
            word_length = len(words[start]) + (1 if current else 0)
            if current and length + word_length > max_chars:
                break
            current.append(words[start])
            length += word_length
            start += 1
        chunks.append(" ".join(current))
        if start >= len(words):
            break
        back = 0
        back_length = 0
        while back < len(current) - 1 and back_length < overlap:
            back_length += len(current[-back - 1]) + 1
            back += 1
        start -= back
    return chunks
