"""Optional local helper for Scholar. The static GitHub Pages app does not call this.

Run from the repository root:
    py -m pip install -r backend/requirements.txt
    py -m uvicorn backend.main:app --reload --port 8001
"""
from __future__ import annotations

import os
import re
import unicodedata
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

app = FastAPI(title="Scholar optional tools", version="0.1.0")

# Set SCHOLAR_CORS_ORIGINS to a comma-separated allowlist when deploying.
# Local development defaults to localhost. This service is not required by Pages.
origins = [
    item.strip().rstrip("/")
    for item in os.getenv(
        "SCHOLAR_CORS_ORIGINS",
        "http://localhost:8000,http://127.0.0.1:8000",
    ).split(",")
    if item.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class ParseNotesRequest(BaseModel):
    text: str = Field(min_length=1, max_length=200_000)
    chunk_size: int = Field(default=400, ge=100, le=2000)
    overlap: int = Field(default=60, ge=0, le=500)


def clean_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).replace("\u00ad", "")
    value = re.sub(r"[\t\f\v ]+", " ", value)
    value = re.sub(r" *\n *", "\n", value)
    return re.sub(r"\n{3,}", "\n\n", value).strip()


def chunk_text(text: str, size: int, overlap: int) -> list[dict[str, Any]]:
    if overlap >= size:
        raise ValueError("overlap must be smaller than chunk_size")
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = max(text.rfind(" ", start, end), text.rfind("\n", start, end))
            if boundary > start + int(size * 0.65):
                end = boundary
        part = text[start:end].strip()
        if part:
            chunks.append({"id": f"S{len(chunks) + 1}", "text": part})
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "scholar-optional-tools"}


@app.post("/parse-notes")
async def parse_notes(payload: ParseNotesRequest) -> dict[str, Any]:
    """Normalize pasted text and return chunks. PDF extraction is in tools/prep_notes.py."""
    if payload.overlap >= payload.chunk_size:
        raise HTTPException(status_code=422, detail="overlap must be smaller than chunk_size")
    cleaned = clean_text(payload.text)
    return {
        "character_count": len(cleaned),
        "chunks": chunk_text(cleaned, payload.chunk_size, payload.overlap),
        "note": "Optional helper only; the browser app can chunk and index notes itself.",
    }
