#!/usr/bin/env node
/**
 * Generates an Ed25519 keypair using Node's built-in crypto module and requests
 * a free non-commercial Open Waters personal token (ak1...) from
 * POST https://ais.openwaters.io/v1/keys.
 *
 * Follows https://openwaters.io/api/ais/#post-v1-keys:
 *   - Signs the 6-line payload: aiscast-key\n<pubkey>\n<ts>\n0\n\n
 *   - Sends a descriptive User-Agent header (required by Open Waters)
 *   - Does NOT write any secrets into the git repository
 */

import crypto from "node:crypto";

const USER_AGENT = (
  process.env.AIS_USER_AGENT ||
  "kiel-kanal-live-traffic-spike/0.1 (https://github.com/allalakhayri/kiel-kanal-live-traffic)"
).trim();

const { publicKey, privateKey } = crypto.generateKeyPairSync("ed25519");

// Raw 32-byte Ed25519 public key (last 32 bytes of SPKI DER), base64url without padding
const spkiDer = publicKey.export({ type: "spki", format: "der" });
const rawPub = spkiDer.subarray(spkiDer.length - 32);
const pubkey = rawPub.toString("base64url");

const ts = Math.floor(Date.now() / 1000);
// 6 lines joined by \n, no trailing newline: aiscast-key, pubkey, ts, bind_ip (0), name (), vessel_name ()
const message = `aiscast-key\n${pubkey}\n${ts}\n0\n\n`;
const sig = crypto.sign(null, Buffer.from(message, "utf8"), privateKey).toString("base64url");

const res = await fetch("https://ais.openwaters.io/v1/keys", {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    "User-Agent": USER_AGENT,
  },
  body: JSON.stringify({ pubkey, ts, sig }),
});

const bodyText = await res.text();
if (!res.ok) {
  console.error(`Failed to mint token (HTTP ${res.status}): ${bodyText}`);
  process.exit(1);
}

let data;
try {
  data = JSON.parse(bodyText);
} catch {
  console.log("Response:", bodyText);
  process.exit(0);
}

const token = data.token || data.key || data.api_key || bodyText;
console.log("Open Waters personal token created successfully!");
console.log("Copy this into tools/recorder/.env (gitignored) as OPENWATERS_API_KEY=<token>:\n");
console.log(token);
