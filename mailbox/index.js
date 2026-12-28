// The mailbox for test reports from Steamy Power. It runs on Cloudflare and only takes reports in. There is no
// way to read one through it: that only works for the owner of the Cloudflare account, in the database itself.
// The sender's address is used to slow down somebody who sends too much. It is never stored.
const MOST_BYTES = 1_800_000;   // a row in the database holds 2 MB
const MOST_A_DAY = 300, MOST_KEPT_BYTES = 430_000_000;      // the free database holds 500 MB
const DAY = 86_400;

const say = (status, body) => Response.json(body, { status, headers: { "Cache-Control": "no-store" } });
const text = (v, most) => (typeof v === "string" ? v.replace(/[\u0000-\u001f]/g, " ").slice(0, most) : "");
const hash = async (bytes) => [...new Uint8Array(await crypto.subtle.digest("SHA-256", bytes))].map((b) => b.toString(16).padStart(2, "0")).join("");

const made = new WeakSet();
async function database(env) {
  if (!made.has(env.DB)) {
    await env.DB.prepare(
      "CREATE TABLE IF NOT EXISTS reports (n INTEGER PRIMARY KEY AUTOINCREMENT, hash TEXT UNIQUE, at INTEGER, model TEXT, version TEXT, size INTEGER, body TEXT)",
    ).run();
    made.add(env.DB);
  }
  return env.DB;
}

async function take(request, env) {
  const { success } = await env.SLOW.limit({ key: request.headers.get("CF-Connecting-IP") ?? "none" });
  if (!success) return say(429, { error: "slow_down" });
  if (Number(request.headers.get("Content-Length") ?? 0) > MOST_BYTES) return say(413, { error: "too_big" });
  const bytes = await request.arrayBuffer();
  if (bytes.byteLength > MOST_BYTES) return say(413, { error: "too_big" });
  const model = text(request.headers.get("X-Steamy-Model"), 60), version = text(request.headers.get("X-Steamy-Version"), 30);
  if (bytes.byteLength < 200 || !model || !/^\d+\.\d+\.\d+(-alpha\.\d+)?$/.test(version)) return say(400, { error: "no_report" });
  const db = await database(env), now = Math.floor(Date.now() / 1000);
  const { today, kept } = await db.prepare("SELECT COALESCE(SUM(size), 0) AS kept, COALESCE(SUM(at > ?), 0) AS today FROM reports").bind(now - DAY).first();
  if (today >= MOST_A_DAY || kept >= MOST_KEPT_BYTES) return say(503, { error: "full" });
  const name = await hash(bytes);
  // The database looks whether it is a report. The same one twice, because the first answer got lost, is one.
  await db
    .prepare(
      "INSERT OR IGNORE INTO reports (hash, at, model, version, size, body) SELECT ?1, ?2, ?3, ?4, ?5, ?6 WHERE CASE WHEN json_valid(?6) THEN json_type(?6, '$.rows') = 'array' ELSE 0 END",
    )
    .bind(name, now, model, version, bytes.byteLength, new TextDecoder().decode(bytes))
    .run();
  const there = await db.prepare("SELECT n FROM reports WHERE hash = ?").bind(name).first();
  return there ? say(201, { ok: true }) : say(400, { error: "no_report" });
}

export default {
  async fetch(request, env) {
    const { pathname } = new URL(request.url);
    if (request.method === "POST" && pathname === "/report") {
      try {
        return await take(request, env);
      } catch (e) {
        console.error(e);
        return say(500, { error: "failed" });
      }
    }
    return new Response("Test reports from Steamy Power arrive here. There is nothing to see.", { status: pathname === "/" ? 200 : 404 });
  },
};
