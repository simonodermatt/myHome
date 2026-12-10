export const STORAGE_KEY = "myhome.config.v1";
export const STATUS_TIMEOUT_MS = 3000;

export const DEFAULT_CONFIG = {
  server: {
    name: "sdev",
    displayName: "sDev",
    subtitle: "Heimserver · sdev",
    host: "192.168.0.165",
  },
  pollIntervalMs: 15000,
  services: [
    {
      id: "cockpit",
      name: "Cockpit",
      description: "Serververwaltung",
      url: "https://192.168.0.165:9090",
      protocol: "https",
      port: 9090,
    },
    {
      id: "my-music",
      name: "my Music",
      description: "Musikserver · OwnTone",
      url: "https://192.168.0.165:3443",
      protocol: "https",
      port: 3443,
    },
    {
      id: "kunst-fileshare",
      name: "Kunst Fileshare",
      description: "Dateiablage · FileBrowser",
      url: "https://192.168.0.165:8443",
      protocol: "https",
      port: 8443,
    },
    {
      id: "kunst-archiv",
      name: "Kunst-Archiv",
      description: "Werkverwaltung · Scans & Archiv",
      url: "https://192.168.0.165:8444",
      protocol: "https",
      port: 8444,
    },
    {
      id: "dozzle",
      name: "Docker",
      description: "Container & Logs · Dozzle",
      url: "https://192.168.0.165:8445",
      protocol: "https",
      port: 8445,
    },
    {
      id: "scan-studio",
      name: "scanStudio",
      description: "Scanner · Canon LiDE 400",
      url: "https://192.168.0.165:8446",
      protocol: "https",
      port: 8446,
    },
  ],
};

export function formatIndex(index) {
  return String(index + 1).padStart(2, "0");
}

export function formatCount(count) {
  return String(Math.max(0, count)).padStart(2, "0");
}

export function formatEndpoint(service) {
  return `${service.protocol} :${service.port}`;
}

export function statusLabelFor(status) {
  switch (status) {
    case "online":
      return "Verbunden";
    case "offline":
      return "Nicht erreichbar";
    default:
      return "Prüft…";
  }
}

export function serverStatusLabelFor(status, displayName = "sDev") {
  switch (status) {
    case "online":
      return `Mit ${displayName} verbunden`;
    case "offline":
      return "Nicht verbunden";
    default:
      return "Prüft Verbindung…";
  }
}

export function formatTimeDE(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

export function normalizeConfig(candidate) {
  if (!candidate || typeof candidate !== "object") {
    return DEFAULT_CONFIG;
  }
  const server =
    candidate.server && typeof candidate.server === "object"
      ? {
          name: String(candidate.server.name || DEFAULT_CONFIG.server.name),
          displayName: String(
            candidate.server.displayName || DEFAULT_CONFIG.server.displayName
          ),
          subtitle: String(
            candidate.server.subtitle || DEFAULT_CONFIG.server.subtitle
          ),
          host: String(candidate.server.host || DEFAULT_CONFIG.server.host),
        }
      : DEFAULT_CONFIG.server;

  const services = Array.isArray(candidate.services)
    ? candidate.services
        .filter((svc) => svc && typeof svc === "object" && svc.id && svc.name && svc.url)
        .map((svc) => ({
          id: String(svc.id),
          name: String(svc.name),
          description: String(svc.description || ""),
          url: String(svc.url),
          protocol: String(svc.protocol || "http"),
          port: Number(svc.port) || 80,
        }))
    : DEFAULT_CONFIG.services;

  const pollIntervalMs =
    Number.isFinite(Number(candidate.pollIntervalMs)) &&
    Number(candidate.pollIntervalMs) >= 3000
      ? Number(candidate.pollIntervalMs)
      : DEFAULT_CONFIG.pollIntervalMs;

  return {
    server,
    pollIntervalMs,
    services: services.length > 0 ? services : DEFAULT_CONFIG.services,
  };
}

export function deriveStatusUpdate(services, apiResponse, isOnline = true) {
  if (!isOnline || !apiResponse || apiResponse.server?.status !== "online") {
    const offlineMap = {};
    for (const svc of services) {
      offlineMap[svc.id] = "offline";
    }
    return {
      serverStatus: "offline",
      serviceStatuses: offlineMap,
      showOfflineNotice: true,
    };
  }

  const serviceStatuses = {};
  const reported = apiResponse.services || {};
  for (const svc of services) {
    const entry = reported[svc.id];
    serviceStatuses[svc.id] = entry?.status === "online" ? "online" : "offline";
  }

  return {
    serverStatus: "online",
    serviceStatuses,
    showOfflineNotice: false,
  };
}

function readCachedConfig() {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_CONFIG;
    return normalizeConfig(JSON.parse(raw));
  } catch {
    return DEFAULT_CONFIG;
  }
}

