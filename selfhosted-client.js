const API = window.SCHOLAR_API_URL || "http://127.0.0.1:8001";
const $ = (id) => document.getElementById(id);
const mapKey = "scholar-server-notebook-map-v1";
let serverMap = {};
try { serverMap = JSON.parse(localStorage.getItem(mapKey) || "{}"); } catch {}
let activeServerNotebook = null;
const chatHistoryByNotebook = new Map();

async function api(path, options = {}) {
  const response = await fetch(API + path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || data.message || response.statusText);
  return data;
}
function saveMap() { localStorage.setItem(mapKey, JSON.stringify(serverMap)); }
async function ensureNotebook(localId) {
  if (serverMap[localId]) { activeServerNotebook = serverMap[localId]; return activeServerNotebook; }
  const name = $("activeNotebookTitle")?.textContent?.trim() || "My notebook";
  const created = await api("/api/notebooks", {
    method: "POST", headers: {"Content-Type":"application/json"},
    body: JSON.stringify({name})
  });
  serverMap[localId] = created.id; saveMap();
  activeServerNotebook = created.id;
  return created.id;
}
function localNotebookId() {
  const match = Object.keys(serverMap).find(k => k === window.scholarCurrentNotebookId);
  return match || document.querySelector(".app-main")?.classList.contains("notebook-open") ? (window.scholarCurrentNotebookId || "notebook-default") : "notebook-default";
}
function addSourceControls() {
  const drawer = document.querySelector("#notesDrawer .drawer-content");
  if (!drawer || $("scholarUploadInput")) return;
  const block = document.createElement("section");
  block.className = "scholar-import-tools";
  block.innerHTML = `
    <div class="import-divider"></div>
    <p class="eyebrow">IMPORT SOURCES</p>
    <label class="button quiet full" for="scholarUploadInput">＋ Upload PDF, audio, video or document</label>
    <input id="scholarUploadInput" type="file" accept=".pdf,.docx,.txt,.md,.csv,.html,.htm,.mp3,.wav,.m4a,.mp4,.mov,.mkv,.webm,.aac,.flac" multiple hidden>
    <div class="web-import-row"><input id="scholarWebUrl" type="url" placeholder="Paste a web page URL"><button id="scholarAddWeb" class="button quiet small" type="button">Add URL</button></div>
    <p id="scholarImportStatus" class="helper" aria-live="polite">Imported sources are stored in your local Docker volume.</p>
    <div id="scholarSourceList" class="scholar-source-list"></div>
    <div class="scholar-podcast-settings">
      <p class="eyebrow">PODCAST STUDIO</p>
      <div class="web-import-row"><input id="scholarPodcastTitle" value="Research conversation" aria-label="Podcast title"></div>
      <div class="web-import-row"><input id="scholarHostA" value="Alex" aria-label="First speaker"><input id="scholarVoiceA" value="af_heart" aria-label="First voice"></div>
      <div class="web-import-row"><input id="scholarHostB" value="Sam" aria-label="Second speaker"><input id="scholarVoiceB" value="am_adam" aria-label="Second voice"></div>
      <label class="helper" for="scholarDuration">Duration <select id="scholarDuration"><option value="5">5 minutes</option><option value="8" selected>8 minutes</option><option value="12">12 minutes</option><option value="20">20 minutes</option></select></label>
      <textarea id="scholarPodcastStyle" rows="2" placeholder="Podcast style: curious, friendly, thoughtful">curious, friendly, thoughtful</textarea>
    </div>
    <button id="scholarPodcastBtn" class="button quiet full" type="button">✦ Generate two-speaker podcast</button>
    <div id="scholarPodcastOutput" class="scholar-podcast-output" hidden></div>`;
  drawer.append(block);
  $("scholarUploadInput").addEventListener("change", uploadFiles);
  $("scholarAddWeb").addEventListener("click", addWebSource);
  $("scholarPodcastBtn").addEventListener("click", generatePodcast);
}
async function indexPastedNotes(event) {
  event.preventDefault(); event.stopImmediatePropagation();
  const text = $("notesInput")?.value?.trim();
  if (!text) { status("Paste or write some notes first."); return; }
  const button = $("indexBtn"); button.disabled = true;
  try {
    const notebook = await ensureNotebook(window.scholarCurrentNotebookId || "notebook-default");
    const form = new FormData();
    form.append("file", new Blob([text], {type:"text/plain"}), "pasted-notes.txt");
    await api("/api/notebooks/" + notebook + "/sources/upload", {method:"POST", body:form});
    status("Your notes were saved to this private notebook and indexed.");
    await refreshSources();
  } catch (e) { status("Could not index notes: " + e.message); }
  finally { button.disabled = false; }
}
function addProviderControls() {
  const topbar = document.querySelector(".topbar-actions");
  if (!topbar || $("scholarProvider")) return;
  const wrap = document.createElement("label");
  wrap.className = "scholar-provider-control";
  wrap.innerHTML = `AI <select id="scholarProvider"><option value="ollama">Ollama</option><option value="openai">OpenAI</option><option value="anthropic">Anthropic</option><option value="openai-compatible">OpenAI-compatible</option></select><input id="scholarModel" aria-label="Model name" placeholder="Model name" value="llama3.2"><input id="scholarApiKey" type="password" autocomplete="off" aria-label="Provider API key for this session" placeholder="API key (optional)">`;
  topbar.prepend(wrap);
  api("/api/config").then(config => {
    $("scholarProvider").value = config.provider || "ollama";
    $("scholarModel").value = config.models?.[$("scholarProvider").value] || config.model || "";
    $("scholarProvider").addEventListener("change", () => {
      $("scholarModel").value = config.models?.[$("scholarProvider").value] || "";
      if ($("scholarProvider").value === "ollama") $("scholarApiKey").value = "";
    });
  }).catch(() => {
    $("scholarProvider").addEventListener("change", () => {
      $("scholarModel").value = $("scholarProvider").value === "ollama" ? "llama3.2" : "";
      if ($("scholarProvider").value === "ollama") $("scholarApiKey").value = "";
    });
  });
}
async function refreshSources() {
  if (!activeServerNotebook) return;
  const items = await api(`/api/notebooks/${activeServerNotebook}/sources`);
  const list = $("scholarSourceList");
  if (!list) return;
  list.innerHTML = items.length ? items.map(s => `<div class="scholar-source-row"><span>${escapeText(s.name)}</span><small>${escapeText(s.kind)} · ${escapeText(s.status)}</small><button type="button" data-delete-source="${s.id}" aria-label="Remove ${escapeText(s.name)}">×</button></div>`).join("") : "<p class='helper'>No imported files yet.</p>";
  list.querySelectorAll("[data-delete-source]").forEach(btn => btn.addEventListener("click", async () => {
    try { await api("/api/sources/" + btn.dataset.deleteSource, {method:"DELETE"}); await refreshSources(); }
    catch (e) { status(e.message); }
  }));
}
function escapeText(value) {
  return String(value).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}
