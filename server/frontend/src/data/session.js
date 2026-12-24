// Who is signed in (schema 23, api/app/v2/auth.py). The session itself is an
// HttpOnly cookie this code never sees; here is only what GET /auth/me says:
//   loading | out (the login form) | in {username, auto, default_password}
//   | error (the server does not answer)
// auto: nobody typed a password - the api's read-only automatic sign-in.
// createSession() is the testable core (session.test.js); useSession() the hook.

import { useSyncExternalStore } from "react";
import { detail } from "./detail.js";

const KEY = "wifi-audit.signed-out";
const LOADING = Object.freeze({ status: "loading", user: null, error: null });

export function createSession(storage, fetchImpl, onChange) {
  let snapshot = LOADING;
  let asking = null;
  const listeners = new Set();
  const set = (status, user = null, error = null) => {
    snapshot = Object.freeze({ status, user, error });
    for (const fn of listeners) fn();
  };
  // TODO(lubos): remove with AUTO_LOGIN_USER (api/app/v2/auth.py), and every use
  // of `auto`. After "Sign out" / "Sign in" this tab shows the form although the
  // api would sign it in automatically.
  const wantsForm = (v) => {
    try {
      if (v === undefined) return storage?.getItem(KEY) === "1";
      if (v) storage?.setItem(KEY, "1"); else storage?.removeItem(KEY);
    } catch {
      // private mode: for this page only
    }
    return v;
  };

  // ask the server; also after a 401 (the session ended)
  function refresh() {
    asking ??= (async () => {
      try {
        const res = await fetchImpl("/api/v2/auth/me", { method: "GET" });
        if (res.status === 401) set("out");
        else if (!res.ok) set("error", null, await detail(res));
        else {
          const user = await res.json();
          if (user.auto && wantsForm()) set("out"); else set("in", user);
        }
      } catch {
        set("error", null, "the server does not answer");
      } finally {
        asking = null;
      }
    })();
    return asking;
  }

  const post = (url, body) => fetchImpl(url, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}),
  });

  // throws with the api's reason; nothing of the last user stays in the cache
  async function login(username, password) {
    const res = await post("/api/v2/auth/login", { username, password });
    if (!res.ok) throw new Error(await detail(res));
    const user = await res.json();
    wantsForm(false);
    onChange?.();
    set("in", user);
  }

  async function logout() {
    const res = await post("/api/v2/auth/logout");
    if (!res.ok) throw new Error(await detail(res));
    showForm();
  }

  function showForm() {
    wantsForm(true);
    set("out");
  }

  return {
    get: () => snapshot,
    subscribe: (fn) => {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
    refresh, login, logout, showForm,
  };
}

function tabStorage() {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

let clearCache = () => {};
// data/query.js registers its cache (it imports this module, not the other way round)
export function onSessionChange(fn) {
  clearCache = fn;
}

export const session = createSession(
  typeof window === "undefined" ? null : tabStorage(),
  (url, init) => fetch(url, { ...init, cache: "no-store" }),
  () => clearCache(),
);

export function useSession() {
  return useSyncExternalStore(session.subscribe, session.get);
}
