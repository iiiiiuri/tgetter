const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

const state = {
  category: "all",
  offset: 0,
  hits: [],
  total: 0,
  relation: "eq",
  query: "",
  settings: null,
  qbit: null,
  sending: null,
  catalog: { categories: [], sources: [] },
  queue: [],
};

function toast(message, error = false) {
  const el = $("#toast");
  el.textContent = message;
  el.classList.toggle("is-error", error);
  el.classList.remove("hidden");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.add("hidden"), 2800);
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = data.detail;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((item) => item.msg || item).join(" ")
          : res.statusText;
    throw new Error(message || "Falha na API");
  }
  return data;
}

function humanSize(bytes) {
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = Number(bytes) || 0;
  let i = 0;
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024;
    i += 1;
  }
  const digits = value >= 10 || i === 0 ? 0 : 1;
  return `${value.toFixed(digits)} ${units[i]}`;
}

function timeAgo(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  const delta = (Date.now() - date.getTime()) / 1000;
  if (Number.isNaN(delta)) return "";
  if (delta < 90) return "agora";
  if (delta < 3600) return `${Math.floor(delta / 60)} min`;
  if (delta < 86400) return `${Math.floor(delta / 3600)} h`;
  if (delta < 86400 * 40) return `${Math.floor(delta / 86400)} d`;
  return date.toLocaleDateString("pt-BR");
}

function go(view) {
  $$(".view").forEach((el) => el.classList.toggle("is-active", el.dataset.view === view));
  $$(".dock button").forEach((el) => el.classList.toggle("is-active", el.dataset.go === view));
  if (view === "queue") loadQueue();
  if (view === "settings") fillSettings();
}

function setPill(ok, label) {
  const pill = $("#qbit-pill");
  pill.classList.toggle("is-ok", ok);
  pill.classList.toggle("is-bad", !ok);
  pill.textContent = label;
}

