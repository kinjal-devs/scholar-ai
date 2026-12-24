# Scholar's optional Python sidekick

Scholar remains a five-file static browser app at the repository root:
\`index.html\`, \`style.css\`, \`app.js\`, \`rag-worker.js\`, and \`llm-worker.js\`.
GitHub Pages serves those files directly. It does not run Python, and the app does
not need a Python server, account, database, or API key for its Phase 1 workflow.

## 1. Prepare text or PDF notes locally

From the repository root in PowerShell:

\`\`\`powershell
py -m pip install -r tools/requirements.txt
py tools/prep_notes.py ".\\path\\to\\handout.pdf" -o ".\\prepared-notes.json"
\`\`\`

For plain text or Markdown, pypdf is not needed:

\`\`\`powershell
py tools/prep_notes.py ".\\path\\to\\notes.txt" -o ".\\prepared-notes.json"
\`\`\`

The output is UTF-8 JSON containing a source filename, character count, and
Scholar-style \`S1\`, \`S2\`… chunks. Defaults are 400 characters with 60 characters
of overlap. Adjust with \`--chunk-size\` and \`--overlap\`. Scanned/image-only PDFs
need OCR first; this small utility does not perform OCR.

## 2. Optional local FastAPI helper

This is a starter for future integrations, not a dependency of the web app:

\`\`\`powershell
py -m pip install -r backend/requirements.txt
$env:SCHOLAR_CORS_ORIGINS = "http://localhost:8000"
py -m uvicorn backend.main:app --reload --port 8001
\`\`\`

Check \`http://localhost:8001/health\`. Send text to \`POST /parse-notes\`:

\`\`\`json
{
  "text": "Paste study notes here.",
  "chunk_size": 400,
  "overlap": 60
}
\`\`\`

The route returns normalized text chunks. PDF extraction remains in the local
CLI utility. The endpoint is deliberately a stub: no provider calls, API keys,
accounts, analytics, persistence, or database are included.

## 3. How the browser app stays standalone

- \`app.js\` continues to call its single \`generateGrounded()\` seam, which currently
  forwards requests to the local \`llm-worker.js\` WebLLM worker.
- Retrieval and citations remain in \`rag-worker.js\`; Python is not in that path.
- The Mistake Bank uses its own localStorage key
  (\`scholar-mistake-bank-v1\`). Clear Cache targets model/browser caches only and
  does not remove that key.
- GitHub Pages does not support running FastAPI. Deploy the root static app as
  usual; run \`backend/main.py\` only on a separate optional host or on your PC.
- Phase 2 BYOK/provider integration is intentionally not implemented here.
  If added later, put the adapter behind \`generateGrounded()\`; never put a
  secret API key in browser JavaScript.

## Scope and limitations

The PDF utility extracts selectable text with pypdf. It does not OCR scanned
pages, parse complex slide layouts, or upload documents anywhere. The FastAPI
service is a local development scaffold and should receive authentication,
request limits, and production CORS review before public deployment.
