# Run Scholar locally with Docker

Scholar combines the existing browser workspace with a private FastAPI service. Uploaded source files, extracted text, the SQLite database and generated podcast audio are stored in the persistent `scholar_data` Docker volume.

## Requirements

- Docker Desktop with Docker Compose
- Python 3.10+ on the host (only to serve the static browser UI)
- Enough memory and disk for the Ollama model and optional Whisper transcription model

## 1. Configure

Copy the example environment file:

```powershell
Copy-Item .env.example .env
```

Edit `.env`. Keep API keys in this local file; never commit it.

## 2. Start Scholar and local Ollama

```powershell
docker compose --profile local-ai up --build -d
docker exec -it scholar-ollama ollama pull llama3.2
```

Optional: pull a second model for embeddings if you later enable a vector index:

```powershell
docker exec -it scholar-ollama ollama pull nomic-embed-text
```

The current search uses SQLite FTS5 BM25 full-text retrieval with a lexical fallback; it does not yet call the embedding model.

## 3. Open the browser workspace

From the repository folder, run this in a separate PowerShell window:

```powershell
py -m http.server 8000
```

Open:

- Scholar UI: http://localhost:8000
- API health: http://localhost:8001/health
- API docs: http://localhost:8001/docs

Docker binds the API and Ollama ports to localhost by default.

## 4. Choose an AI provider

The provider selector and model field are in the Scholar top bar. You can enter an API key in the password field for the current browser session, or set the corresponding environment variable in `.env`. Session-entered keys are sent only with the local API request and are not written to browser storage or the server database. Clear the field when you switch back to a local provider.

| Provider | Environment variables |
|---|---|
| Ollama | `OLLAMA_BASE_URL`, `SCHOLAR_MODEL` |
| OpenAI | Session API key or `OPENAI_API_KEY`; optional `OPENAI_BASE_URL`, `OPENAI_MODEL` |
| Anthropic | Session API key or `ANTHROPIC_API_KEY`; optional `ANTHROPIC_BASE_URL`, `ANTHROPIC_MODEL` |
| OpenAI-compatible | Session API key or `OPENAI_COMPATIBLE_API_KEY`; configure `OPENAI_COMPATIBLE_BASE_URL`, optional `OPENAI_COMPATIBLE_MODEL` |

For Ollama running inside Compose, keep `OLLAMA_BASE_URL=http://ollama:11434`. For Ollama running directly on the Windows host, use `http://host.docker.internal:11434`.

After editing `.env`, restart the API:

```powershell
docker compose --profile local-ai up -d --force-recreate scholar
```

## 5. Import and chat

Open a notebook, then use its Sources panel to:

- Paste notes and choose **Index notes**
- Upload PDF, DOCX, TXT, Markdown, CSV, HTML, audio or video
- Import a public web page by URL

Audio/video transcription uses faster-whisper and FFmpeg. The first transcription may download the configured Whisper model. Scanned PDFs need OCR; OCR is not included in this initial version.

Ask questions in the notebook chat. Scholar retrieves passages from that notebook only and includes source identifiers and page metadata in the answer context.

## 6. Generate podcasts

Open the Podcast Studio in the Sources panel. Set the episode title, speaker names, voices, duration and conversation style.

Scholar always generates a two-speaker script. To render audio, configure an OpenAI-compatible local TTS service such as Kokoro-FastAPI:

- Set `TTS_BASE_URL` to the TTS service base URL.
- Set `TTS_MODEL` and optional `TTS_API_KEY`.
- Choose voice IDs supported by your TTS server.

If TTS runs on the Windows host, the container can usually reach it at `http://host.docker.internal:<port>`. Audio segments are joined with FFmpeg and stored in the Docker volume.

## Data and privacy

- Notebook records, source chunks, uploads and podcast audio persist in `scholar_data`.
- Ollama inference can stay on your machine.
- Hosted providers receive the question and retrieved source excerpts needed to answer.
- Web import contacts the URL you submit.
- API keys are read from the container environment and are never returned by `/api/config`.
- This initial service has no user authentication. Keep it on localhost; do not expose it to the public internet.

## Current limitations

- Retrieval is full-text BM25, not embedding-based semantic vector search yet.
- Scanned PDF OCR is not included.
- Browser-local notebook metadata and server notebook records are bridged by a browser-side ID map; this is an early integration.
- Podcast audio requires a separately running compatible TTS service.
- Authentication, multi-user permissions, backup/restore UI and automated end-to-end tests remain future work.

## Useful commands

```powershell
docker compose --profile local-ai logs -f scholar
docker compose --profile local-ai ps
docker compose down
```

To remove all stored notebooks, sources, uploads, models and podcasts, delete the Docker volumes explicitly. This is destructive.
