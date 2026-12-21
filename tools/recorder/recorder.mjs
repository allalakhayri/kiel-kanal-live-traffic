#!/usr/bin/env node
/**
 * Throwaway AIS WebSocket recorder for PR 02 (spike/02-ais-coverage).
 *
 * Intentionally small and isolated: connects to an aisstream-protocol WebSocket
 * (aisstream.io or Open Waters /v0) with permessage-deflate, sends the
 * subscription within 3 s, writes hourly rotated .jsonl.gz files without
 * blocking the read loop, reconnects with exponential backoff + full jitter,
 * and maintains a structured lifecycle log for uptime/gap analysis.
 *
 * Not production code — production ingestion is built in PR 06–08.
 */

import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
import WebSocket from "ws";

// ---------------------------------------------------------------------------
// Configuration (from environment variables — secrets are never logged)
// ---------------------------------------------------------------------------

const PROVIDER = (process.env.AIS_PROVIDER || "openwaters").trim().toLowerCase();
const DEFAULT_URLS = {
  aisstream: "wss://stream.aisstream.io/v0/stream",
  openwaters: "wss://ais.openwaters.io/v0/stream",
};
const WS_URL = (process.env.AIS_URL || DEFAULT_URLS[PROVIDER] || "").trim();
const API_KEY = (process.env.AIS_API_KEY || "").trim();
// Open Waters requires a descriptive User-Agent header (app/version + URL or email).
const USER_AGENT = (
  process.env.AIS_USER_AGENT ||
  "kiel-kanal-live-traffic-spike/0.1 (https://github.com/allalakhayri/kiel-kanal-live-traffic)"
).trim();
const OUTPUT_DIR = path.resolve(
  process.env.OUTPUT_DIR || path.join(process.cwd(), "recordings", PROVIDER)
);

// Kiel Canal + Elbe / Kiel Fjord approaches: [[lat1, lon1], [lat2, lon2]]
// aisstream wire protocol uses [lat, lon] coordinate order (NOT [lon, lat]).
const DEFAULT_BBOXES = [[[53.80, 8.95], [54.50, 10.30]]];
const DEFAULT_MSG_TYPES = [
  "PositionReport",
  "ShipStaticData",
  "StandardClassBPositionReport",
  "ExtendedClassBPositionReport",
  "StaticDataReport",
];

const BOUNDING_BOXES = parseJsonEnv("AIS_BOUNDING_BOXES", DEFAULT_BBOXES);
const FILTER_MESSAGE_TYPES = parseJsonEnv("AIS_MESSAGE_TYPES", DEFAULT_MSG_TYPES);

const IDLE_TIMEOUT_MS = parsePositiveIntEnv("IDLE_TIMEOUT_MS", 120_000);
const BASE_BACKOFF_MS = parsePositiveIntEnv("BASE_BACKOFF_MS", 1_000);
const MAX_BACKOFF_MS = parsePositiveIntEnv("MAX_BACKOFF_MS", 60_000);
const AUTH_BACKOFF_MS = parsePositiveIntEnv("AUTH_BACKOFF_MS", 300_000);
const STABLE_RESET_MS = parsePositiveIntEnv("STABLE_RESET_MS", 60_000);
const HEARTBEAT_INTERVAL_MS = parsePositiveIntEnv("HEARTBEAT_INTERVAL_MS", 300_000);
// Hourly rotation in production; overridable to seconds in smoke tests.
const ROTATE_BUCKET_SECONDS = parsePositiveIntEnv("ROTATE_BUCKET_SECONDS", 3600);
// Hard cap on buffered bytes in the gzip writer before dropping frames so
// slow disk I/O never stalls the WebSocket read loop (aisstream drops slow readers).
const MAX_WRITE_BUFFER_BYTES = parsePositiveIntEnv("MAX_WRITE_BUFFER_BYTES", 16 * 1024 * 1024);

validateConfig();
fs.mkdirSync(OUTPUT_DIR, { recursive: true });

