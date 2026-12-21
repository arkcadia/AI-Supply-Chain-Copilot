"""Markdown-aware document chunker with optional YAML frontmatter versioning metadata."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DocumentChunk:
    """Single text chunk ready for embedding and vector DB ingestion."""

    source_file: str
    title: str
    chunk_index: int
    content: str
    effective_date: str = "2025-01-01"
    superseded_by: str | None = None
    is_active: bool = True


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Extract optional leading ``---`` YAML frontmatter key/value pairs."""
    stripped = text.lstrip("\ufeff")
    if not stripped.startswith("---\n"):
        return {}, stripped

    end_idx = stripped.find("\n---", 4)
    if end_idx == -1:
        return {}, stripped

    meta_block = stripped[4:end_idx]
    body = stripped[end_idx + 4 :].lstrip("\r\n")
    meta: dict[str, str] = {}
    for line in meta_block.splitlines():
        if ":" in line:
            key, val = line.split(":", 1)
            meta[key.strip().lower()] = val.strip().strip('"').strip("'")
    return meta, body


def _extract_title(text: str, fallback: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip()
    return fallback


def chunk_markdown_document(
    source_file: str,
    text: str,
    *,
    max_chars: int = 650,
    overlap_chars: int = 100,
) -> list[DocumentChunk]:
    """Split a Markdown document along section boundaries with bounded chunk lengths."""
    meta, body = _parse_frontmatter(text)
    cleaned = body.strip()
    if not cleaned:
        return []

    effective_date = meta.get("effective_date") or "2025-01-01"
    superseded_raw = meta.get("superseded_by")
    superseded_by = superseded_raw if superseded_raw and superseded_raw.lower() != "null" else None
    is_active_raw = meta.get("is_active")
    if is_active_raw is not None:
        is_active = is_active_raw.lower() not in {"false", "0", "no"}
    else:
        is_active = superseded_by is None

    title = _extract_title(cleaned, fallback=Path(source_file).stem)

    sections: list[str] = []
    current_lines: list[str] = []
    for line in cleaned.splitlines():
        if line.startswith("## ") and current_lines:
            sections.append("\n".join(current_lines).strip())
            current_lines = [line]
        else:
            current_lines.append(line)
    if current_lines:
        sections.append("\n".join(current_lines).strip())

    raw_chunks: list[str] = []
    buffer = ""
    for section in sections:
        if not section:
            continue
        if len(section) <= max_chars:
            candidate = f"{buffer}\n\n{section}".strip() if buffer else section
            if len(candidate) <= max_chars:
                buffer = candidate
            else:
                if buffer:
                    raw_chunks.append(buffer)
                buffer = section
        else:
            if buffer:
                raw_chunks.append(buffer)
                buffer = ""
            start = 0
            step = max(1, max_chars - overlap_chars)
            while start < len(section):
                piece = section[start : start + max_chars].strip()
                if piece:
                    raw_chunks.append(piece)
                if start + max_chars >= len(section):
                    break
                start += step
    if buffer:
        raw_chunks.append(buffer)

    return [
        DocumentChunk(
            source_file=source_file,
            title=title,
            chunk_index=idx,
            content=(chunk_text if chunk_text.startswith("# ") else f"# {title}\n\n{chunk_text}"),
            effective_date=effective_date,
            superseded_by=superseded_by,
            is_active=is_active,
        )
        for idx, chunk_text in enumerate(raw_chunks)
    ]
