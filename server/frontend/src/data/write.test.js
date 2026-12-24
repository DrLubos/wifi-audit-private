import { atest, eq, done } from "../testing/tiny.js";
import { createWriter } from "./write.js";

function respond(status, body) {
  return { status, ok: status >= 200 && status < 300, json: async () => body };
}
function fakeFetch(...responses) {
  const calls = [];
  const fn = async (url, init) => {
    calls.push([url, init.method, init.body ?? null]);
    return responses.shift();
  };
  fn.calls = calls;
  return fn;
}
function fakeCache() {
  const c = { stale: 0, refetched: [] };
  c.markStale = () => { c.stale += 1; };
  c.invalidate = (p) => { c.refetched.push(p); };
  return c;
}

await atest("send: the body, stale reads, refetched keys; a refusal leaves the cache alone, a 401 asks who is signed in", async () => {
  const cache = fakeCache();
  const f = fakeFetch(respond(200, { ok: 1 }), respond(422, { detail: "ssid: 1 to 32 bytes" }), respond(401, {}));
  let asked = 0;
  const w = createWriter(f, cache, () => { asked += 1; });
  eq(await w.send("PUT", "/api/v2/settings/networks", { networks: [] }, ["settings.networks"]), { ok: 1 });
  eq(f.calls[0], ["/api/v2/settings/networks", "PUT", '{"networks":[]}']);
  eq([cache.stale, cache.refetched], [1, ["settings.networks"]]);
  let err = null;
  await w.send("PUT", "/x", {}).catch((e) => { err = e; });
  eq([err.status, err.message, asked], [422, "ssid: 1 to 32 bytes", 0]);
  await w.send("PUT", "/x", {}).catch((e) => { err = e; });
  eq([err.status, asked, cache.stale], [401, 1, 1]);
});

await atest("download: the blob and the file name; a 401 asks who is signed in", async () => {
  const csvRes = { status: 200, ok: true, blob: async () => "BLOB", headers: { get: (k) => (k === "Content-Disposition" ? 'attachment; filename="wifi-audit-labels-20261013.csv"' : null) } };
  const f = fakeFetch(csvRes, respond(401, {}), { ...csvRes, headers: { get: () => null } });
  let asked = 0;
  const w = createWriter(f, null, () => { asked += 1; });
  eq(await w.download("/api/v2/events/export/labels.csv"), { blob: "BLOB", filename: "wifi-audit-labels-20261013.csv" });
  eq(f.calls[0], ["/api/v2/events/export/labels.csv", "GET", null]);
  let err = null;
  await w.download("/x").catch((e) => { err = e; });
  eq([err.status, asked], [401, 1]);
  eq((await w.download("/y")).filename, "export.csv");                 // no header: a plain name
});

done();