function writeCachedConfig(config) {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(config));
  } catch {
    // Ignore storage quota or private-mode restrictions
  }
}

async function fetchJsonWithTimeout(url, timeoutMs = STATUS_TIMEOUT_MS) {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(url, {
      cache: "no-store",
      signal: controller.signal,
    });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    return await response.json();
  } finally {
    window.clearTimeout(timer);
  }
}

function createArrowIcon() {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("width", "16");
  svg.setAttribute("height", "16");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.5");
  svg.setAttribute("stroke-linecap", "square");
  svg.setAttribute("stroke-linejoin", "miter");
  svg.setAttribute("aria-hidden", "true");

  const line = document.createElementNS(ns, "path");
  line.setAttribute("d", "M4.5 11.5 L11.5 4.5");
  const head = document.createElementNS(ns, "path");
  head.setAttribute("d", "M6 4.5 H11.5 V10");
  svg.append(line, head);
  return svg;
}

function copyTextFallback(text) {
  if (navigator.clipboard && window.isSecureContext) {
    return navigator.clipboard.writeText(text);
  }
  return new Promise((resolve, reject) => {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.append(area);
    area.select();
    try {
      const ok = document.execCommand("copy");
      area.remove();
      if (ok) resolve();
      else reject(new Error("copy failed"));
    } catch (err) {
      area.remove();
      reject(err);
    }
  });
}

export function isStandaloneMode() {
  if (typeof window === "undefined") return false;
  return Boolean(
    window.matchMedia?.("(display-mode: standalone)").matches ||
      window.matchMedia?.("(display-mode: fullscreen)").matches ||
      window.navigator?.standalone === true
  );
}

