# Scholar Offline-First Foundation

## Product promise

Scholar should not require a paid AI API, subscription, account, or hosted inference service for everyday studying. Local models are the default. Internet is needed for the initial app/model downloads and optional updates; after those assets are available, studying can work offline on a supported device.

## Implemented in this branch

- A service worker caches Scholar's static app shell so the interface can reopen without a network connection after the first successful visit.
- A web app manifest and a small SVG app mark are included.
- The Notes editor saves its current draft in a separate IndexedDB database (`scholar-local-v1`).
- The interface reports whether the device is online or offline.
- Clear Cache now preserves the `scholar-shell-*` cache and does not delete the separate notes database or Mistake Bank.
- Existing local WebLLM generation, local embeddings/retrieval, request cancellation, source citations, and the 0.35 grounding gate remain the AI foundation.

## What offline use requires

1. Open Scholar online once from a secure origin (HTTPS or localhost).
2. Let the service worker install and cache the app shell.
3. Index notes once so the local embedding model can download.
4. Choose a local tutor tier and approve its first-time model download.
5. Keep the browser's site data and model caches. Browser storage can be cleared or evicted by the operating system, so export important notes regularly.

After setup, disconnecting from the internet should still allow the app shell, saved notes, retrieval, and local generation to work if the browser has retained the required model assets and the device supports WebGPU.

## Honest limitations

- The first app and model downloads require internet.
- WebLLM generation requires a supported browser/device with WebGPU and enough memory for the selected model.
- The current browser model cache is managed by the underlying libraries/browser. The status label reports network connectivity; it does not certify that every model is cached.
- The current retrieval and generation libraries are loaded from CDNs. The app shell is cached locally, but this branch does not yet vendor those libraries. A stricter air-gapped release should bundle and pin the dependencies.
- Browser storage is not a permanent backup. Native Android/iOS builds will need a durable native storage adapter and platform-specific model runtime before their offline guarantees can match desktop browsers.
- "Unlimited" means Scholar itself does not impose a daily question quota. Actual performance is bounded by the user's device, available memory, storage, and model licence terms.

## Preserved contracts

- Five-file core remains intact: `index.html`, `style.css`, `app.js`, `rag-worker.js`, and `llm-worker.js`.
- `generateGrounded()` remains the single generation seam.
- The 0.35 grounding threshold remains unchanged.
- `scholar-mistake-bank-v1` remains separate and untouched by Clear Cache.
- No paid API is required by this offline-first path.