async function refreshStatus() {
  const data = await api("/api/qbit/status");
  state.qbit = data;
  if (data.ok) {
    setPill(true, `qBit ${data.version}`);
    const list = $("#qbit-cats");
    list.innerHTML = (data.categories || [])
      .map((name) => `<option value="${escapeHtml(name)}"></option>`)
      .join("");
  } else {
    setPill(false, "qBit off");
  }
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function renderCats(categories) {
  $("#cats").innerHTML = categories
    .map(
      (cat) =>
        `<button class="chip${cat.id === state.category ? " is-on" : ""}" type="button" data-cat="${cat.id}">${escapeHtml(cat.label)}</button>`
    )
    .join("");
}

function sortedHits() {
  const mode = $("#sort").value;
  const hits = [...state.hits];
  hits.sort((a, b) => {
    if (mode === "size") return b.size - a.size;
    if (mode === "date") return String(b.last_seen || b.date || "").localeCompare(String(a.last_seen || a.date || ""));
    return b.seeders - a.seeders;
  });
  return hits;
}

function shortTracker(value) {
  const parts = String(value || "")
    .split(" · ")
    .map((part) => part.trim())
    .filter(Boolean);
  if (parts.length <= 2) return parts.join(" · ") || "fonte";
  return `${parts.slice(0, 2).join(" · ")} +${parts.length - 2}`;
}

function coverSrc(hit) {
  const params = new URLSearchParams();
  const title = hit.title || hit.name || "";
  const digest = hit.info_hash || hit.hash || "";
  if (hit.image) params.set("u", hit.image);
  if (digest) params.set("h", digest);
  if (title) params.set("title", title);
  params.set("kind", hit.kind || "all");
  return `/api/cover?${params}`;
}

const KIND_LABELS = {
  movies: "Filme",
  tv: "Série",
  anime: "Anime",
  music: "Música",
  games: "Jogo",
  apps: "App",
  books: "Livro",
};

function displayKind(hit) {
  if (KIND_LABELS[hit.kind]) return hit.kind;
  const blob = `${hit.category || ""} ${hit.title || hit.name || ""}`.toLowerCase();
  if (/s\d{1,2}e\d{1,3}|temporada|\btv\b|série|series|season/.test(blob)) return "tv";
  if (/anime|nyaa/.test(blob)) return "anime";
  if (/\b(flac|mp3|album|discography|ost|soundtrack|vinil)\b/.test(blob)) return "music";
  if (/\b(pdf|epub|mobi|ebook|livro|magazine)\b/.test(blob)) return "books";
  if (/\b(nsw|ps[45]|xbox|roms?|gog|steam|nintendo)\b/.test(blob)) return "games";
  if (/\b(apk|windows|macos|linux|iso|android)\b/.test(blob)) return "apps";
  if (/\b(movie|filme|2160p|1080p|720p|480p|bluray|webrip|yify|yts|dublado)\b/.test(blob)) return "movies";
  return hit.kind || "all";
}

function shortCategory(value) {
  const text = String(value || "")
    .replace(/[_-]+/g, " ")
    .split(/[|/·>]/)[0]
    .trim();
  if (!text || text.length > 28) return "";
  if (/^\d+$/.test(text)) return "";
  return text;
}

function tagHtml(hit) {
  const kind = displayKind(hit);
  const chips = [];
  const seen = new Set();
  const add = (text, kindAttr) => {
    const key = String(text || "")
      .trim()
      .toLowerCase();
    if (!key || seen.has(key) || key === "all" || key === "tudo") return;
    seen.add(key);
    const attr = kindAttr ? ` data-kind="${escapeHtml(kindAttr)}"` : "";
    chips.push(`<span class="tag"${attr}>${escapeHtml(text)}</span>`);
  };
  add(KIND_LABELS[kind] || "", kind);
  if (hit.staging) add("SSD", "ssd");
  if (hit.state === "moving") add("copiando HD", "hdd");
  const raw = shortCategory(hit.category);
  if (raw) {
    const rawKey = raw.toLowerCase();
    const aliases = Object.values(KIND_LABELS).map((label) => label.toLowerCase());
    const kindAliases = ["filme", "filmes", "movie", "movies", "série", "series", "tv", "anime", "música", "musica", "music", "jogo", "jogos", "games", "app", "apps", "livro", "livros", "books"];
    if (!aliases.includes(rawKey) && !kindAliases.includes(rawKey)) add(raw);
  }
  return chips.length ? `<div class="tags">${chips.join("")}</div>` : "";
}

function thumbHtml(hit) {
  const kind = escapeHtml(displayKind(hit));
  const title = escapeHtml(hit.title || hit.name || "capa");
  return `<button type="button" class="thumb" data-kind="${kind}" data-cover-title="${title}" aria-label="Ver capa" disabled><img src="${escapeHtml(coverSrc(hit))}" alt="" loading="lazy" decoding="async"></button>`;
}

function bindThumbs(root) {
  root.querySelectorAll(".thumb").forEach((thumb) => {
    const img = thumb.querySelector("img");
    if (!img) {
      thumb.classList.add("is-empty");
      return;
    }
    const ready = () => {
      thumb.classList.add("is-ready");
      thumb.disabled = false;
    };
    const fail = () => {
      thumb.classList.add("is-empty");
      thumb.disabled = true;
      thumb.closest(".item-main")?.classList.add("no-thumb");
    };
    if (img.complete && img.naturalWidth > 0) {
      ready();
      return;
    }
    if (img.complete) {
      fail();
      return;
    }
    img.addEventListener("load", ready, { once: true });
    img.addEventListener("error", fail, { once: true });
  });
}

function openCover(src, title) {
  const pop = $("#cover-pop");
  const img = $("#cover-pop-img");
  img.src = src;
  img.alt = title || "Capa";
  $("#cover-pop-title").textContent = title || "";
  pop.classList.remove("hidden");
  pop.setAttribute("aria-hidden", "false");
}

function closeCover() {
  const pop = $("#cover-pop");
  if (pop.classList.contains("hidden")) return;
  pop.classList.add("hidden");
  pop.setAttribute("aria-hidden", "true");
  $("#cover-pop-img").removeAttribute("src");
}

function renderResults() {
  const root = $("#results");
  if (!state.hits.length) {
    root.innerHTML = `<div class="empty">Nada aqui ainda. Busca um título, um ISO, o que for.</div>`;
    $("#more").classList.add("hidden");
    return;
  }
  root.innerHTML = sortedHits()
    .map((hit) => {
      const seen = timeAgo(hit.last_seen || hit.date);
      return `<article class="item">
        <div class="item-main">
          ${thumbHtml(hit)}
          <div class="item-body">
            <h3>${escapeHtml(hit.title)}</h3>
            ${tagHtml(hit)}
            <div class="meta">
              <span><b>${humanSize(hit.size)}</b></span>
              <span class="seed">${hit.seeders} seeds</span>
              <span class="leech">${hit.leechers} peers</span>
              <span title="${escapeHtml(hit.tracker || "")}">${escapeHtml(shortTracker(hit.tracker))}</span>
              ${seen ? `<span>${seen}</span>` : ""}
            </div>
          </div>
        </div>
        <div class="item-actions">
          <button type="button" data-send="${escapeHtml(hit.id)}">Enviar</button>
          <button class="ghost" type="button" data-copy="${escapeHtml(hit.id)}">Magnet</button>
        </div>
      </article>`;
    })
    .join("");
  bindThumbs(root);
  const loaded = state.offset + state.hits.length;
  const more = state.relation === "gte" || loaded < state.total;
  $("#more").classList.toggle("hidden", !more || state.hits.length === 0);
}

function skeletons() {
  $("#results").innerHTML = `<div class="skel"></div><div class="skel"></div><div class="skel"></div>`;
}

async function runSearch(reset = true) {
  const query = $("#q").value.trim();
  if (query.length < 2) return;
  if (reset) {
    state.offset = 0;
    state.hits = [];
    state.query = query;
    skeletons();
  }
  $("#search-status").textContent = "Consultando as fontes…";
  const params = new URLSearchParams({
    q: query,
    category: state.category,
    offset: String(state.offset),
    size: "40",
    recent: $("#recent").checked ? "true" : "false",
  });
  try {
    const data = await api(`/api/search?${params}`);
    state.total = data.total;
    state.relation = data.total_relation;
    state.hits = reset ? data.hits : state.hits.concat(data.hits);
    state.offset = Number(data.from || 0) + Number(data.size || 40);
    const prefix = data.total_relation === "gte" ? "mais de " : "";
    const n = (data.used_sources || []).length;
    $("#search-status").textContent = n
      ? `${prefix}${data.total} resultados para “${query}” · ${n} fontes`
      : `${prefix}${data.total} resultados para “${query}”`;
    renderResults();
  } catch (err) {
    $("#search-status").textContent = err.message;
    toast(err.message, true);
  }
}

async function copyMagnet(hit) {
  const value = hit.magnet || hit.torrent_url;
  if (!value) {
    toast("Esse item não tem magnet.", true);
    return;
  }
  await navigator.clipboard.writeText(value);
  toast("Magnet copiado");
}

function openSheet(hit) {
  state.sending = hit;
  const lastPath = localStorage.getItem("tgetter:path") || state.settings?.defaults?.save_path || "";
  $("#sheet-sub").textContent = `${humanSize(hit.size)} · ${hit.tracker}`;
  $("#send-name").value = hit.title;
  $("#send-content").value = "";
  $("#send-path").value = lastPath;
  $("#send-cat").value = state.settings?.defaults?.category || "";
  $("#send-paused").checked = Boolean(state.settings?.defaults?.paused);
  $("#send-seq").checked = Boolean(
    state.settings?.defaults?.sequential ?? state.settings?.defaults?.hdd_mode
  );
  $("#send-layout").value = state.settings?.defaults?.content_layout || "Original";
  renderFolderChips();
  $("#sheet").classList.remove("hidden");
  $("#sheet").setAttribute("aria-hidden", "false");
}

function closeSheet() {
  $("#sheet").classList.add("hidden");
  $("#sheet").setAttribute("aria-hidden", "true");
  state.sending = null;
}

function renderFolderChips() {
  const folders = state.settings?.folders || [];
  $("#folder-chips").innerHTML = folders
    .map(
      (folder) =>
        `<button class="chip" type="button" data-path="${escapeHtml(folder.path)}">${escapeHtml(folder.label)}</button>`
    )
    .join("");
}

async function sendCurrent(event) {
  event.preventDefault();
  const hit = state.sending;
  if (!hit) return;
  const body = {
    magnet: hit.magnet,
    torrent_url: hit.torrent_url,
    info_hash: hit.info_hash,
    title: hit.title,
    save_path: $("#send-path").value.trim(),
    torrent_name: $("#send-name").value.trim(),
    content_name: $("#send-content").value.trim(),
    category: $("#send-cat").value.trim(),
    paused: $("#send-paused").checked,
    sequential: $("#send-seq").checked,
    content_layout: $("#send-layout").value,
    image: hit.image || "",
    size: Number(hit.size) || 0,
  };
  const submit = $("#send-form button[type='submit']");
  submit.disabled = true;
  submit.textContent = "Enviando…";
  try {
    const result = await api("/api/send", { method: "POST", body: JSON.stringify(body) });
    if (body.save_path) localStorage.setItem("tgetter:path", body.save_path);
    closeSheet();
    const sent = result.already
      ? "Já estava na fila"
      : result.renamed
        ? `Foi. Arquivo: ${result.renamed}`
        : result.staged
          ? "Mandou. Baixa no SSD e depois copia pro HD"
          : "Mandou pro qBittorrent";
    toast(sent);
    if (navigator.vibrate) navigator.vibrate(12);
    askNotifyPermission();
    syncQueue().catch(() => {});
  } catch (err) {
    toast(err.message, true);
  } finally {
    submit.disabled = false;
    submit.textContent = "Enviar";
  }
}

function queueStateLabel(value) {
  const map = {
    downloading: "baixando",
    stalledDL: "parado",
    pausedDL: "pausado",
    stoppedDL: "parado",
    queuedDL: "na fila",
    metaDL: "metadados",
    moving: "copiando pro HD",
    uploading: "enviando",
    pausedUP: "completo",
    stoppedUP: "completo",
    stalledUP: "completo",
    missingFiles: "arquivo sumiu",
    error: "erro",
  };
  return map[value] || value;
}

function isQueueActive(stateName) {
  return /downloading|forcedDL|metaDL|stalledDL|checkingDL/i.test(stateName || "");
}

function isQueueDone(stateName) {
  const value = stateName || "";
  return /UP$/i.test(value) || /^uploading$/i.test(value);
}

function isTorrentComplete(item) {
  if ((Number(item.progress) || 0) >= 0.999) return true;
  return isQueueDone(item.state);
}

function humanEta(seconds) {
  const value = Number(seconds);
  if (!value || value < 0 || value >= 8640000) return "";
  if (value < 90) return `${Math.round(value)} s`;
  if (value < 3600) return `${Math.floor(value / 60)} min`;
  if (value < 86400) return `${Math.floor(value / 3600)} h`;
  return `${Math.floor(value / 86400)} d`;
}

function sortedQueue(items) {
  const mode = $("#queue-sort")?.value || localStorage.getItem("tgetter:queue-sort") || "progress";
  const copy = [...items];
  copy.sort((a, b) => {
    switch (mode) {
      case "active": {
        const rank = (item) => (isQueueActive(item.state) ? 0 : isQueueDone(item.state) ? 2 : 1);
        const delta = rank(a) - rank(b);
        if (delta) return delta;
        return b.dlspeed - a.dlspeed || b.progress - a.progress;
      }
      case "speed":
        return b.dlspeed - a.dlspeed || b.progress - a.progress;
      case "eta": {
        const eta = (item) => {
          const value = Number(item.eta) || 0;
          return value > 0 && value < 8640000 ? value : 1e12;
        };
        return eta(a) - eta(b) || b.progress - a.progress;
      }
      case "left":
        return a.progress - b.progress || (b.amount_left || 0) - (a.amount_left || 0);
      case "size":
        return b.size - a.size;
      case "name":
        return String(a.name || "").localeCompare(String(b.name || ""), "pt-BR", { sensitivity: "base" });
      case "recent":
        return (b.added_on || 0) - (a.added_on || 0);
      case "progress":
        return b.progress - a.progress || b.dlspeed - a.dlspeed;
      default:
        return b.progress - a.progress;
    }
  });
  return copy;
}

function renderQueue() {
  const root = $("#queue");
  if (!state.queue.length) {
    root.innerHTML = `<div class="empty">Fila vazia no qBittorrent.</div>`;
    return;
  }
  root.innerHTML = sortedQueue(state.queue)
    .map((item) => {
      const pct = Math.round((item.progress || 0) * 100);
      const paused = /paused|stopped/i.test(item.state) && !/UP$/i.test(item.state);
      const eta = humanEta(item.eta);
      return `<article class="item">
        <div class="item-main">
          ${thumbHtml(item)}
          <div class="item-body">
            <h3>${escapeHtml(item.name)}</h3>
            ${tagHtml(item)}
            <div class="progress"><span style="width:${pct}%"></span></div>
            <div class="meta">
              <span>${pct}%</span>
              <span>${queueStateLabel(item.state)}</span>
              <span>${humanSize(item.size)}</span>
              <span>${humanSize(item.dlspeed)}/s</span>
              ${eta ? `<span>${eta}</span>` : ""}
            </div>
          </div>
        </div>
        <div class="item-actions">
          <button type="button" data-qact="${paused ? "resume" : "pause"}" data-hash="${item.hash}">${paused ? "Retomar" : "Pausar"}</button>
          <button class="ghost" type="button" data-qact="delete" data-hash="${item.hash}">Tirar</button>
        </div>
      </article>`;
    })
    .join("");
  bindThumbs(root);
}

async function loadQueue() {
  const root = $("#queue");
  if (!state.queue.length) {
    root.innerHTML = `<div class="skel"></div><div class="skel"></div>`;
  }
  try {
    await syncQueue();
  } catch (err) {
    state.queue = [];
    root.innerHTML = `<div class="empty">${escapeHtml(err.message)}</div>`;
  }
}

const DONE_KEY = "tgetter:done-hashes";
const NOTIFY_KEY = "tgetter:notify";
let doneHashes = loadDoneHashes();
let queueWatchReady = false;
let watchTimer = 0;

function loadDoneHashes() {
  try {
    const raw = JSON.parse(localStorage.getItem(DONE_KEY) || "[]");
    return new Set(Array.isArray(raw) ? raw.map((item) => String(item).toLowerCase()) : []);
  } catch {
    return new Set();
  }
}

function saveDoneHashes(hashes) {
  localStorage.setItem(DONE_KEY, JSON.stringify([...hashes].slice(-250)));
}

function notifyEnabled() {
  return localStorage.getItem(NOTIFY_KEY) !== "off";
}

function shortTorrentName(name) {
  const text = String(name || "torrent").trim();
  if (text.length <= 72) return text;
  return `${text.slice(0, 69)}…`;
}

function detectCompleted(items) {
  const justDone = [];
  for (const item of items) {
    const hash = String(item.hash || "").toLowerCase();
    if (!hash) continue;
    if (isTorrentComplete(item)) {
      if (queueWatchReady && !doneHashes.has(hash)) justDone.push(item);
      doneHashes.add(hash);
    } else {
      doneHashes.delete(hash);
    }
  }
  queueWatchReady = true;
  saveDoneHashes(doneHashes);
  if (notifyEnabled() && justDone.length) announceDone(justDone);
}

async function syncQueue() {
  const data = await api("/api/qbit/torrents");
  const items = data.items || [];
  detectCompleted(items);
  state.queue = items;
  if ($("#view-queue")?.classList.contains("is-active")) renderQueue();
  return items;
}

function scheduleWatch() {
  clearTimeout(watchTimer);
  const delay = document.hidden ? 28000 : 10000;
  watchTimer = setTimeout(async () => {
    try {
      await syncQueue();
    } catch {
      // qBit pode ter piscado; tenta de novo no próximo ciclo
    }
    scheduleWatch();
  }, delay);
}

function hideDonePop() {
  $("#done-pop")?.classList.add("hidden");
  clearTimeout(hideDonePop._t);
}

function showDonePop(title) {
  const pop = $("#done-pop");
  if (!pop) return;
  $("#done-pop-text").textContent = title;
  pop.classList.remove("hidden");
  clearTimeout(hideDonePop._t);
  hideDonePop._t = setTimeout(hideDonePop, 8000);
}

function announceDone(items) {
  const title =
    items.length === 1 ? shortTorrentName(items[0].name) : `${items.length} downloads prontos`;
  showDonePop(title);
  notifyOs(title, items[0]?.hash || "multi");
  if (navigator.vibrate) navigator.vibrate([40, 40, 80]);
}

async function notifyOs(body, tag) {
  if (!notifyEnabled()) return;
  if (!("Notification" in window) || !window.isSecureContext) return;
  if (Notification.permission !== "granted") return;
  const options = {
    body,
    icon: "/static/icons/icon-192.png",
    badge: "/static/icons/icon-192.png",
    tag: `tgetter-done-${tag || "item"}`,
    renotify: true,
    data: { view: "queue" },
  };
  try {
    const reg = await navigator.serviceWorker?.getRegistration();
    if (reg?.showNotification) {
      await reg.showNotification("Download pronto", options);
      return;
    }
  } catch {
    // cai no Notification do documento
  }
  try {
    new Notification("Download pronto", options);
  } catch {
    // sem permissão real no celular
  }
}

async function askNotifyPermission() {
  if (!notifyEnabled()) return;
  if (!("Notification" in window) || !window.isSecureContext) {
    syncNotifyUi();
    return;
  }
  if (Notification.permission === "default") {
    try {
      await Notification.requestPermission();
    } catch {
      // iOS antigo / HTTP
    }
  }
  syncNotifyUi();
}

function syncNotifyUi() {
  const box = $("#notify-done");
  if (box) box.checked = notifyEnabled();
  const hint = $("#notify-hint");
  if (!hint) return;
  if (!notifyEnabled()) {
    hint.textContent = "Só avisa se essa opção estiver ligada.";
    return;
  }
  if (!("Notification" in window) || !window.isSecureContext) {
    hint.textContent = "O aviso aparece no app. Notificação do sistema pede um endereço seguro (HTTPS).";
    return;
  }
  if (Notification.permission === "granted") {
    hint.textContent = "Também manda notificação no celular, mesmo com o Tgetter no fundo.";
    return;
  }
  if (Notification.permission === "denied") {
    hint.textContent = "O navegador bloqueou a notificação. O aviso dentro do app continua.";
    return;
  }
  hint.textContent = "Na primeira vez, o celular pede permissão pra notificar.";
}

function fillSettings() {
  if (!state.settings) return;
  $("#qbit-host").value = state.settings.qbit.host || "";
  $("#qbit-user").value = state.settings.qbit.username || "";
  $("#qbit-pass").value = state.settings.qbit.has_password ? "••••••••" : "";
  $("#default-path").value = state.settings.defaults.save_path || "";
  $("#default-cat").value = state.settings.defaults.category || "";
  $("#hide-xxx").checked = Boolean(state.settings.defaults.hide_xxx);
  $("#hide-unsafe").checked = Boolean(state.settings.defaults.hide_unsafe);
  $("#hdd-mode").checked = Boolean(state.settings.defaults.hdd_mode);
  $("#ssd-staging").checked = state.settings.defaults.ssd_staging === true;
  renderSources();
  renderFolders();
}

function renderSources() {
  const catalog = state.catalog.sources || [];
  const enabled = state.settings?.sources || {};
  $("#sources").innerHTML = catalog
    .map((source) => {
      const on = enabled[source.id] !== false;
      return `<label class="check"><input type="checkbox" data-source="${escapeHtml(source.id)}" ${on ? "checked" : ""} /> ${escapeHtml(source.label)}</label>`;
    })
    .join("");
}

function renderFolders() {
  const folders = state.settings?.folders || [];
  $("#folders").innerHTML = folders.length
    ? folders
        .map(
          (folder, index) =>
            `<div class="folder-row"><div><b>${escapeHtml(folder.label)}</b><div class="hint">${escapeHtml(folder.path)}</div></div><button type="button" data-del-folder="${index}">remover</button></div>`
        )
        .join("")
    : `<p class="hint">Nenhuma pasta ainda.</p>`;
}

async function saveQbit(event) {
  event.preventDefault();
  const payload = {
    qbit: {
      host: $("#qbit-host").value.trim(),
      username: $("#qbit-user").value.trim(),
      password: $("#qbit-pass").value,
    },
  };
  state.settings = await api("/api/settings", { method: "PUT", body: JSON.stringify(payload) });
  toast("qBittorrent salvo");
  refreshStatus();
}

async function saveDefaults(event) {
  event.preventDefault();
  const sources = {};
  $$("#sources [data-source]").forEach((el) => {
    sources[el.dataset.source] = el.checked;
  });
  const payload = {
    defaults: {
      save_path: $("#default-path").value.trim(),
      category: $("#default-cat").value.trim(),
      hide_xxx: $("#hide-xxx").checked,
      hide_unsafe: $("#hide-unsafe").checked,
      hdd_mode: $("#hdd-mode").checked,
      sequential: $("#hdd-mode").checked || Boolean(state.settings?.defaults?.sequential),
      ssd_staging: $("#ssd-staging").checked,
    },
    sources,
  };
  state.settings = await api("/api/settings", { method: "PUT", body: JSON.stringify(payload) });
  if ($("#hdd-mode").checked) {
    try {
      await api("/api/qbit/hdd-profile", { method: "POST", body: "{}" });
      toast("Preferências salvas. qBit no modo HD.");
      return;
    } catch (err) {
      toast(err.message, true);
      return;
    }
  }
  toast("Preferências salvas");
}

async function addFolder() {
  const label = $("#folder-label").value.trim();
  const path = $("#folder-path").value.trim();
  if (!label || !path) {
    toast("Preenche apelido e caminho", true);
    return;
  }
  const folders = [...(state.settings.folders || []), { label, path }];
  state.settings = await api("/api/settings", { method: "PUT", body: JSON.stringify({ folders }) });
  $("#folder-label").value = "";
  $("#folder-path").value = "";
  renderFolders();
  toast("Pasta adicionada");
}

function isStandalone() {
  return window.matchMedia("(display-mode: standalone)").matches || Boolean(window.navigator.standalone);
}

function isIOS() {
  return /iphone|ipad|ipod/i.test(navigator.userAgent);
}

function installSteps() {
  if (isIOS()) {
    return [
      "Abre o Tgetter no Safari (não no Chrome do iPhone).",
      "Toque em Compartilhar, o quadrado com a seta pra cima.",
      "Desce e toca em Adicionar à Tela de Início.",
    ];
  }
  return [
    "No Chrome, toque nos três pontinhos no canto.",
    "Toque em Adicionar à tela inicial ou Instalar app.",
    "Confirma. O ícone Tgetter aparece junto dos outros apps.",
  ];
}

function openInstallSheet() {
  $("#install-steps").innerHTML = installSteps()
    .map((step) => `<li>${escapeHtml(step)}</li>`)
    .join("");
  $("#install-sheet").classList.remove("hidden");
  $("#install-sheet").setAttribute("aria-hidden", "false");
}

function closeInstallSheet() {
  $("#install-sheet").classList.add("hidden");
  $("#install-sheet").setAttribute("aria-hidden", "true");
}

let deferredInstall = null;

window.addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  deferredInstall = event;
  if (!isStandalone()) $("#install-bar").classList.remove("hidden");
});