function status(message) { const el = $("scholarImportStatus"); if (el) el.textContent = message; }
async function uploadFiles(event) {
  const files = [...event.target.files];
  if (!files.length) return;
  try {
    const localId = window.scholarCurrentNotebookId || "notebook-default";
    const notebook = await ensureNotebook(localId);
    for (const file of files) {
      status("Importing " + file.name + "…");
      const form = new FormData(); form.append("file", file);
      await api(`/api/notebooks/${notebook}/sources/upload`, {method:"POST", body:form});
    }
    status(files.length + " source(s) imported and indexed.");
    await refreshSources();
  } catch (e) { status("Import failed: " + e.message); }
  event.target.value = "";
}
async function addWebSource() {
  const input = $("scholarWebUrl");
  if (!input.value.trim()) return;
  try {
    const notebook = await ensureNotebook(window.scholarCurrentNotebookId || "notebook-default");
    status("Importing web page…");
    await api(`/api/notebooks/${notebook}/sources/web`, {
      method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({url:input.value.trim()})
    });
    input.value = ""; status("Web page imported and indexed."); await refreshSources();
  } catch (e) { status("Import failed: " + e.message); }
}
function renderAnswer(answer, citations) {
  const output = $("answerOutput");
  output.replaceChildren();
  const article = document.createElement("article");
  article.className = "scholar-server-answer";
  const body = document.createElement("p");
  body.textContent = answer;
  article.append(body);
  const refs = document.createElement("div");
  refs.className = "scholar-server-citations";
  refs.textContent = "Retrieved sources: " + citations.map(c => {
    const location = c.page ? "p. " + c.page : (c.timestamp != null ? Math.floor(c.timestamp / 60) + ":" + String(Math.floor(c.timestamp % 60)).padStart(2, "0") : "");
    return c.name + (location ? " · " + location : "") + " [" + String(c.source_id).slice(0, 8) + "]";
  }).join("; ");
  article.append(refs); output.append(article);
}
async function askServer(event) {
  event.preventDefault(); event.stopImmediatePropagation();
  const question = $("questionInput")?.value?.trim();
  if (!question) return;
  const button = $("askBtn"); button.disabled = true;
  $("answerState").textContent = "SEARCHING YOUR NOTEBOOK";
  try {
    const localId = window.scholarCurrentNotebookId || "notebook-default";
    const notebook = await ensureNotebook(localId);
    const history = chatHistoryByNotebook.get(localId) || [];
    const result = await api(`/api/notebooks/${notebook}/chat`, {
      method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({question, provider:$("scholarProvider").value, model:$("scholarModel").value.trim(), history, api_key:$("scholarApiKey").value.trim() || null})
    });
    history.push({role:"user", content:question}, {role:"assistant", content:result.answer});
    chatHistoryByNotebook.set(localId, history.slice(-12));
    renderAnswer(result.answer, result.citations || []);
    $("answerState").textContent = "ANSWERED FROM YOUR SOURCES";
    $("questionInput").value = "";
    await refreshSources();
  } catch (e) {
    $("answerState").textContent = "COULD NOT ANSWER";
    renderAnswer(e.message, []);
  } finally { button.disabled = false; }
}
async function generatePodcast() {
  const btn = $("scholarPodcastBtn"); btn.disabled = true; btn.textContent = "Preparing conversation…";
  try {
    const notebook = await ensureNotebook(window.scholarCurrentNotebookId || "notebook-default");
    const result = await api(`/api/notebooks/${notebook}/podcasts`, {
      method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({
        title:$("scholarPodcastTitle").value.trim() || "Research conversation",
        duration_minutes:Number($("scholarDuration").value),
        host_a:$("scholarHostA").value.trim() || "Alex",
        host_b:$("scholarHostB").value.trim() || "Sam",
        voice_a:$("scholarVoiceA").value.trim() || "af_heart",
        voice_b:$("scholarVoiceB").value.trim() || "am_adam",
        style:$("scholarPodcastStyle").value.trim(),
        provider:$("scholarProvider").value, model:$("scholarModel").value.trim(),
        api_key:$("scholarApiKey").value.trim() || null
      })
    });
    const box = $("scholarPodcastOutput"); box.hidden = false; box.replaceChildren();
    const heading = document.createElement("h3"); heading.textContent = result.title; box.append(heading);
    for (const turn of result.episodes) {
      const p = document.createElement("p"); p.textContent = (turn.speaker === "A" ? $("scholarHostA").value.trim() : $("scholarHostB").value.trim()) + ": " + turn.text; box.append(p);
    }
    if (result.audio_ready && result.audio_url) {
      const player = document.createElement("audio"); player.controls = true; player.preload = "metadata";
      player.src = API + result.audio_url; player.style.width = "100%"; box.append(player);
    }
    const note = document.createElement("small"); note.textContent = result.audio_note; box.append(note);
  } catch (e) { status("Podcast failed: " + e.message); }
  finally { btn.disabled = false; btn.textContent = "✦ Generate two-speaker podcast"; }
}
function boot() {
  addSourceControls(); addProviderControls();
  const form = $("questionForm");
  if (form) form.addEventListener("submit", askServer, true);
  if ($("indexBtn")) $("indexBtn").addEventListener("click", indexPastedNotes, true);
  const back = $("backToLibrary");
  if (back) back.addEventListener("click", () => { activeServerNotebook = null; }, true);
}
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
else boot();