// ---------------------------------------------------------------------------
// Lifecycle logger (uptime & gap evidence for PR 02 acceptance criteria)
// ---------------------------------------------------------------------------

const lifecyclePath = path.join(OUTPUT_DIR, `${PROVIDER}-lifecycle.jsonl`);

function logLifecycle(event, details = {}, sync = false) {
  const entry = {
    ts: new Date().toISOString(),
    provider: PROVIDER,
    event,
    ...details,
  };
  const line = JSON.stringify(entry);
  if (sync) {
    try {
      fs.appendFileSync(lifecyclePath, `${line}\n`);
    } catch (err) {
      console.error(`[${PROVIDER}] Failed to append lifecycle log: ${err.message}`);
    }
  } else {
    fs.appendFile(lifecyclePath, `${line}\n`, (err) => {
      if (err) {
        console.error(`[${PROVIDER}] Failed to append lifecycle log: ${err.message}`);
      }
    });
  }
  console.log(line);
}

// ---------------------------------------------------------------------------
// Hourly rotating .jsonl.gz writer (RFC 1952 append-safe multi-member gzip)
// ---------------------------------------------------------------------------

class RotatingGzipWriter {
  constructor(dir, provider, bucketSeconds) {
    this.dir = dir;
    this.provider = provider;
    this.bucketSeconds = bucketSeconds;
    this.currentKey = null;
    this.filePath = null;
    this.gzip = null;
    this.fileStream = null;
    this.closingStreams = new Set();
    this.droppedDueToBackpressure = 0;
  }

  bucketKeyFor(date) {
    if (this.bucketSeconds === 3600) {
      const y = date.getUTCFullYear();
      const m = String(date.getUTCMonth() + 1).padStart(2, "0");
      const d = String(date.getUTCDate()).padStart(2, "0");
      const h = String(date.getUTCHours()).padStart(2, "0");
      return `${y}${m}${d}-${h}`;
    }
    const bucket = Math.floor(date.getTime() / (this.bucketSeconds * 1000));
    const bucketDate = new Date(bucket * this.bucketSeconds * 1000);
    return bucketDate.toISOString().replace(/[-:]/g, "").replace(/\.\d+Z$/, "Z");
  }

  ensureStream(now) {
    const key = this.bucketKeyFor(now);
    if (key === this.currentKey && this.gzip && !this.gzip.destroyed) {
      return;
    }

    const previousFile = this.filePath;
    if (this.gzip) {
      this.closeCurrentAsync();
    }

    this.currentKey = key;
    this.filePath = path.join(this.dir, `${this.provider}-${key}.jsonl.gz`);

    // Append mode preserves earlier frames if the process restarts mid-hour
    // (concatenated gzip members are valid RFC 1952 and readable by gunzip/DuckDB).
    const fileStream = fs.createWriteStream(this.filePath, { flags: "a" });
    const gzip = zlib.createGzip({ level: zlib.constants.Z_DEFAULT_COMPRESSION });

    fileStream.on("error", (err) => {
      logLifecycle("writer_error", { file: path.basename(this.filePath), message: err.message });
    });
    gzip.on("error", (err) => {
      logLifecycle("gzip_error", { file: path.basename(this.filePath), message: err.message });
    });

    gzip.pipe(fileStream);
    this.gzip = gzip;
    this.fileStream = fileStream;

    logLifecycle("file_rotated", {
      previousFile: previousFile ? path.basename(previousFile) : null,
      currentFile: path.basename(this.filePath),
    });
  }

  writeRecord(recordObj, now) {
    this.ensureStream(now);

    if (this.gzip.writableLength > MAX_WRITE_BUFFER_BYTES) {
      this.droppedDueToBackpressure += 1;
      return false;
    }

    const line = `${JSON.stringify(recordObj)}\n`;
    this.gzip.write(line);
    return true;
  }

