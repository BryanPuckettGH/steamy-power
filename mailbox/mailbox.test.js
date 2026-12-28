import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { test } from "node:test";
import { gzipSync } from "node:zlib";
import mailbox from "./index.js";

/** As Cloudflare's database behaves, with the one that Node has. */
function world(allowed = 100) {
  const db = new DatabaseSync(":memory:");
  const prepare = (sql, values = []) => ({
    bind: (...v) => prepare(sql, v.map((x) => (x instanceof ArrayBuffer ? new Uint8Array(x) : x))),
    run: async () => db.prepare(sql).run(...values),
    first: async () => db.prepare(sql).get(...values) ?? null,
    all: async () => ({ results: db.prepare(sql).all(...values) }),
  });
  let left = allowed;
  return { db, env: { DB: { prepare }, SLOW: { limit: async () => ({ success: left-- > 0 }) } } };
}
const report = gzipSync(JSON.stringify({ rows: Array.from({ length: 300 }, (_, i) => [i, i * 7]) }));
const post = (env, body = report, headers = {}) =>
  mailbox.fetch(new Request("https://x.dev/report", { method: "POST", body, headers: { "X-Steamy-Model": "Jupiter", "X-Steamy-Version": "3.9.0-alpha.4", ...headers } }), env);

test("takes a report, once", async () => {
  const { db, env } = world();
  assert.equal((await post(env)).status, 201);
  assert.equal((await post(env)).status, 201);
  const rows = db.prepare("SELECT * FROM reports").all();
  assert.equal(rows.length, 1);
  assert.deepEqual([rows[0].model, rows[0].size, Buffer.from(rows[0].body).equals(report)], ["Jupiter", report.length, true]);
});

test("refuses what is no report", async () => {
  const { env } = world();
  assert.equal((await post(env, "hello ".repeat(100))).status, 400);
  assert.equal((await post(env, report, { "X-Steamy-Version": "x" })).status, 400);
  assert.equal((await post(env, new Uint8Array(1_900_000).fill(0x1f))).status, 413);
  assert.equal((await post(world(0).env)).status, 429);
});

test("only takes so many a day", async () => {
  const { db, env } = world();
  await post(env);
  const add = db.prepare("INSERT INTO reports (hash, at, model) VALUES (?, ?, 'x')");
  for (let i = 0; i < 400; i++) add.run(`${i}`, Math.floor(Date.now() / 1000));
  assert.equal((await post(env, gzipSync("another one ".repeat(300) + Math.random().toString().repeat(30)))).status, 503);
});

test("nobody reads without the key", async () => {
  const { env } = world();
  await post(env);
  for (const [path, method] of [["/reports", "GET"], ["/reports/1", "GET"], ["/reports/1", "DELETE"]])
    assert.equal((await mailbox.fetch(new Request(`https://x.dev${path}`, { method, headers: { Authorization: "Bearer wrong" } }), env)).status, 401);
});

test("with the key", { skip: !process.env.MAILBOX_KEY }, async () => {
  const { env } = world();
  await post(env);
  const ask = (path, method = "GET") => mailbox.fetch(new Request(`https://x.dev${path}`, { method, headers: { Authorization: `Bearer ${process.env.MAILBOX_KEY}` } }), env);
  assert.equal((await (await ask("/reports")).json())[0].model, "Jupiter");
  assert.ok(Buffer.from(await (await ask("/reports/1")).arrayBuffer()).equals(report));
  await ask("/reports/1", "DELETE");
  assert.equal((await ask("/reports/1")).status, 404);
});
