"""Self-hosted Scholar API: notebooks, source ingestion, grounded chat and podcast scripts."""
from __future__ import annotations

import json
import mimetypes
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import trafilatura
from docx import Document
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from pypdf import PdfReader

DATA_DIR = Path(os.getenv("SCHOLAR_DATA_DIR", "./data")).resolve()
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "scholar.sqlite3"
DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Scholar Private API", version="0.2.0")
origins = [x.strip() for x in os.getenv("SCHOLAR_CORS_ORIGINS", "*").split(",") if x.strip()]
app.add_middleware(
    CORSMiddleware, allow_origins=origins, allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE"], allow_headers=["*"],
)

@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=15000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def init_db() -> None:
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS notebooks(
          id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sources(
          id TEXT PRIMARY KEY, notebook_id TEXT NOT NULL REFERENCES notebooks(id) ON DELETE CASCADE,
          name TEXT NOT NULL, kind TEXT NOT NULL, path TEXT, url TEXT, status TEXT NOT NULL,
          created_at TEXT NOT NULL, error TEXT
        );
        CREATE TABLE IF NOT EXISTS chunks(
          id INTEGER PRIMARY KEY AUTOINCREMENT, source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
          notebook_id TEXT NOT NULL REFERENCES notebooks(id) ON DELETE CASCADE,
          ordinal INTEGER NOT NULL, page INTEGER, timestamp REAL, content TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS chunks_notebook_idx ON chunks(notebook_id);
        CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
          content, content='chunks', content_rowid='id', tokenize='unicode61 remove_diacritics 2'
        );
        CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
          INSERT INTO chunks_fts(rowid, content) VALUES (new.id, new.content);
        END;
        CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
          INSERT INTO chunks_fts(chunks_fts, rowid, content) VALUES('delete', old.id, old.content);
        END;
        CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN
          INSERT INTO chunks_fts(chunks_fts, rowid, content) VALUES('delete', old.id, old.content);
          INSERT INTO chunks_fts(rowid, content) VALUES (new.id, new.content);
        END;
        CREATE TABLE IF NOT EXISTS podcasts(
          id TEXT PRIMARY KEY, notebook_id TEXT NOT NULL REFERENCES notebooks(id) ON DELETE CASCADE,
          title TEXT NOT NULL, script TEXT NOT NULL, audio_path TEXT, created_at TEXT NOT NULL
        );
        """)
        c.execute("INSERT INTO chunks_fts(chunks_fts) VALUES('rebuild')")
init_db()

def now() -> str:
    return datetime.now(timezone.utc).isoformat()

def chunks(text: str, size: int = 1100, overlap: int = 160) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    out, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = text.rfind(" ", start + int(size * .65), end)
            if boundary > start:
                end = boundary
        part = text[start:end].strip()
        if part:
            out.append(part)
        if end >= len(text):
            break
        start = max(start + 1, end - overlap)
    return out

def insert_source(notebook_id: str, name: str, kind: str, text: str,
                  path: str | None = None, url: str | None = None,
                  pages: list[tuple[int | None, float | None, str]] | None = None) -> dict[str, Any]:
    source_id = str(uuid.uuid4())
    with db() as c:
        c.execute("INSERT INTO sources VALUES(?,?,?,?,?,?,?,?,NULL)",
                  (source_id, notebook_id, name, kind, path, url, "ready", now()))
        rows = pages or [(None, None, text)]
        ordinal = 0
        for page, timestamp, body in rows:
            for part in chunks(body):
                ordinal += 1
                c.execute("INSERT INTO chunks(source_id,notebook_id,ordinal,page,timestamp,content) VALUES(?,?,?,?,?,?)",
                          (source_id, notebook_id, ordinal, page, timestamp, part))
    return {"id": source_id, "name": name, "kind": kind, "chunks": ordinal, "status": "ready"}

def extract_file(path: Path, filename: str) -> tuple[str, str, list[tuple[int | None, float | None, str]]]:
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        reader = PdfReader(str(path))
        pages = [(i + 1, None, p.extract_text() or "") for i, p in enumerate(reader.pages)]
        return "\n".join(x[2] for x in pages), "pdf", pages
    if ext == ".docx":
        doc = Document(str(path))
        return "\n".join(p.text for p in doc.paragraphs), "document", []
    if ext in {".txt", ".md", ".csv", ".html", ".htm"}:
        raw = path.read_text(encoding="utf-8", errors="replace")
        if ext in {".html", ".htm"}:
            raw = trafilatura.extract(raw) or raw
        return raw, "text", []
    if ext in {".mp3", ".wav", ".m4a", ".mp4", ".mov", ".mkv", ".webm", ".aac", ".flac"}:
        media_rows = transcribe_media(path)
        transcript = "\n".join(f"[{timestamp:.1f}s] {body}" for _, timestamp, body in media_rows)
        return transcript, "video" if ext in {".mp4", ".mov", ".mkv", ".webm"} else "audio", media_rows
    raise ValueError(f"Unsupported file type: {ext or 'unknown'}")

def transcribe_media(path: Path) -> list[tuple[int | None, float | None, str]]:
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise ValueError("Audio/video transcription is unavailable. Install faster-whisper and FFmpeg.") from exc
    model_name = os.getenv("WHISPER_MODEL", "small")
    model = WhisperModel(model_name, device=os.getenv("WHISPER_DEVICE", "cpu"),
                         compute_type=os.getenv("WHISPER_COMPUTE_TYPE", "int8"))
    segments, _ = model.transcribe(str(path), vad_filter=True)
    return [(None, float(segment.start), segment.text.strip())
            for segment in segments if segment.text.strip()]

@app.get("/health")
async def health():
    return {"status": "ok", "service": "scholar-private-api", "storage": "local"}

@app.get("/api/config")
async def config():
    return {
        "provider": os.getenv("SCHOLAR_PROVIDER", "ollama"),
        "model": os.getenv("SCHOLAR_MODEL", "llama3.2"),
        "models": {
            "ollama": os.getenv("SCHOLAR_MODEL", "llama3.2"),
            "openai": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            "anthropic": os.getenv("ANTHROPIC_MODEL", "claude-3-5-haiku-latest"),
            "openai-compatible": os.getenv("OPENAI_COMPATIBLE_MODEL", ""),
        },
        "providers": {
            "ollama": {"configured": bool(os.getenv("OLLAMA_BASE_URL", "http://ollama:11434"))},
            "openai": {"configured": bool(os.getenv("OPENAI_API_KEY"))},
            "anthropic": {"configured": bool(os.getenv("ANTHROPIC_API_KEY"))},
            "openai-compatible": {"configured": bool(os.getenv("OPENAI_COMPATIBLE_BASE_URL"))},
        },
        "tts": {"configured": bool(os.getenv("TTS_BASE_URL"))},
    }

class NotebookIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)

@app.get("/api/notebooks")
async def list_notebooks():
    with db() as c:
        rows = c.execute("""SELECT n.*, COUNT(s.id) AS source_count
                            FROM notebooks n LEFT JOIN sources s ON s.notebook_id=n.id
                            GROUP BY n.id ORDER BY n.created_at DESC""").fetchall()
    return [dict(r) for r in rows]

@app.post("/api/notebooks")
async def create_notebook(payload: NotebookIn):
    nid = str(uuid.uuid4())
    with db() as c:
        c.execute("INSERT INTO notebooks VALUES(?,?,?)", (nid, payload.name.strip(), now()))
    return {"id": nid, "name": payload.name.strip()}

@app.delete("/api/notebooks/{notebook_id}")
async def delete_notebook(notebook_id: str):
    with db() as c:
        rows = c.execute("SELECT path FROM sources WHERE notebook_id=?", (notebook_id,)).fetchall()
        podcasts = c.execute("SELECT audio_path FROM podcasts WHERE notebook_id=?", (notebook_id,)).fetchall()
        result = c.execute("DELETE FROM notebooks WHERE id=?", (notebook_id,))
    for row in rows:
        if row["path"]:
            Path(row["path"]).unlink(missing_ok=True)
    for podcast in podcasts:
        if podcast["audio_path"]:
            Path(podcast["audio_path"]).unlink(missing_ok=True)
    return {"deleted": result.rowcount > 0}

@app.get("/api/notebooks/{notebook_id}/sources")
async def list_sources(notebook_id: str):
    with db() as c:
        rows = c.execute("SELECT id,name,kind,status,created_at,error FROM sources WHERE notebook_id=? ORDER BY created_at DESC",
                         (notebook_id,)).fetchall()
    return [dict(r) for r in rows]

@app.post("/api/notebooks/{notebook_id}/sources/upload")
async def upload_source(notebook_id: str, file: UploadFile = File(...)):
    with db() as c:
        if not c.execute("SELECT 1 FROM notebooks WHERE id=?", (notebook_id,)).fetchone():
            raise HTTPException(404, "Notebook not found")
    safe_name = Path(file.filename or "upload").name
    target = UPLOAD_DIR / f"{uuid.uuid4().hex}_{safe_name}"
    size = 0
    try:
        with target.open("wb") as out:
            while block := await file.read(1024 * 1024):
                size += len(block)
                if size > 500 * 1024 * 1024:
                    raise HTTPException(413, "File exceeds 500 MB limit")
                out.write(block)
        text, kind, page_rows = extract_file(target, safe_name)
        if not text.strip():
            raise ValueError("No readable text was extracted from this file.")
        return insert_source(notebook_id, safe_name, kind, text, str(target), pages=page_rows)
    except HTTPException:
        target.unlink(missing_ok=True)
        raise
    except Exception as exc:
        target.unlink(missing_ok=True)
        raise HTTPException(422, str(exc)) from exc

class WebSourceIn(BaseModel):
    url: str = Field(min_length=8, max_length=2048)

@app.post("/api/notebooks/{notebook_id}/sources/web")
async def add_web_source(notebook_id: str, payload: WebSourceIn):
    with db() as c:
        if not c.execute("SELECT 1 FROM notebooks WHERE id=?", (notebook_id,)).fetchone():
            raise HTTPException(404, "Notebook not found")
    if not payload.url.startswith(("https://", "http://")):
        raise HTTPException(422, "Only HTTP(S) URLs are supported")
    try:
        async with httpx.AsyncClient(timeout=25, follow_redirects=True) as client:
            response = await client.get(payload.url, headers={"User-Agent": "ScholarResearchBot/1.0"})
            response.raise_for_status()
        text = trafilatura.extract(response.text, url=str(response.url), include_comments=False)
        if not text:
            raise ValueError("Could not extract readable article text from this page.")
        return insert_source(notebook_id, str(response.url), "web", text, url=str(response.url))
    except Exception as exc:
        raise HTTPException(422, f"Web import failed: {exc}") from exc

@app.delete("/api/sources/{source_id}")
async def delete_source(source_id: str):
    with db() as c:
        row = c.execute("SELECT path FROM sources WHERE id=?", (source_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Source not found")
        c.execute("DELETE FROM sources WHERE id=?", (source_id,))
    if row["path"]:
        Path(row["path"]).unlink(missing_ok=True)
    return {"deleted": True}

def retrieve(notebook_id: str, query: str, limit: int = 8) -> list[dict[str, Any]]:
    """Hybrid retrieval: SQLite FTS5 BM25 with a lexical fallback."""
    terms = list(dict.fromkeys(re.findall(r"[\w-]{2,}", query.lower())))
    if not terms:
        return []
    match_query = " OR ".join('"' + term.replace('"', '""') + '"' for term in terms)
    with db() as c:
        try:
            rows = c.execute("""
                SELECT ch.id,ch.content,ch.page,ch.timestamp,s.name,s.id AS source_id,
                       bm25(chunks_fts) AS rank
                FROM chunks_fts
                JOIN chunks ch ON ch.id=chunks_fts.rowid
                JOIN sources s ON s.id=ch.source_id
                WHERE chunks_fts MATCH ? AND ch.notebook_id=?
                ORDER BY rank LIMIT ?
            """, (match_query, notebook_id, limit)).fetchall()
            return [dict(row) for row in rows]
        except sqlite3.OperationalError:
            rows = c.execute("""SELECT ch.id,ch.content,ch.page,ch.timestamp,s.name,s.id AS source_id
                                FROM chunks ch JOIN sources s ON s.id=ch.source_id
                                WHERE ch.notebook_id=?""", (notebook_id,)).fetchall()
    scored = []
    for row in rows:
        body = row["content"].lower()
        score = sum(body.count(term) for term in terms)
        if score:
            scored.append((score, dict(row)))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [item[1] for item in scored[:limit]]

async def generate(provider: str, model: str, system: str, prompt: str,
                   history: list[dict[str, str]] | None = None,
                   api_key: str | None = None) -> str:
    safe_history = [
        {"role": item["role"], "content": item["content"][:6000]}
        for item in (history or [])[-10:]
        if item.get("role") in {"user", "assistant"} and isinstance(item.get("content"), str)
    ]
    timeout = httpx.Timeout(180)
    async with httpx.AsyncClient(timeout=timeout) as client:
        if provider == "anthropic":
            key = api_key or os.getenv("ANTHROPIC_API_KEY")
            if not key:
                raise HTTPException(400, "ANTHROPIC_API_KEY is not configured.")
            resp = await client.post(os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com") + "/v1/messages",
                headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                json={"model": model or os.getenv("ANTHROPIC_MODEL", "claude-3-5-haiku-latest"),
                      "max_tokens": 1800, "system": system,
                      "messages": safe_history + [{"role": "user", "content": prompt}]})
            resp.raise_for_status()
            return "".join(x.get("text", "") for x in resp.json().get("content", []) if x.get("type") == "text")
        if provider == "openai":
            base, key = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"), api_key or os.getenv("OPENAI_API_KEY")
            default_model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        elif provider == "openai-compatible":
            base, key = os.getenv("OPENAI_COMPATIBLE_BASE_URL", ""), api_key or os.getenv("OPENAI_COMPATIBLE_API_KEY", "")
            default_model = os.getenv("OPENAI_COMPATIBLE_MODEL", "")
        else:
            base, key = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"), ""
            default_model = os.getenv("SCHOLAR_MODEL", "llama3.2")
            if not base.endswith("/v1"):
                base += "/v1"
        if provider in {"openai", "openai-compatible"} and not key:
            raise HTTPException(400, f"{provider} API key is not configured.")
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        resp = await client.post(base.rstrip("/") + "/chat/completions", headers=headers,
            json={"model": model or default_model,
                  "messages": [{"role": "system", "content": system}] + safe_history + [{"role": "user", "content": prompt}]})
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

class ChatIn(BaseModel):
    question: str = Field(min_length=1, max_length=12000)
    provider: str | None = None
    model: str | None = None
    history: list[dict[str, str]] = Field(default_factory=list, max_length=12)
    api_key: str | None = Field(default=None, max_length=512)

@app.post("/api/notebooks/{notebook_id}/chat")
async def chat(notebook_id: str, payload: ChatIn):
    with db() as c:
        if not c.execute("SELECT 1 FROM notebooks WHERE id=?", (notebook_id,)).fetchone():
            raise HTTPException(404, "Notebook not found")
    retrieval_query = payload.question + " " + " ".join(item.get("content", "")[-800:] for item in payload.history[-4:] if item.get("role") == "user")
    found = retrieve(notebook_id, retrieval_query)
    if not found:
        raise HTTPException(422, "No matching indexed source content found in this notebook yet. Add sources first.")
    context = "\n\n".join(
        f"[{x['source_id']} | {x['name']} | page={x['page']} | time={x['timestamp']}]\n{x['content']}"
        for x in found)
    system = ("You are Scholar, a careful research assistant. Answer using only the supplied notebook context. "
              "If the sources do not contain the answer, say so. Cite claims with [source-id] and include page or timestamp "
              "when available. Distinguish direct evidence from inference.")
    try:
        answer = await generate(payload.provider or os.getenv("SCHOLAR_PROVIDER", "ollama"),
                                payload.model or os.getenv("SCHOLAR_MODEL", ""), system,
                                f"NOTEBOOK SOURCES:\n{context}\n\nQUESTION:\n{payload.question}", payload.history, payload.api_key)
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"Model provider request failed: {exc}") from exc
    citations = [{"source_id": x["source_id"], "name": x["name"], "page": x["page"], "timestamp": x["timestamp"]}
                 for x in found]
    return {"answer": answer, "citations": citations, "provider": payload.provider or os.getenv("SCHOLAR_PROVIDER", "ollama"),
            "model": payload.model or os.getenv("SCHOLAR_MODEL", "")}

class PodcastIn(BaseModel):
    title: str = Field(default="Research conversation", max_length=160)
    duration_minutes: int = Field(default=8, ge=3, le=30)
    host_a: str = Field(default="Alex", max_length=40)
    host_b: str = Field(default="Sam", max_length=40)
    style: str = Field(default="curious, friendly, thoughtful", max_length=300)
    provider: str | None = None
    model: str | None = None
    voice_a: str = Field(default="af_heart", max_length=80)
    voice_b: str = Field(default="am_adam", max_length=80)
    api_key: str | None = Field(default=None, max_length=512)

@app.post("/api/notebooks/{notebook_id}/podcasts")
async def create_podcast(notebook_id: str, payload: PodcastIn):
    with db() as c:
        if not c.execute("SELECT 1 FROM notebooks WHERE id=?", (notebook_id,)).fetchone():
            raise HTTPException(404, "Notebook not found")
        rows = c.execute("SELECT name,content,page,timestamp FROM chunks WHERE notebook_id=? ORDER BY id",
                         (notebook_id,)).fetchall()
    if not rows:
        raise HTTPException(422, "Add sources before generating a podcast.")
    # Cap context while preserving excerpts from across the notebook.
    # Sample across the whole notebook rather than only the earliest imported source.
    stride = max(1, len(rows) // 36)
    excerpts = rows[::stride][:36]
    context = "\n".join(f"[{r['name']} p.{r['page'] or '-'}] {r['content']}" for r in excerpts)
    system = ("Create an accurate, engaging two-person research podcast. Use only the provided source material. "
              "Do not invent facts. Return valid JSON: {episodes:[{speaker:'A'|'B',text:'spoken line'}]}. "
              "Alternate speakers naturally, explain jargon, include a short intro and takeaway.")
    prompt = (f"Title: {payload.title}\nTarget length: about {payload.duration_minutes} minutes. "
              f"Speakers: A={payload.host_a}, B={payload.host_b}. Style: {payload.style}.\n"
              f"Sources:\n{context}")
    try:
        raw = await generate(payload.provider or os.getenv("SCHOLAR_PROVIDER", "ollama"),
                             payload.model or os.getenv("SCHOLAR_MODEL", ""), system, prompt, api_key=payload.api_key)
        match = re.search(r"\{.*\}", raw, re.S)
        if not match:
            raise ValueError("The model did not return the expected podcast script JSON.")
        script = json.loads(match.group())
        episodes = script.get("episodes", [])
        if not episodes or any(x.get("speaker") not in {"A", "B"} or not x.get("text") for x in episodes):
            raise ValueError("Podcast script was empty or had invalid speaker turns.")
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(502, f"Podcast script generation failed: {exc}") from exc
    pid = str(uuid.uuid4())
    audio_path = None
    audio_note = "Script generated. Configure TTS_BASE_URL to render the two speakers as audio."
    tts_base = os.getenv("TTS_BASE_URL", "").rstrip("/")
    if tts_base:
        podcast_dir = DATA_DIR / "podcasts"
        podcast_dir.mkdir(parents=True, exist_ok=True)
        segment_paths = []
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(180)) as client:
                for index, turn in enumerate(episodes):
                    voice = payload.voice_a if turn["speaker"] == "A" else payload.voice_b
                    endpoint = tts_base if tts_base.endswith("/v1/audio/speech") else tts_base + "/v1/audio/speech"
                    headers = {}
                    if os.getenv("TTS_API_KEY"):
                        headers["Authorization"] = "Bearer " + os.getenv("TTS_API_KEY", "")
                    response = await client.post(endpoint, headers=headers, json={
                        "model": os.getenv("TTS_MODEL", "kokoro"),
                        "voice": voice, "input": turn["text"], "response_format": "mp3"
                    })
                    response.raise_for_status()
                    segment = podcast_dir / f"{pid}_{index:04d}.mp3"
                    segment.write_bytes(response.content)
                    segment_paths.append(segment)
            concat_file = podcast_dir / f"{pid}_concat.txt"
            concat_file.write_text("".join(f"file '{p.as_posix()}'\n" for p in segment_paths), encoding="utf-8")
            final_audio = podcast_dir / f"{pid}.mp3"
            result = subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i",
                                     str(concat_file), "-c:a", "libmp3lame", "-q:a", "3", str(final_audio)],
                                    capture_output=True, text=True, timeout=300)
            if result.returncode != 0:
                raise RuntimeError(result.stderr[-1200:])
            audio_path = str(final_audio)
            audio_note = "Two-speaker audio rendered with the configured TTS service."
        except Exception as exc:
            audio_note = f"Script saved, but TTS rendering failed: {exc}"
        finally:
            for segment in segment_paths:
                segment.unlink(missing_ok=True)
            (podcast_dir / f"{pid}_concat.txt").unlink(missing_ok=True)
    with db() as c:
        c.execute("INSERT INTO podcasts VALUES(?,?,?,?,?,?)",
                  (pid, notebook_id, payload.title, json.dumps(script, ensure_ascii=False), audio_path, now()))
    return {"id": pid, "title": payload.title, "speakers": {"A": payload.host_a, "B": payload.host_b},
            "episodes": episodes, "audio_ready": bool(audio_path),
            "audio_url": f"/api/podcasts/{pid}/audio" if audio_path else None,
            "audio_note": audio_note}

@app.get("/api/podcasts/{podcast_id}/audio")
async def get_podcast_audio(podcast_id: str):
    with db() as c:
        row = c.execute("SELECT audio_path,title FROM podcasts WHERE id=?", (podcast_id,)).fetchone()
    if not row or not row["audio_path"] or not Path(row["audio_path"]).is_file():
        raise HTTPException(404, "Podcast audio is not available. Configure TTS_BASE_URL and generate it again.")
    return FileResponse(row["audio_path"], media_type="audio/mpeg",
                        filename=Path(row["audio_path"]).name)

@app.get("/api/notebooks/{notebook_id}/podcasts")
async def list_podcasts(notebook_id: str):
    with db() as c:
        rows = c.execute("SELECT id,title,created_at,(audio_path IS NOT NULL) AS audio_ready FROM podcasts WHERE notebook_id=? ORDER BY created_at DESC",
                         (notebook_id,)).fetchall()
    return [dict(r) for r in rows]