  closeCurrentAsync() {
    const gzip = this.gzip;
    const fileStream = this.fileStream;
    this.gzip = null;
    this.fileStream = null;
    this.currentKey = null;

    if (!gzip || !fileStream) {
      return Promise.resolve();
    }

    const p = new Promise((resolve) => {
      let done = false;
      const finish = () => {
        if (!done) {
          done = true;
          this.closingStreams.delete(p);
          resolve();
        }
      };
      fileStream.once("finish", finish);
      fileStream.once("close", finish);
      fileStream.once("error", finish);
      gzip.end();
    });
    this.closingStreams.add(p);
    return p;
  }

  async closeAll() {
    await this.closeCurrentAsync();
    if (this.closingStreams.size > 0) {
      await Promise.allSettled([...this.closingStreams]);
    }
  }
}

// ---------------------------------------------------------------------------
// Connection, subscription, watchdog, and reconnect loop
// ---------------------------------------------------------------------------

const writer = new RotatingGzipWriter(OUTPUT_DIR, PROVIDER, ROTATE_BUCKET_SECONDS);

let ws = null;
let shuttingDown = false;
let attempt = 0;
let connectedAt = null;
let lastFrameAt = null;
let watchdogTimer = null;
let reconnectTimer = null;
let stableResetTimer = null;

const stats = {
  framesTotal: 0,
  framesSinceHeartbeat: 0,
  parseErrorsTotal: 0,
  reconnectsTotal: 0,
  authErrorsTotal: 0,
  watchdogTripsTotal: 0,
};

function computeBackoffMs(attemptNum, isAuthError) {
  if (isAuthError) {
    return AUTH_BACKOFF_MS;
  }
  const exp = Math.min(MAX_BACKOFF_MS, BASE_BACKOFF_MS * 2 ** Math.min(attemptNum, 10));
  // Full jitter: uniform in [0, exp], floor at 250 ms
  return Math.max(250, Math.floor(Math.random() * exp));
}

function clearTimers() {
  if (watchdogTimer) {
    clearTimeout(watchdogTimer);
    watchdogTimer = null;
  }
  if (stableResetTimer) {
    clearTimeout(stableResetTimer);
    stableResetTimer = null;
  }
}

function armWatchdog() {
  if (watchdogTimer) {
    clearTimeout(watchdogTimer);
  }
  watchdogTimer = setTimeout(() => {
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      return;
    }
    stats.watchdogTripsTotal += 1;
    const idleMs = lastFrameAt ? Date.now() - lastFrameAt : IDLE_TIMEOUT_MS;
    logLifecycle("watchdog_timeout", { idleMs, thresholdMs: IDLE_TIMEOUT_MS });
    try {
      ws.terminate();
    } catch {
      // ignore
    }
  }, IDLE_TIMEOUT_MS);
}

function scheduleReconnect(reason, isAuthError = false) {
  if (shuttingDown) {
    return;
  }
  clearTimers();
  const delayMs = computeBackoffMs(attempt, isAuthError);
  attempt += 1;
  stats.reconnectsTotal += 1;
  logLifecycle("reconnect_scheduled", { reason, attempt, delayMs, isAuthError });
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    connect();
  }, delayMs);
}

