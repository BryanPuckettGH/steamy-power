import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { test } from "node:test";
import mailbox from "./index.js";

/** As Cloudflare's database behaves, with the one that Node has. */
function world(allowed = 1000) {
  const db = new DatabaseSync(":memory:");
  const prepare = (sql, values = []) => ({
    bind: (...v) => prepare(sql, v),
    run: async () => db.prepare(sql).run(...values),
    first: async () => db.prepare(sql).get(...values) ?? null,
  });
  let left = allowed;
  return { db, env: { DB: { prepare }, SLOW: { limit: async () => ({ success: left-- > 0 }) } } };
}
const report = (x = 7) => JSON.stringify({ note: "the fan is loud, 23 °C", rows: Array.from({ length: 300 }, (_, i) => [i, i * x]) });
const post = async (env, body = report(), headers = {}) =>
  (await mailbox.fetch(new Request("https://x.dev/report", { method: "POST", body, headers: { "X-Steamy-Model": "Jupiter", "X-Steamy-Version": "3.9.0-alpha.4", ...headers } }), env)).status;

test("takes a report, once", async () => {
  const { db, env } = world();
  assert.equal(await post(env), 201);
  assert.equal(await post(env), 201);
  assert.equal(await post(env, report(8)), 201);
  const rows = db.prepare("SELECT * FROM reports").all();
  assert.deepEqual(rows.map((r) => [r.model, r.body]), [["Jupiter", report()], ["Jupiter", report(8)]]);
  assert.equal(db.prepare("SELECT MAX(json_extract(value, '$[1]')) AS most FROM reports, json_each(body, '$.rows') WHERE n = 1").get().most, 299 * 7);
});

test("refuses what is no report", async () => {
  const { db, env } = world();
  assert.equal(await post(env, "hello ".repeat(100)), 400);
  assert.equal(await post(env, JSON.stringify({ a: "x".repeat(500) })), 400);
  assert.equal(await post(env, report(), { "X-Steamy-Version": "x" }), 400);
  assert.equal(await post(env, " ".repeat(1_900_000)), 413);
  assert.equal(await post(world(0).env), 429);
  assert.equal(db.prepare("SELECT COUNT(*) AS n FROM reports").get().n, 0);
});

test("only takes so many", async () => {
  const { db, env } = world();
  for (let i = 0; i < 300; i++) assert.equal(await post(env, report(i)), 201);
  assert.equal(await post(env, report(999)), 503);
  db.exec("UPDATE reports SET at = 0");
  assert.equal(await post(env, report(999)), 201);
  db.exec("UPDATE reports SET size = 400000000");
  assert.equal(await post(env, report(1000)), 503);
});

test("nobody can read", async () => {
  const { env } = world();
  await post(env);
  for (const path of ["/report", "/reports", "/reports/1", "/x"]) assert.equal((await mailbox.fetch(new Request(`https://x.dev${path}`), env)).status, 404);
  assert.match(await (await mailbox.fetch(new Request("https://x.dev/"), env)).text(), /nothing to see/);
});
