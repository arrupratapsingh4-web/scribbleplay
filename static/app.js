(() => {
  "use strict";

  const SESSION_KEY = "scribble_active_session_v1";
  const GUEST_PROFILE_KEY = "scribble_guest_profile_v1";
  const RECENT_ZONES_KEY = "scribble_recent_zones_v1";
  const ZONE_RETENTION_MS = 7 * 24 * 60 * 60 * 1000;
  const PRESET_DEFAULT = [6, 8, 10, 12, 15, 20, 25, 50, 75, 100];

  const views = {
    home: document.getElementById("view-home"),
    create: document.getElementById("view-create"),
    join: document.getElementById("view-join"),
    lobby: document.getElementById("view-lobby"),
    game: document.getElementById("view-game"),
  };

  // Home & navigation elements
  const dictBadge = document.getElementById("dictBadge");
  const serverWakePill = document.getElementById("serverWakePill");
  const resumeBanner = document.getElementById("resumeBanner");
  const resumeBannerText = document.getElementById("resumeBannerText");
  const resumeSessionBtn = document.getElementById("resumeSessionBtn");
  const clearSavedBtn = document.getElementById("clearSavedBtn");
  const goCreateBtn = document.getElementById("goCreateBtn");
  const goJoinBtn = document.getElementById("goJoinBtn");
  const recentZonesCard = document.getElementById("recentZonesCard");
  const recentZonesList = document.getElementById("recentZonesList");
  const clearZonesHistoryBtn = document.getElementById("clearZonesHistoryBtn");

  // Create room elements
  const createForm = document.getElementById("createForm");
  const createPlayerName = document.getElementById("createPlayerName");
  const presetButtons = document.getElementById("presetButtons");
  const customSizeInput = document.getElementById("customSizeInput");
  const minWordLengthInput = document.getElementById("minWordLengthInput");
  const turnTimerSelect = document.getElementById("turnTimerSelect");
  const createError = document.getElementById("createError");

  // Join room elements
  const joinForm = document.getElementById("joinForm");
  const joinRoomCode = document.getElementById("joinRoomCode");
  const joinPlayerName = document.getElementById("joinPlayerName");
  const joinError = document.getElementById("joinError");

  // Lobby elements
  const lobbyCode = document.getElementById("lobbyCode");
  const lobbyMeta = document.getElementById("lobbyMeta");
  const copyCodeBtn = document.getElementById("copyCodeBtn");
  const shareInviteBtn = document.getElementById("shareInviteBtn");
  const lobbyWaitingText = document.getElementById("lobbyWaitingText");
  const lobbyPlayerCount = document.getElementById("lobbyPlayerCount");
  const lobbyPlayers = document.getElementById("lobbyPlayers");
  const lobbyHint = document.getElementById("lobbyHint");
  const startGameBtn = document.getElementById("startGameBtn");
  const leaveLobbyBtn = document.getElementById("leaveLobbyBtn");

  // Game elements
  const gameCodeBadge = document.getElementById("gameCodeBadge");
  const gameBoardSpec = document.getElementById("gameBoardSpec");
  const wsStatusPill = document.getElementById("wsStatusPill");
  const turnBanner = document.getElementById("turnBanner");
  const turnBannerText = document.getElementById("turnBannerText");
  const turnTimerPill = document.getElementById("turnTimerPill");
  const turnTimerText = document.getElementById("turnTimerText");
  const turnTimerArc = document.getElementById("turnTimerArc");
  const turnTimerBar = document.getElementById("turnTimerBar");
  const passTurnBtn = document.getElementById("passTurnBtn");
  const resetGameBtn = document.getElementById("resetGameBtn");
  const endGameBtn = document.getElementById("endGameBtn");
  const leaveGameBtn = document.getElementById("leaveGameBtn");

  const boardViewport = document.getElementById("boardViewport");
  const boardCanvas = document.getElementById("boardCanvas");
  const ctx = boardCanvas.getContext("2d");
  const selectedCellBadge = document.getElementById("selectedCellBadge");
  const pendingBanner = document.getElementById("pendingBanner");
  const zoomOutBtn = document.getElementById("zoomOutBtn");
  const zoomInBtn = document.getElementById("zoomInBtn");
  const zoomFitBtn = document.getElementById("zoomFitBtn");
  const zoomLabel = document.getElementById("zoomLabel");

  const placementInstruction = document.getElementById("placementInstruction");
  const selectedTileSlot = document.getElementById("selectedTileSlot");
  const selectedTileLetter = document.getElementById("selectedTileLetter");
  const selectedTileCoord = document.getElementById("selectedTileCoord");
  const floatingWordHud = document.getElementById("floatingWordHud");
  const hudTilePreview = document.getElementById("hudTilePreview");
  const hudStatusText = document.getElementById("hudStatusText");
  const mobileSidebarTabs = document.getElementById("mobileSidebarTabs");
  const modePlaceBtn = document.getElementById("modePlaceBtn");
  const modeSelectWordBtn = document.getElementById("modeSelectWordBtn");
  const placeLetterControls = document.getElementById("placeLetterControls");
  const manualSelectControls = document.getElementById("manualSelectControls");
  const manualPreviewText = document.getElementById("manualPreviewText");
  const manualFeedback = document.getElementById("manualFeedback");
  const validateManualBtn = document.getElementById("validateManualBtn");
  const claimManualBtn = document.getElementById("claimManualBtn");
  const clearManualBtn = document.getElementById("clearManualBtn");
  const letterInput = document.getElementById("letterInput");
  const confirmMoveBtn = document.getElementById("confirmMoveBtn");
  const clearSelectionBtn = document.getElementById("clearSelectionBtn");
  const keyboardRack = document.getElementById("keyboardRack");

  const turnCounterBadge = document.getElementById("turnCounterBadge");
  const scoreboardList = document.getElementById("scoreboardList");
  const claimedCountBadge = document.getElementById("claimedCountBadge");
  const claimedWordsList = document.getElementById("claimedWordsList");
  const movesCountBadge = document.getElementById("movesCountBadge");
  const moveHistoryList = document.getElementById("moveHistoryList");
  const rulesSummaryBox = document.getElementById("rulesSummaryBox");

  // Modals & toast
  const claimModal = document.getElementById("claimModal");
  const claimSubtitle = document.getElementById("claimSubtitle");
  const claimOptions = document.getElementById("claimOptions");
  const skipClaimBtn = document.getElementById("skipClaimBtn");

  const confirmModal = document.getElementById("confirmModal");
  const confirmTitle = document.getElementById("confirmTitle");
  const confirmBody = document.getElementById("confirmBody");
  const confirmCancelBtn = document.getElementById("confirmCancelBtn");
  const confirmOkBtn = document.getElementById("confirmOkBtn");

  const finishedModal = document.getElementById("finishedModal");
  const winnerBanner = document.getElementById("winnerBanner");
  const finishedReason = document.getElementById("finishedReason");
  const finalStandings = document.getElementById("finalStandings");
  const finishedHomeBtn = document.getElementById("finishedHomeBtn");

  const homeHowToPlayBtn = document.getElementById("homeHowToPlayBtn");
  const gameHowToPlayBtn = document.getElementById("gameHowToPlayBtn");
  const manualModal = document.getElementById("manualModal");
  const closeManualBtn = document.getElementById("closeManualBtn");
  const manualNavTabs = document.getElementById("manualNavTabs");
  const manualProgressBar = document.getElementById("manualProgressBar");
  const manualProgressText = document.getElementById("manualProgressText");
  const manualPrevBtn = document.getElementById("manualPrevBtn");
  const manualNextBtn = document.getElementById("manualNextBtn");

  const toastEl = document.getElementById("toast");

  // App state
  let currentView = "home";
  let session = null; // { code, playerId, token, name }
  let roomState = null;
  let ws = null;
  let wsReconnectTimer = null;
  let wsHeartbeatTimer = null;
  let manualLeave = false;

  let selectedCell = null; // { row, col }
  let interactionMode = "place"; // "place" | "select_word"
  let manualSelection = []; // [{ row, col }] private to current active player until claimed
  let manualValidation = null; // last server validation response for current manualSelection
  let hoverCell = null; // { row, col }
  let hoveredClaimCells = new Set(); // "r,c" strings highlighted from Claimed Words list
  let lastAnimatedCell = null; // { row, col, until }
  let claimedFlash = null; // { cells: Set<string>, until: number, color: string }
  let zoom = 1.0;
  let userZoomed = false;
  let lastBoardSize = 0;
  let prevScores = new Map();
  let confirmCallback = null;
  let toastTimer = null;
  let drawScheduled = false;
  let manualStep = 0;
  const MANUAL_TOTAL_STEPS = 6;
  let configuredPublicUrl = "";
  let timerClockOffsetMs = 0;
  let timerIntervalId = null;

  const DEFAULT_CLOUD_BACKEND = "https://scribbleplay.onrender.com";

  function isLocalOrRenderHost(hostname) {
    const h = String(hostname || "").toLowerCase();
    if (!h || h === "localhost" || h === "127.0.0.1" || h === "::1" || h.endsWith(".local")) return true;
    if (/^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(h)) return true;
    if (h.endsWith(".onrender.com")) return true;
    return false;
  }

  function resolveBackendOrigin() {
    const params = new URLSearchParams(window.location.search);
    const paramApi = (params.get("api") || "").trim().replace(/\/+$/, "");
    if (/^https?:\/\/[^/]+$/i.test(paramApi)) return paramApi;
    if (isLocalOrRenderHost(window.location.hostname)) {
      return window.location.origin;
    }
    const metaApi = document.querySelector('meta[name="scribble-api-base"]')?.getAttribute("content") || "";
    const cleaned = String(window.SCRIBBLE_API_BASE || metaApi || DEFAULT_CLOUD_BACKEND).trim().replace(/\/+$/, "");
    return /^https?:\/\//i.test(cleaned) ? cleaned : DEFAULT_CLOUD_BACKEND;
  }

  const BACKEND_ORIGIN = resolveBackendOrigin();

  function buildApiUrl(path) {
    const cleanPath = path.startsWith("/") ? path : `/${path}`;
    return `${BACKEND_ORIGIN}${cleanPath}`;
  }

  function buildWsUrl(path) {
    const cleanPath = path.startsWith("/") ? path : `/${path}`;
    const wsOrigin = BACKEND_ORIGIN.replace(/^http:/i, "ws:").replace(/^https:/i, "wss:");
    return `${wsOrigin}${cleanPath}`;
  }

  function setArenaPillState(state, text) {
    if (!serverWakePill) return;
    serverWakePill.classList.remove("waking", "ready", "offline");
    serverWakePill.classList.add(state);
    serverWakePill.textContent = text;
  }

  async function fetchWithWake(url, options = {}, onWaiting = null, maxWaitMs = 45000) {
    const started = Date.now();
    let attempt = 0;
    while (true) {
      attempt += 1;
      try {
        const res = await fetch(url, options);
        if (res.status < 502 || res.status > 504 || Date.now() - started >= maxWaitMs) {
          setArenaPillState("ready", "Arena Live");
          return res;
        }
      } catch (err) {
        if (Date.now() - started >= maxWaitMs) {
          throw err;
        }
      }
      setArenaPillState("waking", "Waking Arena…");
      if (typeof onWaiting === "function") {
        onWaiting(attempt);
      }
      const delayMs = Math.min(3500, 1500 + attempt * 500);
      await new Promise((resolve) => setTimeout(resolve, delayMs));
    }
  }

  // ---------- Helpers ----------
  function colLabel(colIdx) {
    let n = colIdx + 1;
    let out = "";
    while (n > 0) {
      const rem = (n - 1) % 26;
      out = String.fromCharCode(65 + rem) + out;
      n = Math.floor((n - 1) / 26);
    }
    return out;
  }

  function coordLabel(row, col) {
    return `${colLabel(col)}${row + 1}`;
  }

  function showToast(msg, isError = false) {
    if (!msg) return;
    toastEl.textContent = msg;
    toastEl.classList.toggle("error", Boolean(isError));
    toastEl.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.add("hidden"), 3400);
  }

  function setError(el, msg) {
    if (!msg) {
      el.classList.add("hidden");
      el.textContent = "";
    } else {
      el.textContent = msg;
      el.classList.remove("hidden");
    }
  }

  function showView(name) {
    currentView = name;
    for (const [k, el] of Object.entries(views)) {
      el.classList.toggle("hidden", k !== name);
    }
    if (name === "home") {
      renderRecentZones(true);
    }
    if (name === "game" && roomState) {
      requestDraw();
    }
  }

  function getOrCreateGuestProfile() {
    try {
      const raw = localStorage.getItem(GUEST_PROFILE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && parsed.guestId && parsed.name) return parsed;
      }
    } catch (_) {}
    const generated = {
      guestId: `g-${Math.random().toString(36).slice(2, 10)}`,
      name: `Guest-${Math.floor(1000 + Math.random() * 9000)}`,
    };
    try {
      localStorage.setItem(GUEST_PROFILE_KEY, JSON.stringify(generated));
    } catch (_) {}
    return generated;
  }

  function saveGuestName(name) {
    const clean = String(name || "").trim().slice(0, 24);
    if (clean.length < 2) return;
    const prof = getOrCreateGuestProfile();
    prof.name = clean;
    try {
      localStorage.setItem(GUEST_PROFILE_KEY, JSON.stringify(prof));
    } catch (_) {}
  }

  function loadAndPruneRecentZones() {
    const cutoff = Date.now() - ZONE_RETENTION_MS;
    let zones = [];
    try {
      const raw = localStorage.getItem(RECENT_ZONES_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) {
          zones = parsed.filter(
            (z) => z && z.code && Number(z.lastVisitedAt) >= cutoff
          );
        }
      }
    } catch (_) {
      zones = [];
    }
    zones.sort((a, b) => Number(b.lastVisitedAt) - Number(a.lastVisitedAt));
    try {
      localStorage.setItem(RECENT_ZONES_KEY, JSON.stringify(zones));
    } catch (_) {}
    return zones;
  }

  function recordRecentZone(room) {
    if (!room || !room.code || !session) return;
    const zones = loadAndPruneRecentZones();
    const me = (room.players || []).find((p) => p.player_id === session.playerId);
    const entry = {
      code: room.code,
      playerName: session.name,
      playerId: session.playerId,
      token: session.token,
      boardSize: room.board_size,
      status: room.status,
      myScore: me ? me.score : 0,
      lastVisitedAt: Date.now(),
    };
    const next = [entry, ...zones.filter((z) => z.code !== room.code)].slice(0, 25);
    try {
      localStorage.setItem(RECENT_ZONES_KEY, JSON.stringify(next));
    } catch (_) {}
  }

  function removeRecentZone(code) {
    const zones = loadAndPruneRecentZones().filter((z) => z.code !== code);
    try {
      localStorage.setItem(RECENT_ZONES_KEY, JSON.stringify(zones));
    } catch (_) {}
    renderRecentZones(false);
  }

  function formatAgo(tsMs) {
    const diffSec = Math.max(0, Math.floor((Date.now() - Number(tsMs || 0)) / 1000));
    if (diffSec < 60) return "Just now";
    const mins = Math.floor(diffSec / 60);
    if (mins < 60) return `${mins}m ago`;
    const hrs = Math.floor(mins / 60);
    if (hrs < 24) return `${hrs}h ago`;
    const days = Math.floor(hrs / 24);
    return `${days}d ago`;
  }

  async function openZoneFromHistory(zone) {
    if (!zone || !zone.code) return;
    try {
      const res = await fetchWithWake(buildApiUrl("/api/rooms/join"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          code: zone.code,
          player_name: zone.playerName,
          player_token: zone.token,
        }),
      }, () => showToast("Waking game arena… retrying automatically"));
      const data = await res.json();
      if (res.ok) {
        saveSession({
          code: data.code,
          playerId: data.player_id,
          token: data.player_token,
          name: zone.playerName,
        });
        applyRoomSnapshot(data.room);
        connectWebSocket();
        return;
      }
      // If finished, allow read-only board/scoreboard snapshot inspection
      const viewRes = await fetch(buildApiUrl(`/api/rooms/${encodeURIComponent(zone.code)}`));
      const viewData = await viewRes.json();
      if (viewRes.ok && viewData.room) {
        session = {
          code: zone.code,
          playerId: zone.playerId,
          token: zone.token,
          name: zone.playerName,
        };
        applyRoomSnapshot(viewData.room);
        return;
      }
      showToast(data.detail || "Zone has expired or been removed.", true);
      removeRecentZone(zone.code);
    } catch (_) {
      showToast("Unable to connect to zone right now.", true);
    }
  }

  async function renderRecentZones(syncWithServer = false) {
    let zones = loadAndPruneRecentZones();
    if (syncWithServer && zones.length > 0) {
      try {
        const res = await fetch(buildApiUrl("/api/zones/summary"), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ codes: zones.map((z) => z.code) }),
        });
        if (res.ok) {
          const payload = await res.json();
          const byCode = new Map((payload.zones || []).map((z) => [z.code, z]));
          zones = zones
            .filter((z) => byCode.has(z.code))
            .map((z) => {
              const live = byCode.get(z.code);
              const me = (live.players || []).find(
                (p) => p.name.toLowerCase() === String(z.playerName || "").toLowerCase()
              );
              return {
                ...z,
                boardSize: live.board_size || z.boardSize,
                status: live.status || z.status,
                myScore: me ? me.score : z.myScore,
              };
            });
          try {
            localStorage.setItem(RECENT_ZONES_KEY, JSON.stringify(zones));
          } catch (_) {}
        }
      } catch (_) {}
    }

    recentZonesCard.classList.toggle("hidden", zones.length === 0);
    recentZonesList.innerHTML = "";
    for (const z of zones) {
      const row = document.createElement("div");
      row.className = "recent-zone-row";
      const statusText = z.status === "playing" ? "Playing" : (z.status === "finished" ? "Finished" : "Lobby");
      row.innerHTML = `
        <div class="recent-zone-main">
          <div class="recent-zone-title">
            <span class="recent-zone-code">${escapeHtml(z.code)}</span>
            <span class="badge-pill" style="padding:2px 8px;font-size:11px;">${escapeHtml(z.boardSize || 10)}×${escapeHtml(z.boardSize || 10)}</span>
            <span class="badge-pill" style="padding:2px 8px;font-size:11px;">${escapeHtml(statusText)}</span>
          </div>
          <div class="recent-zone-sub">Guest: <strong>${escapeHtml(z.playerName)}</strong> • Score: <strong>${Number(z.myScore || 0)}</strong> • ${escapeHtml(formatAgo(z.lastVisitedAt))}</div>
        </div>
        <div class="recent-zone-actions">
          <button type="button" class="btn btn-primary btn-sm zone-rejoin-btn">${z.status === "finished" ? "View" : "Rejoin"}</button>
          <button type="button" class="btn btn-secondary btn-sm zone-remove-btn" title="Remove from history">×</button>
        </div>
      `;
      row.querySelector(".zone-rejoin-btn").addEventListener("click", () => openZoneFromHistory(z));
      row.querySelector(".zone-remove-btn").addEventListener("click", () => removeRecentZone(z.code));
      recentZonesList.appendChild(row);
    }
  }

  clearZonesHistoryBtn.addEventListener("click", () => {
    try {
      localStorage.removeItem(RECENT_ZONES_KEY);
    } catch (_) {}
    renderRecentZones(false);
    showToast("Cleared recent zone history.");
  });

  function saveSession(s) {
    session = s;
    try {
      localStorage.setItem(SESSION_KEY, JSON.stringify(s));
    } catch (_) {}
  }

  function loadSession() {
    try {
      const raw = localStorage.getItem(SESSION_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (parsed && parsed.code && parsed.playerId && parsed.token && parsed.name) {
        return parsed;
      }
    } catch (_) {}
    return null;
  }

  function clearSession() {
    session = null;
    roomState = null;
    selectedCell = null;
    hoveredClaimCells.clear();
    lastBoardSize = 0;
    try {
      localStorage.removeItem(SESSION_KEY);
    } catch (_) {}
  }

  function closeSocket() {
    clearTimeout(wsReconnectTimer);
    clearInterval(wsHeartbeatTimer);
    wsHeartbeatTimer = null;
    if (ws) {
      try { ws.close(); } catch (_) {}
      ws = null;
    }
  }

  window.addEventListener("pagehide", () => {
    manualLeave = true;
    closeSocket();
  });
  window.addEventListener("beforeunload", () => {
    manualLeave = true;
    closeSocket();
  });

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function hexToRgba(hex, alpha) {
    const clean = String(hex || "#38bdf8").replace("#", "");
    const num = parseInt(clean.length === 3 ? clean.replace(/(.)/g, "$1$1") : clean, 16);
    if (Number.isNaN(num)) return `rgba(56,189,248,${alpha})`;
    const r = (num >> 16) & 255;
    const g = (num >> 8) & 255;
    const b = num & 255;
    return `rgba(${r},${g},${b},${alpha})`;
  }

  // ---------- Config & Presets ----------
  function initPresets(presets = PRESET_DEFAULT) {
    presetButtons.innerHTML = "";
    for (const sz of presets) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "preset-btn" + (Number(customSizeInput.value) === sz ? " active" : "");
      btn.textContent = `${sz}×${sz}`;
      btn.dataset.size = String(sz);
      btn.addEventListener("click", () => {
        customSizeInput.value = String(sz);
        syncPresetHighlight();
      });
      presetButtons.appendChild(btn);
    }
  }

  function syncPresetHighlight() {
    const val = Number(customSizeInput.value);
    for (const btn of presetButtons.querySelectorAll(".preset-btn")) {
      btn.classList.toggle("active", Number(btn.dataset.size) === val);
    }
  }

  customSizeInput.addEventListener("input", syncPresetHighlight);

  // ---------- Build Interactive QWERTY Keycap Selector ----------
  function initKeyboardRack() {
    keyboardRack.innerHTML = "";
    const rows = ["QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM"];
    for (const rowLetters of rows) {
      const rowEl = document.createElement("div");
      rowEl.className = "kb-row";
      for (const ch of rowLetters) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "key-tile";
        btn.textContent = ch;
        btn.dataset.letter = ch;
        btn.addEventListener("click", () => {
          letterInput.value = ch;
          syncPlacementControls();
        });
        rowEl.appendChild(btn);
      }
      keyboardRack.appendChild(rowEl);
    }
  }

  // ---------- Home / Navigation ----------
  document.querySelectorAll("[data-nav]").forEach((btn) => {
    btn.addEventListener("click", () => showView(btn.dataset.nav));
  });

  goCreateBtn.addEventListener("click", () => {
    setError(createError, "");
    showView("create");
    createPlayerName.focus();
  });

  goJoinBtn.addEventListener("click", () => {
    setError(joinError, "");
    showView("join");
    if (joinRoomCode.value) joinPlayerName.focus();
    else joinRoomCode.focus();
  });

  clearSavedBtn.addEventListener("click", () => {
    clearSession();
    resumeBanner.classList.add("hidden");
  });

  resumeSessionBtn.addEventListener("click", async () => {
    const saved = loadSession();
    if (!saved) return;
    await rejoinSavedSession(saved);
  });

  async function copyTextSafe(text) {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return;
    }
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.left = "-9999px";
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    document.body.removeChild(ta);
  }

  async function rejoinSavedSession(saved) {
    try {
      const res = await fetchWithWake(buildApiUrl("/api/rooms/join"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          code: saved.code,
          player_name: saved.name,
          player_token: saved.token,
        }),
      }, () => showToast("Waking game arena… reconnecting"));
      const data = await res.json();
      if (!res.ok) {
        clearSession();
        resumeBanner.classList.add("hidden");
        showToast(data.detail || "Previous room is no longer available.", true);
        return;
      }
      saveSession({
        code: data.code,
        playerId: data.player_id,
        token: data.player_token,
        name: saved.name,
      });
      applyRoomSnapshot(data.room);
      connectWebSocket();
    } catch (_) {
      showToast("Could not reconnect to saved room.", true);
    }
  }

  // ---------- Create Room ----------
  createForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    setError(createError, "");
    let name = createPlayerName.value.trim();
    if (!name) {
      name = getOrCreateGuestProfile().name;
      createPlayerName.value = name;
    }
    const boardSize = Number(customSizeInput.value);
    const minWordLength = Number(minWordLengthInput.value || 3);
    const turnTimerSeconds = Number(turnTimerSelect?.value ?? 60);
    if (!name || name.length < 2) {
      setError(createError, "Please enter a guest nickname (at least 2 characters).");
      return;
    }
    saveGuestName(name);
    if (!Number.isInteger(boardSize) || boardSize < 6 || boardSize > 100) {
      setError(createError, "Board size must be an integer between 6 and 100.");
      return;
    }
    try {
      const res = await fetchWithWake(buildApiUrl("/api/rooms"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          player_name: name,
          board_size: boardSize,
          min_word_length: minWordLength,
          turn_timer_seconds: turnTimerSeconds,
        }),
      }, () => setError(createError, "Game arena is waking up — retrying automatically…"));
      const data = await res.json();
      if (!res.ok) {
        setError(createError, data.detail || "Failed to create room.");
        return;
      }
      setError(createError, "");
      saveSession({
        code: data.code,
        playerId: data.player_id,
        token: data.player_token,
        name,
      });
      applyRoomSnapshot(data.room);
      connectWebSocket();
    } catch (_) {
      setError(createError, "Network error while creating room.");
    }
  });

  // ---------- Join Room ----------
  joinRoomCode.addEventListener("input", () => {
    joinRoomCode.value = joinRoomCode.value.toUpperCase().replace(/[^A-Z0-9]/g, "");
  });

  joinForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    setError(joinError, "");
    const code = joinRoomCode.value.trim().toUpperCase();
    let name = joinPlayerName.value.trim();
    if (!name) {
      name = getOrCreateGuestProfile().name;
      joinPlayerName.value = name;
    }
    if (!code) {
      setError(joinError, "Please enter a valid room invitation code.");
      return;
    }
    if (!name || name.length < 2) {
      setError(joinError, "Please enter a guest nickname (at least 2 characters).");
      return;
    }
    saveGuestName(name);
    const existing = loadSession();
    const recentMatch = loadAndPruneRecentZones().find(
      (z) => z.code === code && String(z.playerName || "").toLowerCase() === name.toLowerCase()
    );
    const tokenHint = existing && existing.code === code && existing.name.toLowerCase() === name.toLowerCase()
      ? existing.token
      : (recentMatch ? recentMatch.token : null);
    try {
      const res = await fetchWithWake(buildApiUrl("/api/rooms/join"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          code,
          player_name: name,
          player_token: tokenHint,
        }),
      }, () => setError(joinError, "Game arena is waking up — retrying automatically…"));
      const data = await res.json();
      if (!res.ok) {
        setError(joinError, data.detail || "Unable to join room.");
        return;
      }
      setError(joinError, "");
      saveSession({
        code: data.code,
        playerId: data.player_id,
        token: data.player_token,
        name,
      });
      applyRoomSnapshot(data.room);
      connectWebSocket();
      showToast(data.reconnected ? `Reconnected to ${data.code}!` : `Joined room ${data.code}!`);
    } catch (_) {
      setError(joinError, "Network error while joining room.");
    }
  });

  // ---------- WebSocket Sync ----------
  function connectWebSocket() {
    if (!session) return;
    closeSocket();
    manualLeave = false;
    const url = buildWsUrl(`/ws/${encodeURIComponent(session.code)}?player_id=${encodeURIComponent(session.playerId)}&token=${encodeURIComponent(session.token)}`);
    wsStatusPill.textContent = "Connecting...";
    ws = new WebSocket(url);

    ws.onopen = () => {
      wsStatusPill.textContent = "Live Sync";
      wsStatusPill.style.borderColor = "rgba(52, 211, 153, 0.55)";
      clearInterval(wsHeartbeatTimer);
      wsHeartbeatTimer = setInterval(() => {
        if (ws && ws.readyState === WebSocket.OPEN) {
          try { ws.send(JSON.stringify({ action: "ping" })); } catch (_) {}
        }
      }, 25000);
    };

    ws.onmessage = (msg) => {
      try {
        const data = JSON.parse(msg.data);
        if (data.type === "room_state" && data.room) {
          handleEventFeedback(data.event);
          applyRoomSnapshot(data.room);
        } else if (data.type === "manual_validation") {
          handleManualValidationResult(data);
        } else if (data.type === "error") {
          showToast(data.message || "Action rejected by server.", true);
        } else if (data.type === "kicked") {
          manualLeave = true;
          closeSocket();
          clearSession();
          showView("home");
          showToast(data.message || "Removed by host.", true);
        }
      } catch (_) {}
    };

    ws.onclose = (ev) => {
      wsStatusPill.textContent = "Reconnecting...";
      wsStatusPill.style.borderColor = "rgba(251, 191, 36, 0.55)";
      if (!manualLeave && session && ev.code !== 4001 && ev.code !== 4002 && ev.code !== 4003) {
        clearTimeout(wsReconnectTimer);
        wsReconnectTimer = setTimeout(connectWebSocket, 1200);
      }
    };
  }

  function sendWs(payload) {
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      showToast("Reconnecting to game server... please try in a moment.", true);
      return false;
    }
    ws.send(JSON.stringify(payload));
    return true;
  }

  function handleEventFeedback(ev) {
    if (!ev) return;
    if (ev.kind === "letter_placed" && ev.move) {
      lastAnimatedCell = { row: ev.move.row, col: ev.move.col, until: performance.now() + 550 };
      if (selectedCell && selectedCell.row === ev.move.row && selectedCell.col === ev.move.col) {
        selectedCell = null;
      }
      if (session && ev.player_id && ev.player_id !== session.playerId) {
        showToast(`${ev.move.player_name} placed '${ev.move.letter}' at ${ev.move.coord}`);
      }
    } else if (ev.kind === "word_claimed" && ev.message) {
      manualSelection = [];
      manualValidation = null;
      interactionMode = "place";
      if (ev.claimed && Array.isArray(ev.claimed.cells)) {
        claimedFlash = {
          cells: new Set(ev.claimed.cells.map(([r, c]) => `${r},${c}`)),
          until: performance.now() + 950,
          color: ev.claimed.player_color || "#10b981",
        };
      }
      showToast(ev.message, false);
    } else if (ev.kind === "turn_timeout" && ev.message) {
      manualSelection = [];
      manualValidation = null;
      selectedCell = null;
      interactionMode = "place";
      showToast(ev.message, false);
    } else if (ev.kind === "game_started") {
      manualSelection = [];
      manualValidation = null;
      interactionMode = "place";
      showToast("Match started!", false);
    } else if (ev.kind === "game_reset") {
      selectedCell = null;
      manualSelection = [];
      manualValidation = null;
      interactionMode = "place";
      hoveredClaimCells.clear();
      showToast("Board reset by host.");
    }
  }

  // ---------- Render Lobby / Game / Finished ----------
  function formatTimerClock(sec) {
    const s = Math.max(0, Math.ceil(Number(sec || 0)));
    const mins = Math.floor(s / 60);
    const rem = s % 60;
    return `${String(mins).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
  }

  function updateTimerVisuals(pct) {
    const clamped = Math.max(0, Math.min(1, Number(pct) || 0));
    const circ = 94.248; // 2 * Math.PI * 15
    if (turnTimerArc) {
      turnTimerArc.style.strokeDashoffset = (circ * (1 - clamped)).toFixed(2);
    }
    if (turnTimerBar) {
      turnTimerBar.style.width = `${(clamped * 100).toFixed(1)}%`;
    }
  }

  function renderTurnTimer() {
    if (!turnTimerPill || !turnTimerText) return;
    const t = roomState?.game?.turn_timer;
    if (!roomState || roomState.status !== "playing" || !t || !t.enabled) {
      turnTimerPill.classList.add("hidden");
      return;
    }
    const dur = Math.max(1, Number(t.duration_seconds || 30));
    turnTimerPill.classList.remove("hidden", "paused", "warning", "critical");
    if (t.status === "paused_solo") {
      const rem = Math.ceil(Number(t.remaining_seconds ?? dur));
      turnTimerPill.classList.add("paused");
      turnTimerText.textContent = `${formatTimerClock(rem)} • Solo Paused`;
      updateTimerVisuals(rem / dur);
      return;
    }
    if (t.status === "paused_claim") {
      turnTimerPill.classList.add("paused");
      turnTimerText.textContent = "Claiming • No Limit";
      updateTimerVisuals(1);
      return;
    }
    if (t.status === "running" && t.deadline_utc) {
      const dlMs = Date.parse(t.deadline_utc);
      const serverNowMs = Date.now() + timerClockOffsetMs;
      const remMs = Math.max(0, dlMs - serverNowMs);
      const remSec = Math.max(0, Math.ceil(remMs / 1000));
      if (remSec <= 5) turnTimerPill.classList.add("critical");
      else if (remSec <= 10) turnTimerPill.classList.add("warning");
      turnTimerText.textContent = formatTimerClock(remSec);
      updateTimerVisuals(remMs / (dur * 1000));
      return;
    }
    const remFallback = Math.ceil(Number(t.remaining_seconds || 0));
    turnTimerPill.classList.add("paused");
    turnTimerText.textContent = formatTimerClock(remFallback);
    updateTimerVisuals(remFallback / dur);
  }

  function applyRoomSnapshot(room) {
    roomState = room;
    const srvNow = room?.game?.turn_timer?.server_now_utc;
    if (srvNow) {
      const parsedSrv = Date.parse(srvNow);
      if (!Number.isNaN(parsedSrv)) {
        timerClockOffsetMs = parsedSrv - Date.now();
      }
    }
    if (!timerIntervalId) {
      timerIntervalId = setInterval(() => {
        if (currentView === "game" && roomState?.status === "playing") {
          renderTurnTimer();
        }
      }, 250);
    }
    recordRecentZone(room);
    if (room.status === "lobby") {
      finishedModal.classList.add("hidden");
      claimModal.classList.add("hidden");
      showView("lobby");
      renderLobby(room);
    } else {
      showView("game");
      renderGame(room);
    }
  }

  function renderLobby(room) {
    const isHost = session && room.host_id === session.playerId;
    const hostPlayer = room.players.find((p) => p.player_id === room.host_id);
    lobbyCode.textContent = room.code;
    lobbyMeta.textContent = `Board: ${room.board_size}×${room.board_size} • Min Word: ${room.rules?.min_word_length || 3} letters • Host: ${hostPlayer ? hostPlayer.name : "-"}`;
    lobbyPlayerCount.textContent = String(room.players.length);

    if (room.players.length < 2) {
      lobbyWaitingText.textContent = "Waiting for more players to join using your room code...";
    } else {
      const online = room.players.filter((p) => p.connected).length;
      lobbyWaitingText.textContent = `${online}/${room.players.length} players connected • Ready to play!`;
    }

    lobbyPlayers.innerHTML = "";
    for (const p of room.players) {
      const row = document.createElement("div");
      row.className = "player-row";
      const left = document.createElement("div");
      left.className = "player-ident";

      const swatch = document.createElement("span");
      swatch.className = "swatch";
      swatch.style.background = p.color;
      left.appendChild(swatch);

      const dot = document.createElement("span");
      dot.className = "status-dot" + (p.connected ? " online" : "");
      dot.title = p.connected ? "Connected" : "Disconnected";
      left.appendChild(dot);

      const nm = document.createElement("strong");
      nm.textContent = p.name;
      left.appendChild(nm);

      if (p.is_host) {
        const tag = document.createElement("span");
        tag.className = "tag tag-host";
        tag.textContent = "HOST";
        left.appendChild(tag);
      }
      if (session && p.player_id === session.playerId) {
        const tag = document.createElement("span");
        tag.className = "tag tag-you";
        tag.textContent = "YOU";
        left.appendChild(tag);
      }

      const right = document.createElement("div");
      right.style.display = "flex";
      right.style.alignItems = "center";
      right.style.gap = "8px";

      const statusTxt = document.createElement("span");
      statusTxt.style.fontSize = "12px";
      statusTxt.style.fontWeight = "700";
      statusTxt.style.color = p.connected ? "#059669" : "#64748b";
      statusTxt.textContent = p.connected ? "Connected" : "Connecting...";
      right.appendChild(statusTxt);

      if (isHost && !p.is_host) {
        const kickBtn = document.createElement("button");
        kickBtn.type = "button";
        kickBtn.className = "btn btn-danger btn-sm";
        kickBtn.textContent = "Remove";
        kickBtn.addEventListener("click", () => {
          sendWs({ action: "kick_player", target_player_id: p.player_id });
        });
        right.appendChild(kickBtn);
      }

      row.appendChild(left);
      row.appendChild(right);
      lobbyPlayers.appendChild(row);
    }

    startGameBtn.classList.toggle("hidden", !isHost);
    lobbyHint.textContent = isHost
      ? "Share the invitation code above, then click Start Game whenever you're ready."
      : "Waiting for the host to start the game...";
  }

  copyCodeBtn.addEventListener("click", async () => {
    if (!roomState) return;
    try {
      await copyTextSafe(roomState.code);
      showToast(`Copied room code ${roomState.code}!`);
    } catch (_) {
      showToast(`Room code: ${roomState.code}`);
    }
  });

  shareInviteBtn.addEventListener("click", async () => {
    if (!roomState) return;
    const baseShare = configuredPublicUrl && !/onrender\.com/i.test(configuredPublicUrl)
      ? configuredPublicUrl
      : window.location.origin;
    const url = `${baseShare}/?room=${encodeURIComponent(roomState.code)}`;
    if (navigator.share) {
      try {
        await navigator.share({
          title: `Join my ScribblePlay room (${roomState.code})`,
          text: `Let's play ScribblePlay! Room code: ${roomState.code}`,
          url,
        });
        return;
      } catch (_) {}
    }
    try {
      await copyTextSafe(url);
      showToast(`Invite link copied! (${url})`);
    } catch (_) {
      showToast(`Share link: ${url}`);
    }
  });

  startGameBtn.addEventListener("click", () => {
    sendWs({ action: "start_game" });
  });

  function doLeaveRoom() {
    if (roomState && session) {
      recordRecentZone(roomState);
    }
    manualLeave = true;
    closeSocket();
    clearSession();
    finishedModal.classList.add("hidden");
    claimModal.classList.add("hidden");
    showView("home");
    resumeBanner.classList.add("hidden");
  }

  leaveLobbyBtn.addEventListener("click", doLeaveRoom);
  leaveGameBtn.addEventListener("click", doLeaveRoom);
  finishedHomeBtn.addEventListener("click", doLeaveRoom);

  gameCodeBadge.addEventListener("click", async () => {
    if (!roomState) return;
    try {
      await copyTextSafe(roomState.code);
      showToast(`Copied room code ${roomState.code}!`);
    } catch (_) {}
  });

  // ---------- Render Active Game ----------
  function renderGame(room) {
    const g = room.game;
    const isHost = session && room.host_id === session.playerId;
    const curId = g.current_turn_player_id;
    const isMyTurn = Boolean(session && room.status === "playing" && curId === session.playerId);
    const curPlayer = room.players.find((p) => p.player_id === curId);
    const pending = g.pending_claim;

    gameCodeBadge.textContent = `Room: ${room.code}`;
    gameBoardSpec.textContent = `${g.board_size}×${g.board_size}`;
    turnCounterBadge.textContent = `Turn #${g.turn_number}`;

    if (room.status === "finished") {
      turnBannerText.textContent = "Match Finished";
      turnBanner.classList.remove("mine");
    } else if (pending) {
      const claimer = pending.player_id === session?.playerId;
      turnBannerText.textContent = claimer ? "YOUR TURN — Claim a word!" : `${pending.player_name} is choosing a word...`;
      turnBanner.classList.toggle("mine", claimer);
    } else if (isMyTurn) {
      turnBannerText.textContent = "YOUR TURN — Place a letter";
      turnBanner.classList.add("mine");
    } else {
      turnBannerText.textContent = curPlayer ? `${curPlayer.name}'s Turn` : "Waiting...";
      turnBanner.classList.remove("mine");
    }

    renderTurnTimer();
    pendingBanner.classList.toggle("hidden", !pending);

    // Host actions
    resetGameBtn.classList.toggle("hidden", !isHost);
    endGameBtn.classList.toggle("hidden", !isHost || room.status === "finished");
    const showPass = Boolean(isHost && room.status === "playing" && curPlayer && !curPlayer.connected);
    passTurnBtn.classList.toggle("hidden", !showPass);

    // Auto-fit zoom on board size initialization or reset
    if (lastBoardSize !== g.board_size) {
      lastBoardSize = g.board_size;
      userZoomed = false;
      requestAnimationFrame(() => fitZoomToViewport());
    }

    // Scoreboard with subtle count-bump animation when points increase
    scoreboardList.innerHTML = "";
    const sortedPlayers = [...room.players].sort((a, b) => b.score - a.score);
    for (const p of sortedPlayers) {
      const row = document.createElement("div");
      row.className = "score-row" + (p.player_id === curId && room.status === "playing" ? " active-turn" : "");
      row.style.setProperty("--player-color", p.color || "#2563eb");

      const left = document.createElement("div");
      left.className = "player-ident";
      const sw = document.createElement("span");
      sw.className = "swatch";
      sw.style.background = p.color;
      left.appendChild(sw);

      const dot = document.createElement("span");
      dot.className = "status-dot" + (p.connected ? " online" : "");
      left.appendChild(dot);

      const nm = document.createElement("span");
      nm.style.fontWeight = "700";
      nm.textContent = p.name + (session && p.player_id === session.playerId ? " (You)" : "");
      left.appendChild(nm);

      if (p.is_host) {
        const tag = document.createElement("span");
        tag.className = "tag tag-host";
        tag.textContent = "HOST";
        left.appendChild(tag);
      }

      const prevScore = prevScores.get(p.player_id);
      const bumped = prevScore !== undefined && p.score > prevScore;
      prevScores.set(p.player_id, p.score);

      const right = document.createElement("div");
      right.className = "score-val" + (bumped ? " bump" : "");
      right.textContent = String(p.score);

      row.appendChild(left);
      row.appendChild(right);
      scoreboardList.appendChild(row);
    }

    // Claimed words history with WordNet POS + definition
    const claimed = g.claimed_words || [];
    claimedCountBadge.textContent = String(claimed.length);
    if (claimed.length === 0) {
      claimedWordsList.innerHTML = `<div style="font-size:12.5px;color:#64748b;">No words claimed yet.</div>`;
    } else {
      claimedWordsList.innerHTML = "";
      for (const cw of [...claimed].reverse()) {
        const row = document.createElement("div");
        row.className = "claimed-item claimed-item-wrap";
        row.style.setProperty("--player-color", cw.player_color || "#7c3aed");
        const posHtml = cw.part_of_speech
          ? `<span class="pos-badge">${escapeHtml(cw.part_of_speech)}</span>`
          : "";
        const defText = cw.definition || "Definition unavailable";
        const defClass = defText === "Definition unavailable" ? "word-def-line unavailable" : "word-def-line";
        row.innerHTML = `
          <div class="claimed-item-top">
            <span>
              <strong style="color:${escapeHtml(cw.player_color)}">${escapeHtml(cw.word)}</strong>${posHtml}
              <span style="color:#475569;font-size:11px;font-weight:600;"> • ${escapeHtml(cw.player_name)} • ${escapeHtml(cw.direction_label)} (${escapeHtml(cw.coord_range)})</span>
            </span>
            <strong style="color:#059669;font-family:var(--font-mono);">+${cw.score}</strong>
          </div>
          <div class="${defClass}">${escapeHtml(defText)}</div>
        `;
        row.addEventListener("mouseenter", () => {
          hoveredClaimCells = new Set((cw.cells || []).map(([r, c]) => `${r},${c}`));
          requestDraw();
        });
        row.addEventListener("mouseleave", () => {
          hoveredClaimCells.clear();
          requestDraw();
        });
        claimedWordsList.appendChild(row);
      }
    }

    // Move history (highlight newest move & timeout events cleanly)
    const moves = g.move_history || [];
    movesCountBadge.textContent = String(g.moves_count || moves.length);
    if (moves.length === 0) {
      moveHistoryList.innerHTML = `<div class="empty-muted">No moves played yet.</div>`;
    } else {
      moveHistoryList.innerHTML = "";
      const reversedMoves = [...moves].reverse();
      reversedMoves.forEach((mv, idx) => {
        const isLatest = idx === 0;
        const row = document.createElement("div");
        row.className = "move-item" + (isLatest ? " latest" : "") + (mv.timeout ? " timeout" : "");
        const badgeHtml = isLatest ? `<span class="latest-pill">Latest</span>` : "";
        if (mv.timeout) {
          row.innerHTML = `
            <span>#${mv.move_number} <strong style="color:${escapeHtml(mv.player_color)}">${escapeHtml(mv.player_name)}</strong> ${escapeHtml(mv.message || "timed out — turn passed")}</span>
            ${badgeHtml}
          `;
        } else {
          const claimTxt = mv.claimed_word ? ` → <strong>${escapeHtml(mv.claimed_word)}</strong> (+${mv.points})` : "";
          row.innerHTML = `
            <span>#${mv.move_number} <strong style="color:${escapeHtml(mv.player_color)}">${escapeHtml(mv.player_name)}</strong> placed <strong>${escapeHtml(mv.letter)}</strong> at ${escapeHtml(mv.coord)}${claimTxt}</span>
            ${badgeHtml}
          `;
        }
        moveHistoryList.appendChild(row);
      });
    }

    // Rules box
    const rules = g.rules || {};
    const timerSec = Number(rules.turn_timer_seconds || 0);
    const timerLabel = timerSec > 0 ? `${timerSec}s (placement only)` : "Off";
    rulesSummaryBox.innerHTML = `
      • Min length: <strong>${rules.min_word_length || 3}</strong> letters (configurable)<br/>
      • Directions: <strong>Left→Right</strong>, <strong>Top→Bottom</strong> (no diagonals)<br/>
      • Turn Timer: <strong>${escapeHtml(timerLabel)}</strong><br/>
      • Claims: <strong>Max ${rules.max_claims_per_turn || 1}</strong> newly completed word/turn<br/>
      • Placement: <strong>${escapeHtml(rules.placement_restriction || "anywhere")}</strong><br/>
      • Dictionary: Common English + WordNet (${dictBadge.textContent})
    `;

    // Claim modal
    if (room.status === "playing" && pending && session && pending.player_id === session.playerId) {
      renderClaimModal(pending);
    } else {
      claimModal.classList.add("hidden");
    }

    // End game modal
    if (room.status === "finished") {
      renderFinishedModal(room);
    } else {
      finishedModal.classList.add("hidden");
    }

    syncPlacementControls();
    requestDraw();
  }

  function renderClaimModal(pending) {
    claimOptions.innerHTML = "";
    claimSubtitle.textContent = `Placing ${pending.placed.letter} at ${pending.placed.coord} completed ${pending.candidates.length} eligible word${pending.candidates.length > 1 ? "s" : ""}. Choose ONE to claim:`;
    for (const cand of pending.candidates) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "claim-option";
      btn.dataset.instanceId = cand.instance_id;
      const posBadge = cand.part_of_speech
        ? `<span class="pos-badge">${escapeHtml(cand.part_of_speech)}</span>`
        : "";
      const defTxt = cand.definition || "Definition unavailable";
      const defCls = defTxt === "Definition unavailable" ? "word-def-line unavailable" : "word-def-line";
      btn.innerHTML = `
        <div>
          <div style="font-size:17px;font-weight:900;letter-spacing:0.06em;">${escapeHtml(cand.word)}${posBadge}</div>
          <div style="font-size:11.5px;color:#475569;font-weight:600;">${escapeHtml(cand.direction_label)} • ${escapeHtml(cand.coord_range)} • ${cand.length} letters</div>
          <div class="${defCls}">${escapeHtml(defTxt)}</div>
        </div>
        <span style="font-family:var(--font-mono);font-size:15px;font-weight:900;color:#059669;">+${cand.score} pts</span>
      `;
      btn.addEventListener("mouseenter", () => {
        hoveredClaimCells = new Set((cand.cells || []).map(([r, c]) => `${r},${c}`));
        requestDraw();
      });
      btn.addEventListener("mouseleave", () => {
        hoveredClaimCells.clear();
        requestDraw();
      });
      btn.addEventListener("click", () => {
        hoveredClaimCells.clear();
        sendWs({ action: "claim_word", instance_id: cand.instance_id });
      });
      claimOptions.appendChild(btn);
    }
    claimModal.classList.remove("hidden");
  }

  skipClaimBtn.addEventListener("click", () => {
    hoveredClaimCells.clear();
    sendWs({ action: "skip_claim" });
  });

  function renderFinishedModal(room) {
    const sorted = [...room.players].sort((a, b) => b.score - a.score);
    const winners = (room.game.winner_ids || []).map((id) => room.players.find((p) => p.player_id === id)).filter(Boolean);
    if (winners.length === 1) {
      winnerBanner.textContent = `${winners[0].name} Wins! (${winners[0].score} pts)`;
    } else if (winners.length > 1) {
      winnerBanner.textContent = `Tie Game: ${winners.map((w) => w.name).join(" & ")} (${winners[0].score} pts)`;
    } else {
      winnerBanner.textContent = "Match Ended (0 pts)";
    }
    const reason = room.game.ended_reason;
    finishedReason.textContent = reason === "board_full"
      ? "The board is completely filled."
      : (reason === "host_ended" ? "Ended by the host." : "Match complete.");
    finalStandings.innerHTML = "";
    sorted.forEach((p, idx) => {
      const row = document.createElement("div");
      row.className = "player-row";
      row.innerHTML = `
        <div class="player-ident">
          <strong style="color:#475569;">#${idx + 1}</strong>
          <span class="swatch" style="background:${escapeHtml(p.color)}"></span>
          <strong>${escapeHtml(p.name)}</strong>
        </div>
        <div class="score-val">${p.score} pts</div>
      `;
      finalStandings.appendChild(row);
    });
    finishedModal.classList.remove("hidden");
  }

  // ---------- Host Confirmation Modals ----------
  function askConfirm(title, body, onConfirm) {
    confirmTitle.textContent = title;
    confirmBody.textContent = body;
    confirmCallback = onConfirm;
    confirmModal.classList.remove("hidden");
  }

  confirmCancelBtn.addEventListener("click", () => {
    confirmModal.classList.add("hidden");
    confirmCallback = null;
  });

  confirmOkBtn.addEventListener("click", () => {
    confirmModal.classList.add("hidden");
    const cb = confirmCallback;
    confirmCallback = null;
    if (cb) cb();
  });

  resetGameBtn.addEventListener("click", () => {
    askConfirm("Reset Game Board?", "This clears all placed letters, scores, and move history for everyone in the room.", () => {
      sendWs({ action: "reset_game" });
    });
  });

  endGameBtn.addEventListener("click", () => {
    askConfirm("End Match Now?", "This finishes the game for all players and shows final standings.", () => {
      sendWs({ action: "end_game" });
    });
  });

  passTurnBtn.addEventListener("click", () => {
    sendWs({ action: "pass_turn" });
  });

  // ---------- Placement Controls ----------
  function canPlaceRightNow() {
    if (!roomState || !session || roomState.status !== "playing") return false;
    const g = roomState.game;
    return !g.pending_claim && g.current_turn_player_id === session.playerId;
  }

  function setInteractionMode(mode) {
    interactionMode = mode === "select_word" ? "select_word" : "place";
    if (interactionMode === "place") {
      manualSelection = [];
      manualValidation = null;
    } else {
      selectedCell = null;
      letterInput.value = "";
    }
    syncPlacementControls();
    requestDraw();
  }

  modePlaceBtn.addEventListener("click", () => setInteractionMode("place"));
  modeSelectWordBtn.addEventListener("click", () => {
    if (!canPlaceRightNow()) {
      showToast("You can select words only during your turn.", true);
      return;
    }
    setInteractionMode("select_word");
  });

  function toggleManualCell(row, col) {
    const idx = manualSelection.findIndex((p) => p.row === row && p.col === col);
    if (idx >= 0) {
      manualSelection.splice(idx, 1);
    } else {
      manualSelection.push({ row, col });
    }
    manualValidation = null;
    syncPlacementControls();
    requestDraw();
  }

  function handleManualValidationResult(data) {
    manualValidation = data;
    syncPlacementControls();
    requestDraw();
  }

  validateManualBtn.addEventListener("click", () => {
    if (!canPlaceRightNow() || manualSelection.length === 0) return;
    sendWs({
      action: "validate_manual_word",
      cells: manualSelection.map((p) => [p.row, p.col]),
    });
  });

  claimManualBtn.addEventListener("click", () => {
    if (!canPlaceRightNow() || !manualValidation || !manualValidation.ok) return;
    sendWs({
      action: "claim_manual_word",
      cells: manualSelection.map((p) => [p.row, p.col]),
    });
  });

  clearManualBtn.addEventListener("click", () => {
    manualSelection = [];
    manualValidation = null;
    syncPlacementControls();
    requestDraw();
  });

  function getClientDirectionError(selection) {
    if (!selection || selection.length < 2) return null;
    const rows = new Set(selection.map((p) => p.row));
    const cols = new Set(selection.map((p) => p.col));
    const isH = rows.size === 1;
    const isV = cols.size === 1;
    if (!isH && !isV) {
      return "Letters must be in a straight horizontal or vertical line.";
    }
    if (isH) {
      const cSeq = selection.map((p) => p.col);
      const sorted = [...cSeq].sort((a, b) => a - b);
      if (sorted[sorted.length - 1] - sorted[0] + 1 !== cSeq.length) {
        return "Selected cells are not consecutive.";
      }
      const isLtr = cSeq.every((c, i) => i === 0 || c === cSeq[i - 1] + 1);
      if (!isLtr) {
        const isRtl = cSeq.every((c, i) => i === 0 || c === cSeq[i - 1] - 1);
        return isRtl
          ? "Right → Left direction is not allowed. Words must read Left → Right."
          : "Letters must be selected in Left → Right order.";
      }
      return null;
    }
    const rSeq = selection.map((p) => p.row);
    const sorted = [...rSeq].sort((a, b) => a - b);
    if (sorted[sorted.length - 1] - sorted[0] + 1 !== rSeq.length) {
      return "Selected cells are not consecutive.";
    }
    const isTtb = rSeq.every((r, i) => i === 0 || r === rSeq[i - 1] + 1);
    if (!isTtb) {
      const isBtt = rSeq.every((r, i) => i === 0 || r === rSeq[i - 1] - 1);
      return isBtt
        ? "Bottom → Top direction is not allowed. Words must read Top → Bottom."
        : "Letters must be selected in Top → Bottom order.";
    }
    return null;
  }

  function syncPlacementControls() {
    const canAct = canPlaceRightNow();
    if (!canAct && interactionMode === "select_word") {
      interactionMode = "place";
      manualSelection = [];
      manualValidation = null;
    }

    modePlaceBtn.classList.toggle("active", interactionMode === "place");
    modeSelectWordBtn.classList.toggle("active", interactionMode === "select_word");
    modeSelectWordBtn.disabled = !canAct;
    placeLetterControls.classList.toggle("hidden", interactionMode !== "place");
    manualSelectControls.classList.toggle("hidden", interactionMode !== "select_word");

    const letter = letterInput.value.toUpperCase().replace(/[^A-Z]/g, "").slice(0, 1);
    letterInput.value = letter;

    if (interactionMode === "select_word") {
      selectedCellBadge.textContent = `Word Cells: ${manualSelection.length}`;
      const previewLetters = manualSelection
        .map((p) => {
          const ch = roomState?.game?.board?.[p.row]?.[p.col] || ".";
          return ch === "." ? "□" : ch;
        })
        .join(" ");
      const coordList = manualSelection.map((p) => coordLabel(p.row, p.col)).join(", ");
      manualPreviewText.textContent = manualSelection.length
        ? `Selected (${manualSelection.length}): ${previewLetters}  [${coordList}]`
        : "Click occupied letters on the board to select a word (click again to deselect).";

      const exactSeqKey = manualSelection.map((p) => `${p.row},${p.col}`).join("|");
      const isExactClaimedInstance = manualSelection.length >= 2 && (roomState?.game?.claimed_words || []).some(
        (cw) => Array.isArray(cw.cells) && cw.cells.map(([r, c]) => `${r},${c}`).join("|") === exactSeqKey
      );
      const clientDirError = getClientDirectionError(manualSelection);

      // Update floating word preview HUD over board stage
      if (floatingWordHud) {
        floatingWordHud.classList.remove("hidden", "valid", "invalid");
        hudTilePreview.innerHTML = "";
        if (manualSelection.length === 0) {
          hudTilePreview.innerHTML = `<span class="hud-mini-tile empty">?</span>`;
        } else {
          for (const p of manualSelection) {
            const ch = roomState?.game?.board?.[p.row]?.[p.col] || ".";
            const chip = document.createElement("span");
            chip.className = "hud-mini-tile" + (ch === "." ? " empty" : "");
            chip.textContent = ch === "." ? "□" : ch;
            hudTilePreview.appendChild(chip);
          }
        }
        if (manualValidation) {
          floatingWordHud.classList.add(manualValidation.ok ? "valid" : "invalid");
          hudStatusText.textContent = manualValidation.ok
            ? `${manualValidation.word} • +${manualValidation.score} pts (${manualValidation.direction_label})`
            : (manualValidation.message || "Invalid selection.");
        } else if (isExactClaimedInstance) {
          floatingWordHud.classList.add("invalid");
          hudStatusText.textContent = "This word instance has already been claimed.";
        } else if (clientDirError) {
          floatingWordHud.classList.add("invalid");
          hudStatusText.textContent = clientDirError;
        } else {
          hudStatusText.textContent = manualSelection.length
            ? "Click Validate Word below to check dictionary & score."
            : "Tap occupied letters Left → Right or Top → Bottom (letters can overlap claimed words).";
        }
      }

      validateManualBtn.disabled = !(canAct && manualSelection.length > 0);

      if (manualValidation) {
        manualFeedback.classList.remove("hidden", "valid", "invalid");
        if (manualValidation.ok) {
          manualFeedback.classList.add("valid");
          const posStr = manualValidation.part_of_speech ? ` [${manualValidation.part_of_speech}]` : "";
          const defStr = manualValidation.definition || "Definition unavailable";
          manualFeedback.textContent = `${manualValidation.word}${posStr} — ${manualValidation.length} letters (+${manualValidation.score} pts) • ${manualValidation.direction_label} (${manualValidation.coord_range}) — ${defStr}`;
          claimManualBtn.classList.remove("hidden");
          claimManualBtn.disabled = !canAct;
        } else {
          manualFeedback.classList.add("invalid");
          manualFeedback.textContent = manualValidation.message || "Invalid word selection.";
          claimManualBtn.classList.add("hidden");
          claimManualBtn.disabled = true;
        }
      } else if (isExactClaimedInstance) {
        manualFeedback.classList.remove("hidden", "valid", "invalid");
        manualFeedback.classList.add("invalid");
        manualFeedback.textContent = "This word instance has already been claimed.";
        claimManualBtn.classList.add("hidden");
        claimManualBtn.disabled = true;
      } else if (clientDirError) {
        manualFeedback.classList.remove("hidden", "valid", "invalid");
        manualFeedback.classList.add("invalid");
        manualFeedback.textContent = clientDirError;
        claimManualBtn.classList.add("hidden");
        claimManualBtn.disabled = true;
      } else {
        manualFeedback.classList.add("hidden");
        manualFeedback.textContent = "";
        claimManualBtn.classList.add("hidden");
        claimManualBtn.disabled = true;
      }
      return;
    }

    if (floatingWordHud) {
      floatingWordHud.classList.add("hidden");
    }

    if (selectedTileSlot && selectedTileLetter && selectedTileCoord) {
      selectedTileLetter.textContent = letter || "?";
      selectedTileCoord.textContent = selectedCell ? coordLabel(selectedCell.row, selectedCell.col) : "--";
      selectedTileSlot.classList.toggle("ready", Boolean(canAct && selectedCell && letter.length === 1));
    }

    if (selectedCell) {
      selectedCellBadge.textContent = `Selected: ${coordLabel(selectedCell.row, selectedCell.col)}`;
    } else {
      selectedCellBadge.textContent = "Selected: None";
    }

    if (!roomState) return;
    if (!canAct) {
      placementInstruction.textContent = roomState.game.pending_claim
        ? "Waiting for pending word claim choice..."
        : "Watch the board — controls unlock on your turn.";
    } else if (!selectedCell) {
      placementInstruction.textContent = "Click any empty cell on the board, then pick or type A–Z (or switch to Select Word).";
    } else if (!letter) {
      placementInstruction.textContent = `Selected ${coordLabel(selectedCell.row, selectedCell.col)} — pick or type A–Z.`;
    } else {
      placementInstruction.textContent = `Confirm placing '${letter}' at ${coordLabel(selectedCell.row, selectedCell.col)}.`;
    }

    confirmMoveBtn.disabled = !(canAct && selectedCell && letter.length === 1);
    letterInput.disabled = !canAct;
    for (const btn of keyboardRack.querySelectorAll(".key-tile")) {
      btn.disabled = !canAct;
      btn.classList.toggle("active", Boolean(letter && btn.dataset.letter === letter));
    }
  }

  letterInput.addEventListener("input", syncPlacementControls);
  clearSelectionBtn.addEventListener("click", () => {
    selectedCell = null;
    letterInput.value = "";
    syncPlacementControls();
    requestDraw();
  });

  function submitPlacement() {
    if (!canPlaceRightNow() || !selectedCell) return;
    const letter = letterInput.value.toUpperCase().replace(/[^A-Z]/g, "").slice(0, 1);
    if (!letter) {
      showToast("Pick or type an alphabet A–Z first.", true);
      return;
    }
    const moveId = `mv-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const ok = sendWs({
      action: "place_letter",
      row: selectedCell.row,
      col: selectedCell.col,
      letter,
      client_move_id: moveId,
    });
    if (ok) {
      letterInput.value = "";
      syncPlacementControls();
    }
  }

  confirmMoveBtn.addEventListener("click", submitPlacement);

  // ---------- How to Play Manual ----------
  function renderManualStep(stepIdx) {
    manualStep = Math.max(0, Math.min(MANUAL_TOTAL_STEPS - 1, Number(stepIdx) || 0));
    document.querySelectorAll("#manualBody .manual-section").forEach((sec) => {
      sec.classList.toggle("hidden", Number(sec.dataset.step) !== manualStep);
    });
    if (manualNavTabs) {
      manualNavTabs.querySelectorAll(".manual-tab").forEach((tab) => {
        const active = Number(tab.dataset.step) === manualStep;
        tab.classList.toggle("active", active);
        if (active) {
          tab.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "center" });
        }
      });
    }
    const pct = ((manualStep + 1) / MANUAL_TOTAL_STEPS) * 100;
    if (manualProgressBar) manualProgressBar.style.width = `${pct.toFixed(2)}%`;
    if (manualProgressText) manualProgressText.textContent = `Section ${manualStep + 1} of ${MANUAL_TOTAL_STEPS}`;
    if (manualPrevBtn) manualPrevBtn.disabled = manualStep === 0;
    if (manualNextBtn) {
      manualNextBtn.textContent = manualStep === MANUAL_TOTAL_STEPS - 1 ? "Done" : "Next →";
    }
    const bodyEl = document.getElementById("manualBody");
    if (bodyEl) bodyEl.scrollTop = 0;
  }

  function openManual(startStep = 0) {
    if (!manualModal) return;
    renderManualStep(startStep);
    manualModal.classList.remove("hidden");
  }

  function closeManual() {
    if (!manualModal) return;
    manualModal.classList.add("hidden");
  }

  if (homeHowToPlayBtn) homeHowToPlayBtn.addEventListener("click", () => openManual(0));
  if (gameHowToPlayBtn) gameHowToPlayBtn.addEventListener("click", () => openManual(0));
  if (closeManualBtn) closeManualBtn.addEventListener("click", closeManual);
  if (manualModal) {
    manualModal.addEventListener("click", (e) => {
      if (e.target === manualModal) closeManual();
    });
  }
  if (manualNavTabs) {
    manualNavTabs.querySelectorAll(".manual-tab").forEach((tab) => {
      tab.addEventListener("click", () => renderManualStep(Number(tab.dataset.step)));
    });
  }
  if (manualPrevBtn) {
    manualPrevBtn.addEventListener("click", () => {
      if (manualStep > 0) renderManualStep(manualStep - 1);
    });
  }
  if (manualNextBtn) {
    manualNextBtn.addEventListener("click", () => {
      if (manualStep < MANUAL_TOTAL_STEPS - 1) {
        renderManualStep(manualStep + 1);
      } else {
        closeManual();
      }
    });
  }

  // Physical keyboard support inside game view & manual modal
  window.addEventListener("keydown", (e) => {
    if (manualModal && !manualModal.classList.contains("hidden")) {
      if (e.key === "Escape") {
        closeManual();
        return;
      }
      if (e.key === "ArrowRight" && manualStep < MANUAL_TOTAL_STEPS - 1) {
        e.preventDefault();
        renderManualStep(manualStep + 1);
        return;
      }
      if (e.key === "ArrowLeft" && manualStep > 0) {
        e.preventDefault();
        renderManualStep(manualStep - 1);
        return;
      }
      return;
    }
    if (currentView !== "game" || !roomState || roomState.status !== "playing") return;
    if (!confirmModal.classList.contains("hidden") || !claimModal.classList.contains("hidden")) return;
    const tag = document.activeElement?.tagName;
    if (tag === "INPUT" && document.activeElement !== letterInput) return;

    if (e.key === "Escape") {
      selectedCell = null;
      letterInput.value = "";
      syncPlacementControls();
      requestDraw();
      return;
    }
    if (e.key === "Enter" && canPlaceRightNow() && selectedCell && letterInput.value) {
      e.preventDefault();
      submitPlacement();
      return;
    }
    if (/^[a-zA-Z]$/.test(e.key) && !e.ctrlKey && !e.metaKey && !e.altKey) {
      if (canPlaceRightNow() && document.activeElement !== letterInput) {
        letterInput.value = e.key.toUpperCase();
        syncPlacementControls();
      }
      return;
    }
    if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(e.key)) {
      const sz = roomState.game.board_size;
      if (!selectedCell) {
        selectedCell = { row: 0, col: 0 };
      } else {
        let { row, col } = selectedCell;
        if (e.key === "ArrowUp") row = Math.max(0, row - 1);
        if (e.key === "ArrowDown") row = Math.min(sz - 1, row + 1);
        if (e.key === "ArrowLeft") col = Math.max(0, col - 1);
        if (e.key === "ArrowRight") col = Math.min(sz - 1, col + 1);
        selectedCell = { row, col };
      }
      e.preventDefault();
      syncPlacementControls();
      requestDraw();
    }
  });

  // ---------- High-DPI Canvas Board Renderer (6x6 .. 100x100 at 60fps) ----------
  function getLayoutMetrics() {
    const size = roomState?.game?.board_size || 10;
    let baseCell = 42;
    if (size > 12 && size <= 20) baseCell = 36;
    else if (size > 20 && size <= 40) baseCell = 28;
    else if (size > 40) baseCell = 24;
    const cellPx = Math.max(12, Math.round(baseCell * zoom));
    const headerW = Math.max(30, Math.round(34 * Math.min(1.2, Math.max(0.75, zoom))));
    const headerH = Math.max(24, Math.round(28 * Math.min(1.2, Math.max(0.75, zoom))));
    return { size, cellPx, headerW, headerH };
  }

  function fitZoomToViewport() {
    const size = roomState?.game?.board_size || 10;
    const vw = Math.max(240, boardViewport.clientWidth - 62);
    const vh = Math.max(240, boardViewport.clientHeight - 54);
    let baseCell = 42;
    if (size > 12 && size <= 20) baseCell = 36;
    else if (size > 20 && size <= 40) baseCell = 28;
    else if (size > 40) baseCell = 24;
    if (size <= 25) {
      const target = Math.min(vw / size, vh / size);
      zoom = Math.max(0.45, Math.min(1.9, Number((target / baseCell).toFixed(2))));
    } else {
      zoom = 1.0;
    }
    zoomLabel.textContent = `${Math.round(zoom * 100)}%`;
    requestDraw();
  }

  zoomOutBtn.addEventListener("click", () => {
    userZoomed = true;
    zoom = Math.max(0.4, Number((zoom - 0.15).toFixed(2)));
    zoomLabel.textContent = `${Math.round(zoom * 100)}%`;
    requestDraw();
  });

  zoomInBtn.addEventListener("click", () => {
    userZoomed = true;
    zoom = Math.min(2.4, Number((zoom + 0.15).toFixed(2)));
    zoomLabel.textContent = `${Math.round(zoom * 100)}%`;
    requestDraw();
  });

  zoomFitBtn.addEventListener("click", () => {
    userZoomed = false;
    fitZoomToViewport();
  });

  window.addEventListener("resize", () => {
    if (currentView === "game" && roomState && !userZoomed) {
      fitZoomToViewport();
    }
  });

  function applyMobileTab(chosen) {
    if (!mobileSidebarTabs) return;
    mobileSidebarTabs.querySelectorAll(".mobile-tab").forEach((b) => b.classList.toggle("active", (b.dataset.tab || "all") === chosen));
    document.querySelectorAll(".sidebar .panel").forEach((panel) => {
      const name = panel.dataset.panel || "";
      const show = chosen === "all" || chosen === name;
      panel.classList.toggle("mobile-hidden", !show);
    });
  }

  if (mobileSidebarTabs) {
    mobileSidebarTabs.querySelectorAll(".mobile-tab").forEach((tabBtn) => {
      tabBtn.addEventListener("click", () => {
        applyMobileTab(tabBtn.dataset.tab || "scores");
      });
    });
    applyMobileTab("scores");
  }

  boardViewport.addEventListener("wheel", (e) => {
    if (e.ctrlKey || e.metaKey) {
      e.preventDefault();
      zoom = Math.max(0.4, Math.min(2.4, Number((zoom + (e.deltaY < 0 ? 0.1 : -0.1)).toFixed(2))));
      zoomLabel.textContent = `${Math.round(zoom * 100)}%`;
      requestDraw();
    }
  }, { passive: false });

  function canvasCellAt(clientX, clientY) {
    const rect = boardCanvas.getBoundingClientRect();
    const x = clientX - rect.left;
    const y = clientY - rect.top;
    const { size, cellPx, headerW, headerH } = getLayoutMetrics();
    const col = Math.floor((x - headerW) / cellPx);
    const row = Math.floor((y - headerH) / cellPx);
    if (row < 0 || row >= size || col < 0 || col >= size) return null;
    return { row, col };
  }

  boardCanvas.addEventListener("mousemove", (e) => {
    const cell = canvasCellAt(e.clientX, e.clientY);
    if (
      (cell && (!hoverCell || hoverCell.row !== cell.row || hoverCell.col !== cell.col)) ||
      (!cell && hoverCell)
    ) {
      hoverCell = cell;
      requestDraw();
    }
  });

  boardCanvas.addEventListener("mouseleave", () => {
    if (hoverCell) {
      hoverCell = null;
      requestDraw();
    }
  });

  boardCanvas.addEventListener("click", (e) => {
    if (!roomState || roomState.status !== "playing") return;
    const cell = canvasCellAt(e.clientX, e.clientY);
    if (!cell) return;
    if (interactionMode === "select_word") {
      if (!canPlaceRightNow()) {
        showToast("Only the active player can select a word on their turn.", true);
        return;
      }
      toggleManualCell(cell.row, cell.col);
      return;
    }
    const ch = roomState.game.board[cell.row]?.[cell.col] || ".";
    if (ch !== ".") {
      showToast(`Cell ${coordLabel(cell.row, cell.col)} already contains '${ch}'.`, true);
      return;
    }
    selectedCell = cell;
    syncPlacementControls();
    requestDraw();
    if (canPlaceRightNow()) {
      letterInput.focus();
    }
  });

  function getClaimedCellSet() {
    const out = new Set();
    const g = roomState?.game;
    if (!g) return out;
    for (const pair of g.claimed_coords || []) {
      if (Array.isArray(pair) && pair.length === 2) {
        out.add(`${pair[0]},${pair[1]}`);
      }
    }
    for (const cw of g.claimed_words || []) {
      for (const [rr, cc] of cw.cells || []) {
        out.add(`${rr},${cc}`);
      }
    }
    return out;
  }

  function requestDraw() {
    if (drawScheduled) return;
    drawScheduled = true;
    requestAnimationFrame(() => {
      drawScheduled = false;
      drawBoard();
    });
  }

  function drawBoard() {
    if (!roomState || !roomState.game) return;
    const g = roomState.game;
    const { size, cellPx, headerW, headerH } = getLayoutMetrics();
    const totalW = headerW + size * cellPx + 2;
    const totalH = headerH + size * cellPx + 2;
    const dpr = window.devicePixelRatio || 1;

    if (boardCanvas.width !== Math.round(totalW * dpr) || boardCanvas.height !== Math.round(totalH * dpr)) {
      boardCanvas.width = Math.round(totalW * dpr);
      boardCanvas.height = Math.round(totalH * dpr);
      boardCanvas.style.width = `${totalW}px`;
      boardCanvas.style.height = `${totalH}px`;
    }

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, totalW, totalH);

    // Build fast lookup sets for claimed coordinates and pending-candidate cells
    const claimedCells = getClaimedCellSet();
    const pendingCells = new Set();
    if (g.pending_claim && Array.isArray(g.pending_claim.candidates)) {
      for (const cand of g.pending_claim.candidates) {
        for (const [rr, cc] of cand.cells || []) {
          pendingCells.add(`${rr},${cc}`);
        }
      }
    }
    const manualSet = new Set(manualSelection.map((p) => `${p.row},${p.col}`));

    // Header backgrounds (crisp airy daylight slate)
    ctx.fillStyle = "#eef2fb";
    ctx.fillRect(0, 0, totalW, headerH);
    ctx.fillRect(0, 0, headerW, totalH);

    ctx.font = `800 ${Math.max(9, Math.min(12, Math.floor(cellPx * 0.34)))}px JetBrains Mono, Consolas, monospace`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";

    for (let c = 0; c < size; c++) {
      const hotCol = (hoverCell && hoverCell.col === c) || (selectedCell && selectedCell.col === c);
      ctx.fillStyle = hotCol ? "#2563eb" : "#64748b";
      ctx.fillText(colLabel(c), headerW + c * cellPx + cellPx / 2, headerH / 2);
    }
    for (let r = 0; r < size; r++) {
      const hotRow = (hoverCell && hoverCell.row === r) || (selectedCell && selectedCell.row === r);
      ctx.fillStyle = hotRow ? "#2563eb" : "#64748b";
      ctx.fillText(String(r + 1), headerW / 2, headerH + r * cellPx + cellPx / 2);
    }

    const players = roomState.players || [];
    const myIdx = session ? (g.players_index?.[session.playerId] ?? -1) : -1;
    const now = performance.now();
    const animating = lastAnimatedCell && now < lastAnimatedCell.until;
    const celebrating = claimedFlash && now < claimedFlash.until;
    const letterFontPx = Math.max(10, Math.floor(cellPx * 0.50));
    ctx.font = `900 ${letterFontPx}px Inter, Segoe UI, sans-serif`;

    for (let r = 0; r < size; r++) {
      const rowStr = g.board[r] || "";
      const ownerRow = g.owners[r] || [];
      const y = headerH + r * cellPx;

      for (let c = 0; c < size; c++) {
        const x = headerW + c * cellPx;
        const ch = rowStr[c] || ".";
        const ownerIdx = ownerRow[c] ?? -1;
        const key = `${r},${c}`;
        const isEmpty = ch === ".";
        const isMine = !isEmpty && ownerIdx === myIdx;
        const ownerColor = (!isEmpty && players[ownerIdx]?.color) || "#7c3aed";
        const isClaimed = claimedCells.has(key);
        const isHoveredClaim = hoveredClaimCells.has(key);
        const isPendingCand = pendingCells.has(key);
        const isManualSel = manualSet.has(key);
        const isFlashClaim = celebrating && claimedFlash.cells.has(key);
        const isSelected = selectedCell && selectedCell.row === r && selectedCell.col === c;
        const isHovered = hoverCell && hoverCell.row === r && hoverCell.col === c;
        const isCrosshair = hoverCell && !isHovered && (hoverCell.row === r || hoverCell.col === c);

        // Cell slot background with subtle alternating checkerboard
        if (isEmpty) {
          const altBg = (r + c) % 2 === 0 ? "#ffffff" : "#f3f7ff";
          ctx.fillStyle = isManualSel
            ? "rgba(225, 29, 72, 0.14)"
            : (isSelected
              ? "rgba(37, 99, 235, 0.16)"
              : (isHovered
                ? "rgba(8, 145, 178, 0.14)"
                : (isCrosshair ? "rgba(37, 99, 235, 0.05)" : altBg)));
          ctx.fillRect(x + 1, y + 1, cellPx - 2, cellPx - 2);
        } else {
          // Sculpted bright 3D tile with player-color tint & bottom bevel
          ctx.fillStyle = "#e2e8f0";
          ctx.fillRect(x + 1, y + 1, cellPx - 2, cellPx - 2);

          const pad = cellPx >= 24 ? 2 : 1;
          const tx = x + pad;
          const ty = y + pad;
          const tw = cellPx - pad * 2;
          const th = cellPx - pad * 2;

          ctx.fillStyle = "#ffffff";
          ctx.fillRect(tx, ty, tw, th);

          // Colourful owner wash
          ctx.fillStyle = hexToRgba(ownerColor, 0.12);
          ctx.fillRect(tx, ty, tw, th);

          // Bottom tactile bevel edge
          if (cellPx >= 18) {
            ctx.fillStyle = hexToRgba(ownerColor, 0.34);
            ctx.fillRect(tx, ty + th - 2.5, tw, 2.5);
          }
        }

        // Subtle violet shimmer if previously part of any claimed word
        if (isClaimed && !isManualSel) {
          ctx.fillStyle = isHoveredClaim ? "rgba(124, 58, 237, 0.24)" : "rgba(124, 58, 237, 0.08)";
          ctx.fillRect(x + 1, y + 1, cellPx - 2, cellPx - 2);
        }

        // Pending newly completed word pulse
        if (isPendingCand) {
          ctx.fillStyle = isHoveredClaim ? "rgba(245, 158, 11, 0.34)" : "rgba(245, 158, 11, 0.18)";
          ctx.fillRect(x + 1, y + 1, cellPx - 2, cellPx - 2);
        }

        // Celebratory pulse right after a word is claimed
        if (isFlashClaim) {
          const fProg = Math.max(0, (claimedFlash.until - now) / 950);
          ctx.fillStyle = `rgba(16, 185, 129, ${(0.35 * fProg).toFixed(3)})`;
          ctx.fillRect(x + 1, y + 1, cellPx - 2, cellPx - 2);
        }

        // Manual word selection vibrant gradient highlight
        if (isManualSel) {
          const grad = ctx.createLinearGradient(x, y, x + cellPx, y + cellPx);
          if (manualValidation) {
            if (manualValidation.ok) {
              grad.addColorStop(0, "rgba(16, 185, 129, 0.32)");
              grad.addColorStop(1, "rgba(6, 182, 212, 0.28)");
            } else {
              grad.addColorStop(0, "rgba(225, 29, 72, 0.26)");
              grad.addColorStop(1, "rgba(249, 115, 22, 0.22)");
            }
          } else {
            grad.addColorStop(0, "rgba(37, 99, 235, 0.24)");
            grad.addColorStop(1, "rgba(124, 58, 237, 0.24)");
          }
          ctx.fillStyle = grad;
          ctx.fillRect(x + 1, y + 1, cellPx - 2, cellPx - 2);
        }

        // Cell frame border
        if (isManualSel) {
          ctx.strokeStyle = manualValidation ? (manualValidation.ok ? "#059669" : "#e11d48") : "#7c3aed";
          ctx.lineWidth = 2.5;
        } else if (isSelected) {
          ctx.strokeStyle = "#2563eb";
          ctx.lineWidth = 2.4;
        } else if (isHoveredClaim || isPendingCand) {
          ctx.strokeStyle = isPendingCand ? "#f97316" : "#7c3aed";
          ctx.lineWidth = 1.8;
        } else if (!isEmpty) {
          ctx.strokeStyle = hexToRgba(ownerColor, 0.55);
          ctx.lineWidth = 1.3;
        } else if (isHovered) {
          ctx.strokeStyle = "rgba(8, 145, 178, 0.65)";
          ctx.lineWidth = 1.35;
        } else {
          ctx.strokeStyle = "#dce5f4";
          ctx.lineWidth = 1;
        }
        ctx.strokeRect(x + 1, y + 1, cellPx - 2, cellPx - 2);

        // Placed letter text + player colour dot + entrance pop animation
        if (!isEmpty) {
          const isPop = animating && lastAnimatedCell.row === r && lastAnimatedCell.col === c;
          const prog = isPop ? Math.max(0, (lastAnimatedCell.until - now) / 550) : 0;

          ctx.fillStyle = "#0f172a";
          ctx.fillText(ch, x + cellPx / 2, y + cellPx / 2 + 0.5);

          if (cellPx >= 18) {
            if (isClaimed) {
              const bx = x + 5.5;
              const by = y + 5.5;
              ctx.fillStyle = "#7c3aed";
              ctx.beginPath();
              ctx.moveTo(bx, by - 2.4);
              ctx.lineTo(bx + 2.4, by);
              ctx.lineTo(bx, by + 2.4);
              ctx.lineTo(bx - 2.4, by);
              ctx.closePath();
              ctx.fill();
            }
            ctx.fillStyle = ownerColor;
            ctx.beginPath();
            ctx.arc(x + cellPx - 5, y + 5, Math.max(2.0, cellPx * 0.064), 0, Math.PI * 2);
            ctx.fill();
          }

          if (isPop) {
            ctx.strokeStyle = hexToRgba(ownerColor, Math.min(1, prog));
            ctx.lineWidth = 3.0;
            ctx.strokeRect(x + 2, y + 2, cellPx - 4, cellPx - 4);
          }
        }
      }
    }

    // Visual gradient sequence connector line during Select Word mode
    if (interactionMode === "select_word" && manualSelection.length >= 2) {
      ctx.save();
      const firstPt = manualSelection[0];
      const lastPt = manualSelection[manualSelection.length - 1];
      const lineGrad = ctx.createLinearGradient(
        headerW + firstPt.col * cellPx,
        headerH + firstPt.row * cellPx,
        headerW + lastPt.col * cellPx,
        headerH + lastPt.row * cellPx
      );
      if (manualValidation) {
        if (manualValidation.ok) {
          lineGrad.addColorStop(0, "rgba(16, 185, 129, 0.85)");
          lineGrad.addColorStop(1, "rgba(6, 182, 212, 0.85)");
        } else {
          lineGrad.addColorStop(0, "rgba(225, 29, 72, 0.85)");
          lineGrad.addColorStop(1, "rgba(249, 115, 22, 0.85)");
        }
      } else {
        lineGrad.addColorStop(0, "rgba(37, 99, 235, 0.8)");
        lineGrad.addColorStop(1, "rgba(124, 58, 237, 0.8)");
      }
      ctx.strokeStyle = lineGrad;
      ctx.lineWidth = 2.6;
      ctx.setLineDash([5, 3]);
      ctx.beginPath();
      manualSelection.forEach((p, idx) => {
        const cx = headerW + p.col * cellPx + cellPx / 2;
        const cy = headerH + p.row * cellPx + cellPx / 2;
        if (idx === 0) ctx.moveTo(cx, cy);
        else ctx.lineTo(cx, cy);
      });
      ctx.stroke();
      ctx.restore();
    }

    if (animating || celebrating) {
      requestDraw();
    }
  }

  // Expose safe testing/inspection helpers for automated multi-session verification
  window.__scribble = {
    getRoomState: () => roomState,
    getSession: () => session,
    selectCoord: (row, col) => {
      selectedCell = { row, col };
      syncPlacementControls();
      requestDraw();
    },
    getCanvasCellClientPoint: (row, col) => {
      const rect = boardCanvas.getBoundingClientRect();
      const { cellPx, headerW, headerH } = getLayoutMetrics();
      return {
        x: rect.left + headerW + col * cellPx + cellPx / 2,
        y: rect.top + headerH + row * cellPx + cellPx / 2,
      };
    },
  };

  // ---------- Boot ----------
  async function syncConfigAndZonesInBackground() {
    setArenaPillState("waking", "Connecting Arena…");
    try {
      const res = await fetchWithWake(buildApiUrl("/api/config"), {}, () => {
        setArenaPillState("waking", "Waking Arena…");
      }, 65000);
      const cfg = await res.json();
      if (cfg.presets) initPresets(cfg.presets);
      if (cfg.public_url) configuredPublicUrl = String(cfg.public_url).replace(/\/+$/, "");
      if (cfg.dictionary_size) {
        dictBadge.textContent = `${cfg.dictionary_size.toLocaleString()} English Words`;
      }
      setArenaPillState("ready", "Arena Live");
      await renderRecentZones(true);
    } catch (_) {
      setArenaPillState("offline", "Arena Offline");
      dictBadge.textContent = "English Dictionary Ready";
    }
  }

  async function boot() {
    initPresets(PRESET_DEFAULT);
    initKeyboardRack();

    const guestProf = getOrCreateGuestProfile();
    if (!createPlayerName.value) createPlayerName.value = guestProf.name;
    if (!joinPlayerName.value) joinPlayerName.value = guestProf.name;

    // Render cached Recent Zones immediately while backend warms up in background
    renderRecentZones(false);
    const configWarmPromise = syncConfigAndZonesInBackground();

    const params = new URLSearchParams(location.search);
    const inviteParam = (params.get("room") || "").trim().toUpperCase();
    const saved = loadSession();

    if (inviteParam) {
      if (saved && saved.code === inviteParam) {
        await configWarmPromise;
        await rejoinSavedSession(saved);
        return;
      }
      joinRoomCode.value = inviteParam;
      showView("join");
      joinPlayerName.focus();
      return;
    }

    if (saved) {
      resumeBannerText.textContent = `Room ${saved.code} as ${saved.name}`;
      resumeBanner.classList.remove("hidden");
    }
    showView("home");
  }

  boot();
})();