async function installApp() {
  if (deferredInstall) {
    deferredInstall.prompt();
    const choice = await deferredInstall.userChoice.catch(() => null);
    deferredInstall = null;
    if (choice && choice.outcome === "accepted") {
      $("#install-bar").classList.add("hidden");
      toast("Atalho criado");
      return;
    }
  }
  openInstallSheet();
}

function setupInstall() {
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {});
    navigator.serviceWorker.addEventListener("message", (event) => {
      if (event.data?.type === "open-queue") go("queue");
    });
  }
  if (isStandalone()) {
    $("#install-bar").classList.add("hidden");
    $("#install-hint").textContent = "Já está rodando como app na tela inicial.";
    return;
  }
  $("#install-bar").classList.remove("hidden");
}

async function init() {
  setupInstall();
  syncNotifyUi();
  const savedSort = localStorage.getItem("tgetter:queue-sort");
  const allowed = new Set($$("#queue-sort option").map((option) => option.value));
  if (allowed.has(savedSort)) $("#queue-sort").value = savedSort;
  const meta = await api("/api/meta");
  state.catalog = meta;
  renderCats(meta.categories);
  state.settings = await api("/api/settings");
  fillSettings();
  await refreshStatus();
  syncQueue().catch(() => {});
  scheduleWatch();
  if (new URLSearchParams(location.search).get("view") === "queue") go("queue");
}

