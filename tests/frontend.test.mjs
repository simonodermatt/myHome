import { describe, expect, test } from "bun:test";
import { readFileSync, existsSync } from "node:fs";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";

import {
  DEFAULT_CONFIG,
  deriveStatusUpdate,
  formatCount,
  formatEndpoint,
  formatIndex,
  formatTimeDE,
  normalizeConfig,
  serverStatusLabelFor,
  statusLabelFor,
} from "../public/app.js";

const __dirname = dirname(fileURLToPath(import.meta.url));
const PUBLIC_DIR = resolve(__dirname, "../public");

describe("myHome formatting helpers", () => {
  test("Swiss zero-padded index and count formatting", () => {
    expect(formatIndex(0)).toBe("01");
    expect(formatIndex(1)).toBe("02");
    expect(formatIndex(9)).toBe("10");
    expect(formatCount(2)).toBe("02");
    expect(formatCount(0)).toBe("00");
    expect(formatCount(12)).toBe("12");
  });

  test("endpoint formatting", () => {
    expect(formatEndpoint({ protocol: "https", port: 9090 })).toBe("https :9090");
    expect(formatEndpoint({ protocol: "http", port: 3689 })).toBe("http :3689");
  });

  test("German status labels", () => {
    expect(statusLabelFor("online")).toBe("Verbunden");
    expect(statusLabelFor("offline")).toBe("Nicht erreichbar");
    expect(statusLabelFor("checking")).toBe("Prüft…");
    expect(serverStatusLabelFor("online", "sDev")).toBe("Mit sDev verbunden");
    expect(serverStatusLabelFor("offline", "sDev")).toBe("Nicht verbunden");
    expect(serverStatusLabelFor("checking", "sDev")).toBe("Prüft Verbindung…");
  });

  test("German 24h timestamp formatting", () => {
    const sample = new Date(2026, 11, 10, 9, 5, 3);
    expect(formatTimeDE(sample)).toBe("09:05:03");
  });
});

describe("config normalization & extensibility", () => {
  test("falls back cleanly on null or corrupt config", () => {
    expect(normalizeConfig(null)).toEqual(DEFAULT_CONFIG);
    expect(normalizeConfig("broken")).toEqual(DEFAULT_CONFIG);
    expect(normalizeConfig({ services: [] }).services).toEqual(DEFAULT_CONFIG.services);
  });

  test("supports scaling cleanly to 6+ future services", () => {
    const future = normalizeConfig({
      server: { name: "sdev", displayName: "sDev", subtitle: "Heimserver · sdev", host: "192.168.0.165" },
      pollIntervalMs: 10000,
      services: [
        ...DEFAULT_CONFIG.services,
        { id: "scan", name: "Scannen", description: "Dokumente", url: "http://192.168.0.165:8010", protocol: "http", port: 8010 },
        { id: "files", name: "File Ablage", description: "Dateien", url: "http://192.168.0.165:8011", protocol: "http", port: 8011 },
        { id: "backup", name: "Backup", description: "Sicherung", url: "http://192.168.0.165:8012", protocol: "http", port: 8012 },
        { id: "notes", name: "Notizen", description: "Wiki", url: "http://192.168.0.165:8013", protocol: "http", port: 8013 },
      ],
    });
    expect(future.services).toHaveLength(10);
    expect(future.pollIntervalMs).toBe(10000);
  });
});

describe("status state transitions (online / partial / offline)", () => {
  const services = DEFAULT_CONFIG.services;

  test("all services online hides offline notice", () => {
    const res = deriveStatusUpdate(
      services,
      {
        server: { status: "online" },
        services: {
          cockpit: { status: "online" },
          "my-music": { status: "online" },
          "kunst-fileshare": { status: "online" },
          "kunst-archiv": { status: "online" },
          dozzle: { status: "online" },
          "scan-studio": { status: "online" },
        },
      },
      true
    );
    expect(res.serverStatus).toBe("online");
    expect(res.showOfflineNotice).toBe(false);
    expect(res.serviceStatuses).toEqual({
      cockpit: "online",
      "my-music": "online",
      "kunst-fileshare": "online",
      "kunst-archiv": "online",
      dozzle: "online",
      "scan-studio": "online",
    });
  });

  test("partial failure keeps server connected while flagging stopped service", () => {
    const res = deriveStatusUpdate(
      services,
      {
        server: { status: "online" },
        services: {
          cockpit: { status: "online" },
          "my-music": { status: "offline" },
          "kunst-fileshare": { status: "online" },
          "kunst-archiv": { status: "online" },
          dozzle: { status: "online" },
          "scan-studio": { status: "online" },
        },
      },
      true
    );
    expect(res.serverStatus).toBe("online");
    expect(res.showOfflineNotice).toBe(false);
    expect(res.serviceStatuses).toEqual({
      cockpit: "online",
      "my-music": "offline",
      "kunst-fileshare": "online",
      "kunst-archiv": "online",
      dozzle: "online",
      "scan-studio": "online",
    });
  });

  test("offline / outside LAN shows notice and marks all services offline", () => {
    const res = deriveStatusUpdate(services, null, false);
    expect(res.serverStatus).toBe("offline");
    expect(res.showOfflineNotice).toBe(true);
    expect(res.serviceStatuses).toEqual({
      cockpit: "offline",
      "my-music": "offline",
      "kunst-fileshare": "offline",
      "kunst-archiv": "offline",
      dozzle: "offline",
      "scan-studio": "offline",
    });
  });
});

describe("static HTML, CSS, and Service Worker invariants", () => {
  test("index.html uses German locale, PWA tags, install/fullscreen controls, and zero external resources", () => {
    const html = readFileSync(resolve(PUBLIC_DIR, "index.html"), "utf-8");
    expect(html).toContain('lang="de"');
    expect(html).toContain('rel="manifest"');
    expect(html).toContain('id="install-btn"');
    expect(html).toContain('id="fullscreen-btn"');
    expect(html).toContain('id="install-help"');
    expect(html).toContain("prefers-color-scheme: dark");
    expect(html).not.toMatch(/(?:src|href)=["']https?:\/\//i);
  });

  test("styles.css supports dark mode and prefers-reduced-motion", () => {
    const css = readFileSync(resolve(PUBLIC_DIR, "styles.css"), "utf-8");
    expect(css).toContain("prefers-color-scheme: dark");
    expect(css).toContain("prefers-reduced-motion: reduce");
    expect(css).toContain("--row-min-height:    84px");
  });

  test("sw.js never caches /api/status and all precached files exist", () => {
    const sw = readFileSync(resolve(PUBLIC_DIR, "sw.js"), "utf-8");
    expect(sw).toContain('url.pathname === "/api/status"');
    expect(sw).toContain('cache: "no-store"');
    const block = sw.match(/APP_SHELL_ASSETS\s*=\s*\[([\s\S]*?)\];/);
    expect(block).not.toBeNull();
    const assets = [...block[1].matchAll(/"([^"]+)"/g)].map((m) => m[1]);
    for (const asset of assets) {
      const clean = asset.split("?")[0];
      const target = clean === "./" ? "index.html" : clean.replace(/^\.\//, "");
      expect(existsSync(resolve(PUBLIC_DIR, target))).toBe(true);
    }
  });
});