function connect() {
  if (shuttingDown) {
    return;
  }

  let authErrorSeen = false;
  let disconnectReason = "close";

  logLifecycle("connecting", { url: WS_URL, attempt });

  const socket = new WebSocket(WS_URL, {
    perMessageDeflate: true,
    handshakeTimeout: 15_000,
    headers: {
      "User-Agent": USER_AGENT,
    },
  });
  ws = socket;

  socket.on("upgrade", (res) => {
    const extensions = res.headers["sec-websocket-extensions"] || "";
    logLifecycle("handshake_upgrade", {
      compressionNegotiated: extensions.includes("permessage-deflate"),
      extensions: extensions || null,
    });
  });

  socket.on("open", () => {
    connectedAt = Date.now();
    lastFrameAt = connectedAt;
    logLifecycle("connected", { url: WS_URL });

    // Send subscription immediately (must arrive within 3 s per aisstream spec).
    // Never log the payload because it contains APIKey.
    const subscription = {
      APIKey: API_KEY,
      BoundingBoxes: BOUNDING_BOXES,
      FilterMessageTypes: FILTER_MESSAGE_TYPES,
    };
    socket.send(JSON.stringify(subscription), (err) => {
      if (err) {
        logLifecycle("subscription_send_error", { message: err.message });
        socket.terminate();
        return;
      }
      logLifecycle("subscription_sent", {
        boundingBoxCount: BOUNDING_BOXES.length,
        boundingBoxes: BOUNDING_BOXES,
        filterMessageTypes: FILTER_MESSAGE_TYPES,
      });
    });

    armWatchdog();

    // Reset backoff once the connection stays stable for STABLE_RESET_MS.
    stableResetTimer = setTimeout(() => {
      attempt = 0;
    }, STABLE_RESET_MS);
  });

  socket.on("message", (data, isBinary) => {
    const now = new Date();
    lastFrameAt = now.getTime();
    armWatchdog();

    const text = typeof data === "string" ? data : data.toString("utf8");
    let frame;
    try {
      frame = JSON.parse(text);
    } catch {
      stats.parseErrorsTotal += 1;
      writer.writeRecord(
        {
          receivedAt: now.toISOString(),
          provider: PROVIDER,
          isBinary,
          parseError: true,
          rawText: text.slice(0, 4096),
        },
        now
      );
      return;
    }

    // Handle control / error frames from aisstream or Open Waters /v0
    if (frame && typeof frame === "object") {
      if (frame.MessageType === "SubscriptionConfirmation") {
        logLifecycle("subscription_confirmed", {
          compressionEnabled: frame.Message?.CompressionEnabled ?? null,
        });
        return;
      }
      if (typeof frame.error === "string" && !frame.MessageType) {
        const lower = frame.error.toLowerCase();
        const isAuth =
          lower.includes("auth") ||
          lower.includes("key") ||
          lower.includes("token") ||
          lower.includes("unauthorized") ||
          lower.includes("forbidden");
        if (isAuth) {
          authErrorSeen = true;
          stats.authErrorsTotal += 1;
        }
        disconnectReason = `provider_error:${frame.error.slice(0, 120)}`;
        logLifecycle("provider_error", { error: frame.error, isAuth });
        return;
      }
    }

    stats.framesTotal += 1;
    stats.framesSinceHeartbeat += 1;

    writer.writeRecord(
      {
        receivedAt: now.toISOString(),
        provider: PROVIDER,
        frame,
      },
      now
    );
  });

  socket.on("ping", () => {
    lastFrameAt = Date.now();
    armWatchdog();
  });

  socket.on("error", (err) => {
    disconnectReason = `socket_error:${err.code || err.message}`;
    logLifecycle("socket_error", { code: err.code || null, message: err.message });
  });

  socket.on("close", (code, reasonBuf) => {
    const reasonText = reasonBuf ? reasonBuf.toString("utf8") : "";
    const sessionDurationMs = connectedAt ? Date.now() - connectedAt : 0;
    connectedAt = null;
    clearTimers();

    if (ws === socket) {
      ws = null;
    }

    logLifecycle("disconnected", {
      code,
      reason: reasonText || disconnectReason,
      sessionDurationMs,
      framesTotal: stats.framesTotal,
    });

    scheduleReconnect(reasonText || disconnectReason || `close_${code}`, authErrorSeen);
  });
}

// Periodic heartbeat for uptime/rate visibility
const heartbeatTimer = setInterval(() => {
  logLifecycle("heartbeat", {
    connected: ws !== null && ws.readyState === WebSocket.OPEN,
    framesTotal: stats.framesTotal,
    framesInterval: stats.framesSinceHeartbeat,
    parseErrorsTotal: stats.parseErrorsTotal,
    droppedBackpressure: writer.droppedDueToBackpressure,
    reconnectsTotal: stats.reconnectsTotal,
    watchdogTripsTotal: stats.watchdogTripsTotal,
    lastFrameAgeMs: lastFrameAt ? Date.now() - lastFrameAt : null,
  });
  stats.framesSinceHeartbeat = 0;
}, HEARTBEAT_INTERVAL_MS);
heartbeatTimer.unref();

