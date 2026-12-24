// The write path (PLAN.md 7.5): every change needs a session that was opened
// with a password (data/session.js; the cookie goes along by itself). send()
// calls a write endpoint and, when it succeeds, marks every cached read stale
// and refetches the ones the page names (a write bumps the account's
// write_version, so every ETag changes). A 401 asks the server who is signed
// in - the login form when nobody is. createWriter() is the testable core
// (write.test.js); useWrite() the hook the pages use.

import { detail } from "./detail.js";
import { store } from "./query.js";
import { session, useSession } from "./session.js";

export const LOCKED = "Sign in to make changes";

export class WriteError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

export function createWriter(fetchImpl, cache, onUnauthorized) {
  async function checked(res) {
    if (res.ok) return res;
    if (res.status === 401) onUnauthorized?.();
    throw new WriteError(res.status, await detail(res));
  }

  // a write: JSON body; afterwards every read is stale and the keys starting
  // with one of `refetch` are loaded again
  async function send(method, url, body, refetch = []) {
    const headers = { Accept: "application/json" };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    const res = await checked(await fetchImpl(url, {
      method, headers, body: body === undefined ? undefined : JSON.stringify(body),
    }));
    const data = res.status === 204 ? null : await res.json();
    cache?.markStale();
    for (const prefix of refetch) cache?.invalidate(prefix);
    return data;
  }

  // a GET that is a file (the label export): the blob and the name the api gives it
  async function download(url) {
    const res = await checked(await fetchImpl(url, { method: "GET" }));
    const m = /filename="([^"]+)"/.exec(res.headers?.get?.("Content-Disposition") ?? "");
    return { blob: await res.blob(), filename: m ? m[1] : "export.csv" };
  }

  return { send, download };
}

export const writer = createWriter(
  (url, init) => fetch(url, { ...init, cache: "no-store" }), store, () => session.refresh(),
);

// hand a downloaded blob to the browser as a file
export function saveFile({ blob, filename }) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

// {unlocked, send(method, url, body, refetchPrefixes), download(url)}
export function useWrite() {
  const { status, user } = useSession();
  return { unlocked: status === "in" && !user.auto, send: writer.send, download: writer.download };
}
