# Scholar

A browser-based study hub grounded in notes you provide. The Phase 1 app is a
static site and can be hosted directly on GitHub Pages.

## Static app (no Python required)

The five root files are the complete browser app:

- \`index.html\` — interface
- \`style.css\` — visual system
- \`app.js\` — app orchestration and the single \`generateGrounded()\` seam
- \`rag-worker.js\` — local note chunking, embeddings, and retrieval
- \`llm-worker.js\` — optional local WebLLM generation

For a local preview, run \`py -m http.server 8000\` from the repository root
and open http://localhost:8000. Keep the terminal window open while previewing.

## Optional Python tools

Python is an add-on, not a runtime requirement:

- \`tools/prep_notes.py\` cleans text/PDF extracts and exports Scholar-ready chunks.
- \`backend/main.py\` is a tiny optional FastAPI starter with \`/health\` and
  \`/parse-notes\`.

See [PYTHON_OPTIONAL.md](PYTHON_OPTIONAL.md) for installation and usage.
GitHub Pages serves the root static app; it does not execute the FastAPI service.

## Offline-first use

Scholar caches its app shell after the first successful online visit and saves your current notes on this device. Download the local embedding and tutor models once while online; supported browsers/devices can then study offline while those model assets remain stored. See [OFFLINE_FIRST.md](OFFLINE_FIRST.md) for setup steps and platform limitations.