$("#search-form").addEventListener("submit", (event) => {
  event.preventDefault();
  runSearch(true);
});

$("#cats").addEventListener("click", (event) => {
  const btn = event.target.closest("[data-cat]");
  if (!btn) return;
  state.category = btn.dataset.cat;
  $$("#cats .chip").forEach((el) => el.classList.toggle("is-on", el === btn));
  if (state.query) runSearch(true);
});

$("#sort").addEventListener("change", renderResults);
$("#queue-sort").addEventListener("change", () => {
  localStorage.setItem("tgetter:queue-sort", $("#queue-sort").value);
  if (state.queue.length) renderQueue();
});
$("#recent").addEventListener("change", () => {
  if (state.query) runSearch(true);
});
$("#more").addEventListener("click", () => {
  runSearch(false);
});

function hitById(id) {
  return state.hits.find((hit) => hit.id === id);
}

$("#results").addEventListener("click", (event) => {
  const send = event.target.closest("[data-send]");
  const copy = event.target.closest("[data-copy]");
  if (send) {
    const hit = hitById(send.dataset.send);
    if (hit) openSheet(hit);
  }
  if (copy) {
    const hit = hitById(copy.dataset.copy);
    if (hit) copyMagnet(hit);
  }
});

$("#folder-chips").addEventListener("click", (event) => {
  const chip = event.target.closest("[data-path]");
  if (!chip) return;
  $("#send-path").value = chip.dataset.path;
});

