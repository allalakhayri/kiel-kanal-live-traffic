#!/usr/bin/env node
/**
 * Self-contained smoke test for tools/recorder/recorder.mjs.
 *
 * Verifies:
 *  1. permessage-deflate negotiation
 *  2. Subscription sent within 3 s with exact [lat, lon] bounding box and FilterMessageTypes
 *  3. Binary frames (aisstream) and text frames (Open Waters) both recorded accurately
 *  4. File rotation produces valid, readable .jsonl.gz files
 *  5. Reconnect after forced network drop
 *  6. Idle watchdog reconnect after server silence
 *  7. Graceful shutdown flushes gzip trailers cleanly
 *  8. API key NEVER appears in stdout, stderr, lifecycle log, or recordings
 */

import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import zlib from "node:zlib";
import { WebSocketServer } from "ws";

const SECRET = "TEST_SECRET_TOKEN_DO_NOT_LEAK_999";
const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "kct-recorder-smoke-"));

let connectionCount = 0;
let sawPerMessageDeflate = false;
let subscriptionLatencyMs = null;
let receivedSubscription = null;

function makePositionFrame(mmsi, lat, lon, extra = {}) {
  return {
    MessageType: "PositionReport",
    MetaData: {
      MMSI: mmsi,
      ShipName: "TEST VESSEL",
      latitude: lat,
      longitude: lon,
      time_utc: new Date().toISOString().replace("T", " ").replace("Z", " +0000 UTC"),
      ...extra,
    },
    Message: {
      PositionReport: {
        UserID: mmsi,
        Latitude: lat,
        Longitude: lon,
        Sog: 7.4,
        Cog: 81.2,
        TrueHeading: 80,
        NavigationalStatus: 0,
        Timestamp: new Date().getUTCSeconds(),
      },
    },
  };
}

const wss = new WebSocketServer({ port: 0, perMessageDeflate: true });

await new Promise((resolve) => wss.once("listening", resolve));
const { port } = wss.address();
const wsUrl = `ws://127.0.0.1:${port}/v0/stream`;

let recorderDoneResolve;
const allScenariosDone = new Promise((resolve) => {
  recorderDoneResolve = resolve;
});

wss.on("connection", (ws, req) => {
  connectionCount += 1;
  const connId = connectionCount;
  const connectedMs = Date.now();
  const extHeader = req.headers["sec-websocket-extensions"] || "";
  if (extHeader.includes("permessage-deflate")) {
    sawPerMessageDeflate = true;
  }

  ws.once("message", (raw) => {
    const sub = JSON.parse(raw.toString("utf8"));
    if (connId === 1) {
      subscriptionLatencyMs = Date.now() - connectedMs;
      receivedSubscription = sub;
    }

    // Send aisstream-style confirmation
    ws.send(
      JSON.stringify({
        MessageType: "SubscriptionConfirmation",
        Message: { CompressionEnabled: true },
      })
    );

    if (connId === 1) {
      // Frame 1: Binary frame (UTF-8 JSON, like aisstream)
      ws.send(Buffer.from(JSON.stringify(makePositionFrame(211000001, 53.8912, 9.1405)), "utf8"), {
        binary: true,
      });
      // Frame 2: Text frame with Open Waters source field
      ws.send(
        JSON.stringify(
          makePositionFrame(211000002, 54.3672, 10.1455, { source: "peer:de-kiel" })
        ),
        { binary: false }
      );
      // Wait across a 1-second rotation boundary (< IDLE_TIMEOUT_MS), send Frame 3, then simulate abrupt network drop
      setTimeout(() => {
        if (ws.readyState === ws.OPEN) {
          ws.send(
            Buffer.from(JSON.stringify(makePositionFrame(211000003, 54.1501, 9.6502)), "utf8"),
            { binary: true }
          );
          setTimeout(() => ws.terminate(), 200);
        }
      }, 1200);
    } else if (connId === 2) {
      // Frame 4: then go silent to trigger the idle watchdog (IDLE_TIMEOUT_MS = 1800)
      ws.send(JSON.stringify(makePositionFrame(211000004, 53.895, 9.148)), { binary: false });
    } else if (connId === 3) {
      // Frame 5 after watchdog reconnect, then finish test
      ws.send(JSON.stringify(makePositionFrame(211000005, 54.369, 10.141)), { binary: false });
      setTimeout(() => recorderDoneResolve(), 300);
    }
  });
});

let stdoutBuf = "";
let stderrBuf = "";

const child = spawn(process.execPath, [path.resolve("recorder.mjs")], {
  env: {
    ...process.env,
    AIS_PROVIDER: "openwaters",
    AIS_URL: wsUrl,
    AIS_API_KEY: SECRET,
    OUTPUT_DIR: tmpDir,
    ROTATE_BUCKET_SECONDS: "1",
    IDLE_TIMEOUT_MS: "2000",
    BASE_BACKOFF_MS: "300",
    MAX_BACKOFF_MS: "500",
    HEARTBEAT_INTERVAL_MS: "60000",
    ALLOW_STDIN_SHUTDOWN: "1",
  },
  stdio: ["pipe", "pipe", "pipe"],
});

