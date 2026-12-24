# Run Scholar locally with Docker

Scholar's Docker mode adds a private API and persistent local storage to the existing browser workspace.

## 1. Start the app

```bash
cp .env.example .env
docker compose up --build -d
```

Open the API health check at http://localhost:8001/health. The existing browser UI can continue to be served locally; the API is available at port 8001.

## 2. Start local AI with Ollama

```bash
docker compose --profile local-ai up --build -d
docker exec -it scholar-ollama ollama pull llama3.2
docker exec -it scholar-ollama ollama pull nomic-embed-text
```

Set `SCHOLAR_PROVIDER=ollama` and `SCHOLAR_MODEL=llama3.2` in `.env`, then restart Scholar.\n\nFor local multi-speaker podcast audio, run a self-hosted OpenAI-compatible TTS service (for example Kokoro-FastAPI) and set `TTS_BASE_URL` to its base URL, `TTS_MODEL` to its model name, and `TTS_API_KEY` if required. Scholar sends each speaker turn separately with a distinct voice (`af_heart` and `am_adam` by default), then joins the audio segments with FFmpeg. If TTS is not configured, Scholar still generates the complete two-speaker script.

For an Ollama instance already running on the host, set `OLLAMA_BASE_URL=http://host.docker.internal:11434` (on Linux, add the host-gateway mapping if needed).

## 3. Optional hosted models

Set provider credentials in the local `.env` file:
- OpenAI: `OPENAI_API_KEY`, optional `OPENAI_BASE_URL`
- Anthropic: `ANTHROPIC_API_KEY`, optional `ANTHROPIC_BASE_URL` and `ANTHROPIC_MODEL`
- OpenAI-compatible servers: `OPENAI_COMPATIBLE_BASE_URL`, optional key and model

Never commit `.env`. API keys remain in the server environment and are not returned by the configuration endpoint.

## 4. API surface

- `GET /api/config` — active provider and configured provider names (never secrets)
- `GET/POST /api/notebooks` — create and list notebooks
- `GET/POST /api/notebooks/{id}/sources` — inspect and upload sources
- `POST /api/notebooks/{id}/sources/web` — import a web page
- `POST /api/notebooks/{id}/chat` — retrieve source excerpts and answer with citations
- `POST /api/notebooks/{id}/podcasts` — generate a two-speaker podcast script

PDF, DOCX, text, Markdown, CSV, web pages, audio, and video are accepted. Audio/video transcription uses faster-whisper and FFmpeg; the first model run may download a Whisper model. All uploaded files and SQLite data live in the `scholar_data` Docker volume.

## Privacy notes

The Ollama path can keep inference local. Hosted providers receive the prompt and retrieved source excerpts required to answer. Web import necessarily contacts the requested site. Keep the service bound to localhost or put authentication and HTTPS in front of it before exposing it to a network. This initial Docker API is intended for a trusted local machine, not an internet-facing multi-user deployment.