document.addEventListener("click", (event) => {
  const goBtn = event.target.closest("[data-go]");
  if (goBtn) go(goBtn.dataset.go);
  if (event.target.closest("[data-close='sheet']")) closeSheet();
  if (event.target.closest("[data-close='install-sheet']")) closeInstallSheet();
  if (event.target.closest("[data-close='cover-pop']")) closeCover();
  const thumb = event.target.closest(".thumb.is-ready");
  if (thumb && !event.target.closest("[data-qact],[data-send],[data-copy]")) {
    const img = thumb.querySelector("img");
    if (img?.currentSrc) openCover(img.currentSrc, thumb.dataset.coverTitle || "");
  }
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeCover();
});

$("#qbit-pill").addEventListener("click", () => go("settings"));
$("#send-form").addEventListener("submit", sendCurrent);
$("#qbit-form").addEventListener("submit", saveQbit);
$("#defaults-form").addEventListener("submit", saveDefaults);
$("#add-folder").addEventListener("click", addFolder);
$("#refresh-queue").addEventListener("click", loadQueue);
$("#install-btn").addEventListener("click", installApp);
$("#install-help").addEventListener("click", openInstallSheet);
$("#done-pop-go")?.addEventListener("click", () => {
  hideDonePop();
  go("queue");
});
$("#notify-done")?.addEventListener("change", async (event) => {
  localStorage.setItem(NOTIFY_KEY, event.target.checked ? "on" : "off");
  if (event.target.checked) await askNotifyPermission();
  else syncNotifyUi();
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) {
    syncQueue().catch(() => {});
    scheduleWatch();
  }
});

