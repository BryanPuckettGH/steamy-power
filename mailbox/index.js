// The mailbox for test reports from Steamy Power. It runs on Cloudflare and takes reports in. Nobody can read
// one here without the key, and this file only knows the key's fingerprint. The sender's address is used to
// slow down somebody who sends too much. It is never stored.
const KEY = "c94439eecb4cf5645743fee19c081d18b41d811a9446af2a88c245582bb32720";
const MOST_BYTES = 1_800_000;   // a row in the database holds 2 MB
const MOST_A_DAY = 400, MOST_KEPT = 2500;
const DAY = 86_400;

const say = (status, body) => Response.json(body, { status, headers: { "Cache-Control": "no-store" } });
const hex = async (bytes) => [...new Uint8Array(await crypto.subtle.digest("SHA-256", bytes))].map((b) => b.toString(16).padStart(2, "0")).join("");
const text = (v, most) => (typeof v === "string" ? v.replace(/[\u0000-\u001f]/g, " ").slice(0, most) : "");

const made = new WeakSet();
async function database(env) {
  if (!made.has(env.DB)) {
    await env.DB.prepare(
      "CREATE TABLE IF NOT EXISTS reports (n INTEGER PRIMARY KEY AUTOINCREMENT, hash TEXT UNIQUE, at INTEGER, model TEXT, version TEXT, size INTEGER, body BLOB)",
    ).run();
    made.add(env.DB);
  }
  return env.DB;
}

async function take(request, env) {
  const { success } = await env.SLOW.limit({ key: request.headers.get("CF-Connecting-IP") ?? "none" });
  if (!success) return say(429, { error: "slow_down" });
  if (Number(request.headers.get("Content-Length") ?? 0) > MOST_BYTES) return say(413, { error: "too_big" });
  const body = await request.arrayBuffer();
  if (body.byteLength > MOST_BYTES) return say(413, { error: "too_big" });
  const start = new Uint8Array(body, 0, Math.min(2, body.byteLength));
  const model = text(request.headers.get("X-Steamy-Model"), 60), version = text(request.headers.get("X-Steamy-Version"), 30);
  if (start[0] !== 0x1f || start[1] !== 0x8b || body.byteLength < 200 || !model || !/^\d+\.\d+\.\d+(-alpha\.\d+)?$/.test(version)) return say(400, { error: "no_report" });
  const db = await database(env), now = Math.floor(Date.now() / 1000);
  const { today, kept } = await db.prepare("SELECT COUNT(*) AS kept, COALESCE(SUM(at > ?), 0) AS today FROM reports").bind(now - DAY).first();
  if (today >= MOST_A_DAY || kept >= MOST_KEPT) return say(503, { error: "full" });
  // The same report twice, because the first answer got lost, is one report.
  await db.prepare("INSERT OR IGNORE INTO reports (hash, at, model, version, size, body) VALUES (?, ?, ?, ?, ?, ?)").bind(await hex(body), now, model, version, body.byteLength, body).run();
  return say(201, { ok: true });
}

async function owner(request, url, env) {
  const key = (request.headers.get("Authorization") ?? "").replace(/^Bearer /, "");
  if ((await hex(new TextEncoder().encode(key))) !== KEY) return say(401, { error: "no" });
  const db = await database(env), n = Number(url.pathname.split("/")[2] || NaN);
  if (Number.isNaN(n)) {
    const { results } = await db.prepare("SELECT n, at, model, version, size FROM reports WHERE n > ? ORDER BY n LIMIT 200").bind(Number(url.searchParams.get("after")) || 0).all();
    return say(200, results);
  }
  if (request.method === "DELETE") {
    await db.prepare("DELETE FROM reports WHERE n = ?").bind(n).run();
    return say(200, { ok: true });
  }
  const row = await db.prepare("SELECT body FROM reports WHERE n = ?").bind(n).first();
  return row ? new Response(new Uint8Array(row.body), { headers: { "Content-Type": "application/gzip", "Cache-Control": "no-store" } }) : say(404, { error: "none" });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    try {
      if (request.method === "POST" && url.pathname === "/report") return await take(request, env);
      if (url.pathname.startsWith("/reports")) return await owner(request, url, env);
    } catch (e) {
      console.error(e);
      return say(500, { error: "failed" });
    }
    return new Response("Test reports from Steamy Power arrive here. There is nothing to see.", { status: url.pathname === "/" ? 200 : 404 });
  },
};