// Graceful shutdown — always flush & finalize gzip trailer cleanly
async function shutdown(signal) {
  if (shuttingDown) {
    return;
  }
  shuttingDown = true;
  clearInterval(heartbeatTimer);
  clearTimers();
  if (reconnectTimer) {
    clearTimeout(reconnectTimer);
    reconnectTimer = null;
  }

  logLifecycle("shutdown_start", {
    signal,
    framesTotal: stats.framesTotal,
    droppedBackpressure: writer.droppedDueToBackpressure,
  });

  if (ws) {
    try {
      ws.close(1000, "shutdown");
    } catch {
      try {
        ws.terminate();
      } catch {
        // ignore
      }
    }
  }

  await writer.closeAll();
  logLifecycle("shutdown_complete", { framesTotal: stats.framesTotal }, true);
  process.exit(0);
}

process.on("SIGINT", () => void shutdown("SIGINT"));
process.on("SIGTERM", () => void shutdown("SIGTERM"));
// On Windows, child_process.kill('SIGTERM') terminates immediately without invoking
// signal handlers. Enabling stdin shutdown lets cross-platform smoke tests exercise
// the exact graceful gzip-flush shutdown path.
if (process.env.ALLOW_STDIN_SHUTDOWN === "1") {
  process.stdin.resume();
  process.stdin.on("data", (chunk) => {
    if (chunk.toString("utf8").trim() === "shutdown") {
      void shutdown("STDIN");
    }
  });
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function parseJsonEnv(name, fallback) {
  const raw = process.env[name];
  if (!raw || !raw.trim()) {
    return fallback;
  }
  try {
    return JSON.parse(raw);
  } catch (err) {
    console.error(`Invalid JSON in ${name}: ${err.message}`);
    process.exit(1);
  }
}

function parsePositiveIntEnv(name, fallback) {
  const raw = process.env[name];
  if (!raw || !raw.trim()) {
    return fallback;
  }
  const parsed = Number.parseInt(raw, 10);
  if (!Number.isFinite(parsed) || parsed <= 0) {
    console.error(`Invalid positive integer in ${name}: ${raw}`);
    process.exit(1);
  }
  return parsed;
}

function validateConfig() {
  if (!WS_URL) {
    console.error(
      `Unknown AIS_PROVIDER="${PROVIDER}" and AIS_URL is not set. Set AIS_PROVIDER=aisstream|openwaters or provide AIS_URL.`
    );
    process.exit(1);
  }
  if (!API_KEY) {
    console.error(
      `AIS_API_KEY is required for provider "${PROVIDER}". Export it in the environment (never commit tokens).`
    );
    process.exit(1);
  }
  if (!Array.isArray(BOUNDING_BOXES) || BOUNDING_BOXES.length === 0) {
    console.error("AIS_BOUNDING_BOXES must be a non-empty array of [[lat1, lon1], [lat2, lon2]] pairs.");
    process.exit(1);
  }
  for (const box of BOUNDING_BOXES) {
    if (!Array.isArray(box) || box.length !== 2) {
      console.error("Each bounding box must have exactly 2 [lat, lon] corners.");
      process.exit(1);
    }
    for (const [lat, lon] of box) {
      if (
        typeof lat !== "number" ||
        typeof lon !== "number" ||
        lat < -90 ||
        lat > 90 ||
        lon < -180 ||
        lon > 180
      ) {
        console.error(`Invalid [lat, lon] coordinate in AIS_BOUNDING_BOXES: [${lat}, ${lon}]`);
        process.exit(1);
      }
    }
  }
}

// Start!
logLifecycle("start", {
  url: WS_URL,
  outputDir: OUTPUT_DIR,
  boundingBoxes: BOUNDING_BOXES,
  filterMessageTypes: FILTER_MESSAGE_TYPES,
  rotateBucketSeconds: ROTATE_BUCKET_SECONDS,
  idleTimeoutMs: IDLE_TIMEOUT_MS,
});
connect();
