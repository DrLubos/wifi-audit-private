// Settings > Account: who is signed in and a new password (PUT /auth/password;
// every other session of the user ends).

import { useState } from "react";
import { session, useSession } from "../../data/session.js";
import { useSave } from "./form.jsx";
import { PASSWORD_MIN, passwordProblem } from "./settings.js";

const EMPTY = { current: "", next: "", again: "" };

export default function AccountTab() {
  const { user } = useSession();
  const save = useSave();
  const [f, setF] = useState(EMPTY);
  const problem = passwordProblem(f);
  const submit = async (e) => {
    e.preventDefault();
    const done = await save.run(async (w) => {
      await w.send("PUT", "/api/v2/auth/password", { current: f.current, new: f.next });
      return true;
    }, "Password changed. Other browsers are signed out.");
    if (!done) return;
    setF(EMPTY);
    session.refresh();
  };
  const field = (k, label, autoComplete) => (
    <label className="fl">{label}
      <input type="password" className="in" autoComplete={autoComplete} value={f[k]}
             onChange={(e) => { setF({ ...f, [k]: e.target.value }); save.clear(); }} />
    </label>
  );
  return (
    <section className="card set-card" aria-labelledby="acc-h">
      <div className="set-head">
        <h2 id="acc-h">Account</h2>
        <span className="muted small">Signed in as <span className="em">{user.username}</span>.</span>
      </div>
      {!save.w.unlocked && <span className="muted">Sign in to change the password.</span>}
      {save.w.unlocked && (
        <form className="pw-form" onSubmit={submit}>
          {user.default_password && (
            <span className="bad-text small">This user still has the default password. Anyone who guesses it can change settings.</span>
          )}
          {field("current", "Current password", "current-password")}
          {field("next", `New password (at least ${PASSWORD_MIN} characters)`, "new-password")}
          {field("again", "New password again", "new-password")}
          <div className="save-bar">
            <span className="save-msg" role="status">
              {save.state.error && <span className="bad-text">{save.state.error}</span>}
              {save.state.ok && <span className="ok-text">{save.state.ok}</span>}
              {!save.state.error && !save.state.ok && f.again && problem && <span className="bad-text">{problem}</span>}
            </span>
            <button type="submit" className="btn" disabled={Boolean(problem) || save.state.busy} title={problem ?? undefined}>
              {save.state.busy ? "Saving…" : "Change password"}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