child.stdout.on("data", (d) => {
  stdoutBuf += d.toString("utf8");
});
child.stderr.on("data", (d) => {
  stderrBuf += d.toString("utf8");
});

const timeout = setTimeout(() => {
  child.kill();
  wss.close();
  console.error("Smoke test timed out!\nSTDOUT:\n", stdoutBuf, "\nSTDERR:\n", stderrBuf);
  process.exit(1);
}, 15_000);

await allScenariosDone;
child.stdin.write("shutdown\n");

const exitCode = await new Promise((resolve) => child.once("exit", resolve));
clearTimeout(timeout);
await new Promise((resolve) => wss.close(resolve));

// ---------------------------------------------------------------------------
// Assertions
// ---------------------------------------------------------------------------

try {
  assert.equal(exitCode, 0, `Recorder exited with code ${exitCode}; stderr=${stderrBuf}`);
  assert.equal(sawPerMessageDeflate, true, "permessage-deflate was not negotiated");
  assert.ok(
    subscriptionLatencyMs !== null && subscriptionLatencyMs < 3000,
    `Subscription took ${subscriptionLatencyMs} ms (must be < 3000 ms)`
  );
  assert.equal(receivedSubscription.APIKey, SECRET);
  assert.deepEqual(receivedSubscription.BoundingBoxes, [[[53.8, 8.95], [54.5, 10.3]]]);
  assert.deepEqual(receivedSubscription.FilterMessageTypes, [
    "PositionReport",
    "ShipStaticData",
    "StandardClassBPositionReport",
    "ExtendedClassBPositionReport",
    "StaticDataReport",
  ]);
  assert.equal(connectionCount, 3, `Expected 3 connections (initial + drop + watchdog), got ${connectionCount}`);

  // Verify rotated .jsonl.gz files
  const files = fs.readdirSync(tmpDir).sort();
  const gzFiles = files.filter((f) => f.endsWith(".jsonl.gz"));
  assert.ok(gzFiles.length >= 2, `Expected >= 2 rotated .jsonl.gz files, found: ${gzFiles.join(", ")}`);

  const allRecords = [];
  for (const f of gzFiles) {
    const raw = fs.readFileSync(path.join(tmpDir, f));
    const text = zlib.gunzipSync(raw).toString("utf8");
    assert.ok(!text.includes(SECRET), `SECRET leaked into recording file ${f}`);
    const lines = text.trim().split("\n").filter(Boolean);
    for (const line of lines) {
      allRecords.push(JSON.parse(line));
    }
  }

  const mmsis = allRecords.map((r) => r.frame.MetaData.MMSI);
  assert.equal(
    allRecords.length,
    5,
    `Expected 5 recorded data frames, got ${allRecords.length} (mmsis=${JSON.stringify(mmsis)}, files=${gzFiles.join(",")})\nSTDOUT:\n${stdoutBuf}`
  );
  assert.deepEqual(mmsis, [211000001, 211000002, 211000003, 211000004, 211000005]);
  assert.equal(allRecords[1].frame.MetaData.source, "peer:de-kiel");

  // Verify lifecycle log events
  const lifecyclePath = path.join(tmpDir, "openwaters-lifecycle.jsonl");
  const lifecycleText = fs.readFileSync(lifecyclePath, "utf8");
  assert.ok(!lifecycleText.includes(SECRET), "SECRET leaked into lifecycle log");
  assert.ok(!stdoutBuf.includes(SECRET), "SECRET leaked into stdout");
  assert.ok(!stderrBuf.includes(SECRET), "SECRET leaked into stderr");

  const lifecycleEvents = lifecycleText
    .trim()
    .split("\n")
    .map((l) => JSON.parse(l).event);

  for (const required of [
    "start",
    "handshake_upgrade",
    "connected",
    "subscription_sent",
    "subscription_confirmed",
    "file_rotated",
    "disconnected",
    "reconnect_scheduled",
    "watchdog_timeout",
    "shutdown_complete",
  ]) {
    assert.ok(
      lifecycleEvents.includes(required),
      `Missing expected lifecycle event "${required}". Events: ${lifecycleEvents.join(", ")}`
    );
  }

  console.log(
    `SMOKE TEST PASSED: ${gzFiles.length} rotated .jsonl.gz files, ${allRecords.length} frames, ` +
      `${connectionCount} connections (drop + watchdog), sub latency=${subscriptionLatencyMs}ms, 0 secret leaks.`
  );
} finally {
  fs.rmSync(tmpDir, { recursive: true, force: true });
}
