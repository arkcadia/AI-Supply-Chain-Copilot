"""Markdown-aware document chunker for supply chain SLAs, SOPs, and playbooks."""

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
    cleaned = text.strip()
    if not cleaned:
        return []

    title = _extract_title(cleaned, fallback=Path(source_file).stem)

    # Group lines by top/second-level headings so semantic sections stay coherent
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

    # Pack or split sections to respect max_chars with overlap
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
            content=(
                chunk_text if chunk_text.startswith("# ") else f"# {title}\n\n{chunk_text}"
            ),
        )
        for idx, chunk_text in enumerate(raw_chunks)
    ]
