#!/usr/bin/env python3
"""Prepare plain-text or PDF study material as Scholar-ready JSON chunks.

PDF support is optional: install pypdf (or use the companion requirements file).
No network access, API key, database, or paid service is used.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path


def read_source(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise SystemExit(
                "PDF support needs pypdf. Install it with: "
                "py -m pip install -r tools/requirements.txt"
            ) from exc
        reader = PdfReader(str(path))
        pages = []
        for number, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            if text.strip():
                pages.append(f"[Page {number}]\n{text}")
        return "\n\n".join(pages)
    return path.read_text(encoding="utf-8-sig", errors="replace")


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\u00ad", "")
    text = re.sub(r"[\t\f\v ]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def make_chunks(text: str, size: int, overlap: int) -> list[dict[str, object]]:
    if size < 1:
        raise ValueError("chunk size must be at least 1")
    if overlap < 0 or overlap >= size:
        raise ValueError("overlap must be >= 0 and smaller than chunk size")
    chunks: list[dict[str, object]] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = max(text.rfind(" ", start, end), text.rfind("\n", start, end))
            if boundary > start + int(size * 0.65):
                end = boundary
        body = text[start:end].strip()
        if body:
            chunks.append({"id": f"S{len(chunks) + 1}", "text": body})
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="UTF-8 .txt/.md or .pdf file")
    parser.add_argument("-o", "--output", type=Path, help="JSON output path (default: stdout)")
    parser.add_argument("--chunk-size", type=int, default=400)
    parser.add_argument("--overlap", type=int, default=60)
    args = parser.parse_args()

    if not args.input.is_file():
        parser.error(f"input file does not exist: {args.input}")
    try:
        cleaned = normalize_text(read_source(args.input))
        payload = {
            "source": args.input.name,
            "character_count": len(cleaned),
            "chunks": make_chunks(cleaned, args.chunk_size, args.overlap),
        }
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    rendered = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
        print(f"Wrote {len(payload['chunks'])} chunks to {args.output}", file=sys.stderr)
    else:
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
