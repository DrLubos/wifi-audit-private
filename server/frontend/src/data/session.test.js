import { atest, eq, done } from "../testing/tiny.js";
import { createSession } from "./session.js";

function memory() {
  const m = {};
  return { getItem: (k) => m[k] ?? null, setItem: (k, v) => { m[k] = v; }, removeItem: (k) => { delete m[k]; } };
}
const respond = (status, body) => ({ status, ok: status >= 200 && status < 300, json: async () => body });
function fakeFetch(...responses) {
  const fn = async (url, init) => {
    fn.calls.push([url, init.method, init.body ?? null]);
    const r = responses.shift();
    if (r instanceof Error) throw r;
    return r;
  };
  fn.calls = [];
  return fn;
}
const LUBOS = { username: "lubos", auto: false, default_password: true };
const AUTO = { ...LUBOS, auto: true };

await atest("nobody signed in: the form; a wrong password keeps it; the right one opens the dashboard", async () => {
  const f = fakeFetch(respond(401, {}), respond(401, { detail: "wrong user name or password" }), respond(200, LUBOS));
  let cleared = 0;
  const s = createSession(memory(), f, () => { cleared += 1; });
  eq(s.get().status, "loading");
  await s.refresh();
  eq(s.get().status, "out");
  let err = null;
  await s.login("lubos", "nope").catch((e) => { err = e; });
  eq([err.message, s.get().status, cleared], ["wrong user name or password", "out", 0]);
  await s.login("lubos", "right");
  eq([s.get().status, s.get().user.username, cleared], ["in", "lubos", 1]);
  eq(f.calls[2], ["/api/v2/auth/login", "POST", '{"username":"lubos","password":"right"}']);
});

await atest("sign out ends the session on the server and shows the form", async () => {
  const f = fakeFetch(respond(200, LUBOS), respond(204), respond(200, AUTO));
  const storage = memory();
  const s = createSession(storage, f, null);
  await s.refresh();
  await s.logout();
  eq([s.get().status, f.calls[1]], ["out", ["/api/v2/auth/logout", "POST", "{}"]]);
  // a reload of the tab: the automatic sign-in does not undo it
  const again = createSession(storage, f, null);
  await again.refresh();
  eq(again.get().status, "out");
});

await atest("a failed sign out is not shown as one", async () => {
  const s = createSession(memory(), fakeFetch(respond(200, LUBOS), respond(503, { detail: "database unavailable" })), null);
  await s.refresh();
  let err = null;
  await s.logout().catch((e) => { err = e; });
  eq([err.message, s.get().status], ["database unavailable", "in"]);
});

await atest("the automatic sign-in: read only, until the form is asked for and used", async () => {
  const s = createSession(memory(), fakeFetch(respond(200, AUTO), respond(200, LUBOS)), null);
  await s.refresh();
  eq([s.get().status, s.get().user.auto], ["in", true]);
  s.showForm();
  eq(s.get().status, "out");
  await s.login("lubos", "right");
  eq([s.get().status, s.get().user.auto], ["in", false]);
});

await atest("a session that ended leads to the form; a server that does not answer is an error, not the form", async () => {
  const s = createSession(memory(), fakeFetch(respond(200, LUBOS), respond(401, {}), respond(503, { detail: "database unavailable" }),
                                              new TypeError("network")), null);
  await s.refresh();
  await Promise.all([s.refresh(), s.refresh()]);        // two 401s at once ask once
  eq(s.get().status, "out");
  await s.refresh();
  eq([s.get().status, s.get().error], ["error", "database unavailable"]);
  await s.refresh();
  eq([s.get().status, s.get().error], ["error", "the server does not answer"]);
});

done();