$("#folders").addEventListener("click", async (event) => {
  const btn = event.target.closest("[data-del-folder]");
  if (!btn) return;
  const folders = state.settings.folders.filter((_, index) => index !== Number(btn.dataset.delFolder));
  state.settings = await api("/api/settings", { method: "PUT", body: JSON.stringify({ folders }) });
  renderFolders();
});

$("#test-qbit").addEventListener("click", async () => {
  $("#qbit-hint").textContent = "Testando…";
  try {
    const data = await api("/api/qbit/test", {
      method: "POST",
      body: JSON.stringify({
        qbit: {
          host: $("#qbit-host").value.trim(),
          username: $("#qbit-user").value.trim(),
          password: $("#qbit-pass").value,
        },
      }),
    });
    $("#qbit-hint").textContent = `Conectou. qBit ${data.version}. Pasta padrão: ${data.save_path || "—"}`;
    toast("qBittorrent ok");
  } catch (err) {
    $("#qbit-hint").textContent = err.message;
    toast(err.message, true);
  }
});

$("#queue").addEventListener("click", async (event) => {
  const btn = event.target.closest("[data-qact]");
  if (!btn) return;
  const hash = btn.dataset.hash;
  try {
    if (btn.dataset.qact === "delete") {
      await api(`/api/qbit/torrents/${hash}`, { method: "DELETE" });
    } else {
      await api(`/api/qbit/torrents/${hash}/${btn.dataset.qact}`, { method: "POST" });
    }
    loadQueue();
  } catch (err) {
    toast(err.message, true);
  }
});

init().catch((err) => toast(err.message, true));