function initApp() {
  const elements = {
    subtitle: document.getElementById("server-subtitle"),
    host: document.getElementById("server-host"),
    headerActions: document.getElementById("header-actions"),
    installBtn: document.getElementById("install-btn"),
    fullscreenBtn: document.getElementById("fullscreen-btn"),
    installHelp: document.getElementById("install-help"),
    installHelpClose: document.getElementById("install-help-close"),
    copyOriginVal: document.getElementById("copy-origin-val"),
    serverDot: document.getElementById("server-status-dot"),
    serverText: document.getElementById("server-status-text"),
    offlineNotice: document.getElementById("offline-notice"),
    serviceCount: document.getElementById("service-count"),
    serviceList: document.getElementById("service-list"),
    lastChecked: document.getElementById("last-checked"),
    refreshBtn: document.getElementById("refresh-btn"),
  };

  let config = readCachedConfig();
  let serviceStatuses = {};
  let serverStatus = "checking";
  let isChecking = false;
  let pollTimer = null;
  let deferredInstallPrompt = null;

  function updateHeaderControls() {
    const standalone = isStandaloneMode();
    if (elements.installBtn) {
      elements.installBtn.hidden = standalone;
    }
    if (elements.fullscreenBtn) {
      const root = document.documentElement;
      const canFs = Boolean(
        (root.requestFullscreen || root.webkitRequestFullscreen) &&
          document.fullscreenEnabled !== false
      );
      elements.fullscreenBtn.hidden = standalone || !canFs;
      elements.fullscreenBtn.setAttribute(
        "aria-pressed",
        document.fullscreenElement || document.webkitFullscreenElement
          ? "true"
          : "false"
      );
    }
    if (elements.headerActions) {
      const allHidden =
        Boolean(elements.installBtn?.hidden) &&
        Boolean(elements.fullscreenBtn?.hidden);
      elements.headerActions.hidden = allHidden;
    }
    if (elements.copyOriginVal && window.location?.origin) {
      elements.copyOriginVal.textContent = window.location.origin;
    }
  }

  function setInstallHelpVisible(visible) {
    if (!elements.installHelp || !elements.installBtn) return;
    elements.installHelp.hidden = !visible;
    elements.installBtn.setAttribute("aria-expanded", visible ? "true" : "false");
  }

  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    deferredInstallPrompt = event;
    setInstallHelpVisible(false);
    updateHeaderControls();
  });

  window.addEventListener("appinstalled", () => {
    deferredInstallPrompt = null;
    setInstallHelpVisible(false);
    if (elements.installBtn) {
      elements.installBtn.hidden = true;
    }
    updateHeaderControls();
  });

  if (elements.installBtn) {
    elements.installBtn.addEventListener("click", async () => {
      if (deferredInstallPrompt) {
        elements.installBtn.disabled = true;
        try {
          await deferredInstallPrompt.prompt();
          await deferredInstallPrompt.userChoice;
        } catch {
          // Ignore dismissed prompt errors
        } finally {
          deferredInstallPrompt = null;
          elements.installBtn.disabled = false;
          updateHeaderControls();
        }
        return;
      }
      setInstallHelpVisible(elements.installHelp?.hidden ?? true);
    });
  }

  if (elements.installHelpClose) {
    elements.installHelpClose.addEventListener("click", () => {
      setInstallHelpVisible(false);
    });
  }

  for (const btn of document.querySelectorAll("[data-copy-target]")) {
    btn.addEventListener("click", async () => {
      const targetId = btn.getAttribute("data-copy-target");
      const el = targetId ? document.getElementById(targetId) : null;
      if (!el) return;
      const original = btn.textContent;
      try {
        await copyTextFallback(el.textContent.trim());
        btn.textContent = "Kopiert";
      } catch {
        btn.textContent = "Fehler";
      }
      window.setTimeout(() => {
        btn.textContent = original;
      }, 1500);
    });
  }

  if (elements.fullscreenBtn) {
    elements.fullscreenBtn.addEventListener("click", async () => {
      const root = document.documentElement;
      try {
        if (document.fullscreenElement || document.webkitFullscreenElement) {
          if (document.exitFullscreen) await document.exitFullscreen();
          else if (document.webkitExitFullscreen) await document.webkitExitFullscreen();
        } else if (root.requestFullscreen) {
          await root.requestFullscreen();
        } else if (root.webkitRequestFullscreen) {
          await root.webkitRequestFullscreen();
        }
      } catch {
        // Ignore if browser rejects fullscreen request
      } finally {
        updateHeaderControls();
      }
    });
  }

  document.addEventListener("fullscreenchange", updateHeaderControls);
  document.addEventListener("webkitfullscreenchange", updateHeaderControls);
  updateHeaderControls();

  function renderHeader() {
    elements.subtitle.textContent = config.server.subtitle;
    elements.host.textContent = config.server.host;
  }

  function renderServerStatus(status, showNotice) {
    serverStatus = status;
    elements.serverDot.dataset.status = status;
    elements.serverText.textContent = serverStatusLabelFor(
      status,
      config.server.displayName
    );
    elements.offlineNotice.hidden = !showNotice;
  }

  function renderServices() {
    const services = config.services;
    elements.serviceCount.textContent = formatCount(services.length);
    elements.serviceList.classList.toggle("is-compact", services.length >= 6);
    elements.serviceList.textContent = "";

    for (let i = 0; i < services.length; i += 1) {
      const svc = services[i];
      const status = serviceStatuses[svc.id] || "checking";

      const li = document.createElement("li");
      li.className = "service-item";

      const link = document.createElement("a");
      link.className = "service-row";
      link.href = svc.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.dataset.serviceId = svc.id;
      link.dataset.status = status;

      const idxEl = document.createElement("span");
      idxEl.className = "service-index";
      idxEl.setAttribute("aria-hidden", "true");
      idxEl.textContent = formatIndex(i);

      const bodyEl = document.createElement("span");
      bodyEl.className = "service-body";

      const nameEl = document.createElement("span");
      nameEl.className = "service-name";
      nameEl.textContent = svc.name;

      const descEl = document.createElement("span");
      descEl.className = "service-desc";
      descEl.textContent = svc.description;

      const metaEl = document.createElement("span");
      metaEl.className = "service-meta";

      const dotEl = document.createElement("span");
      dotEl.className = "status-dot";
      dotEl.dataset.status = status;
      dotEl.setAttribute("aria-hidden", "true");

      const statusEl = document.createElement("span");
      statusEl.className = "service-status-label";
      statusEl.textContent = statusLabelFor(status);

      const sepEl = document.createElement("span");
      sepEl.className = "service-meta-sep";
      sepEl.setAttribute("aria-hidden", "true");
      sepEl.textContent = "·";

      const endpointEl = document.createElement("span");
      endpointEl.className = "service-endpoint";
      endpointEl.textContent = formatEndpoint(svc);

      metaEl.append(dotEl, statusEl, sepEl, endpointEl);
      bodyEl.append(nameEl, descEl, metaEl);

      const arrowEl = document.createElement("span");
      arrowEl.className = "service-arrow";
      arrowEl.setAttribute("aria-hidden", "true");
      arrowEl.append(createArrowIcon());

      link.append(idxEl, bodyEl, arrowEl);
      li.append(link);
      elements.serviceList.append(li);
    }
  }

  function applyServiceStatuses(nextStatuses) {
    serviceStatuses = nextStatuses;
    const rows = elements.serviceList.querySelectorAll(".service-row");
    for (const row of rows) {
      const id = row.dataset.serviceId;
      const status = nextStatuses[id] || "checking";
      row.dataset.status = status;
      const dot = row.querySelector(".status-dot");
      const label = row.querySelector(".service-status-label");
      if (dot) dot.dataset.status = status;
      if (label) label.textContent = statusLabelFor(status);
    }
  }

  function setBusy(busy) {
    isChecking = busy;
    elements.refreshBtn.setAttribute("aria-busy", busy ? "true" : "false");
  }

  async function refreshConfig() {
    try {
      const fresh = await fetchJsonWithTimeout("./api/services", STATUS_TIMEOUT_MS);
      const normalized = normalizeConfig(fresh);
      const changed = JSON.stringify(normalized) !== JSON.stringify(config);
      config = normalized;
      writeCachedConfig(config);
      if (changed) {
        renderHeader();
        renderServices();
      }
    } catch {
      // Offline or unreachable: stay on cached/default config silently
    }
  }

  async function refreshStatus({ showChecking = false } = {}) {
    if (isChecking) return;
    setBusy(true);

    if (showChecking) {
      renderServerStatus("checking", false);
      const checkingMap = {};
      for (const svc of config.services) {
        checkingMap[svc.id] = "checking";
      }
      applyServiceStatuses(checkingMap);
      elements.lastChecked.textContent = "Prüft…";
    }

    if (navigator.onLine === false) {
      const derived = deriveStatusUpdate(config.services, null, false);
      renderServerStatus(derived.serverStatus, derived.showOfflineNotice);
      applyServiceStatuses(derived.serviceStatuses);
      elements.lastChecked.textContent = `Stand ${formatTimeDE(new Date())}`;
      setBusy(false);
      return;
    }

    try {
      const payload = await fetchJsonWithTimeout("./api/status", STATUS_TIMEOUT_MS);
      const derived = deriveStatusUpdate(config.services, payload, true);
      renderServerStatus(derived.serverStatus, derived.showOfflineNotice);
      applyServiceStatuses(derived.serviceStatuses);
      const checkedDate = payload.checkedAt ? new Date(payload.checkedAt) : new Date();
      elements.lastChecked.textContent = `Stand ${formatTimeDE(checkedDate)}`;
    } catch {
      const derived = deriveStatusUpdate(config.services, null, false);
      renderServerStatus(derived.serverStatus, derived.showOfflineNotice);
      applyServiceStatuses(derived.serviceStatuses);
      elements.lastChecked.textContent = `Stand ${formatTimeDE(new Date())}`;
    } finally {
      setBusy(false);
    }
  }

  function startPolling() {
    stopPolling();
    pollTimer = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        refreshStatus({ showChecking: false });
      }
    }, config.pollIntervalMs);
  }

  function stopPolling() {
    if (pollTimer !== null) {
      window.clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  // Instant-first render from cache/defaults
  renderHeader();
  renderServices();
  renderServerStatus(serverStatus, false);

  // Manual refresh button
  elements.refreshBtn.addEventListener("click", async () => {
    await refreshConfig();
    await refreshStatus({ showChecking: true });
  });

  // React immediately to network or app focus changes
  window.addEventListener("online", async () => {
    await refreshConfig();
    await refreshStatus({ showChecking: true });
  });

  window.addEventListener("offline", () => {
    const derived = deriveStatusUpdate(config.services, null, false);
    renderServerStatus(derived.serverStatus, derived.showOfflineNotice);
    applyServiceStatuses(derived.serviceStatuses);
    elements.lastChecked.textContent = `Stand ${formatTimeDE(new Date())}`;
  });

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") {
      refreshStatus({ showChecking: false });
    }
  });

  // Initial fetch & start periodic polling
  (async () => {
    await refreshConfig();
    await refreshStatus({ showChecking: false });
    startPolling();
  })();

  // Register Service Worker for installable PWA & offline app shell
  const isLocalhost = ["localhost", "127.0.0.1", "[::1]"].includes(
    window.location.hostname
  );
  if ("serviceWorker" in navigator && (window.isSecureContext || isLocalhost)) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("./sw.js", { scope: "./" }).catch(() => {
        // Silently ignore on insecure contexts where SW is disabled
      });
    });
  }
}

if (typeof window !== "undefined" && typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initApp);
  } else {
    initApp();
  }
}
