// The login form (data/session.js login()).

import { useEffect, useState } from "react";
import { session } from "../data/session.js";

export default function Login() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => { document.title = "Sign in · Wi-Fi Sensor"; }, []);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await session.login(username, password);      // the gate shows the dashboard
    } catch (err) {
      setError(err.message);
      setPassword("");
      setBusy(false);
    }
  };
  return (
    <main className="login v2">
      <form className="card login-card" onSubmit={submit} aria-labelledby="login-h">
        <div className="login-head">
          <h1 id="login-h">Wi-Fi Sensor</h1>
          <span className="muted small">Sign in to see your sensors and their events.</span>
        </div>
        <label className="fl">User name
          <input className="in" autoComplete="username" autoCapitalize="none" spellCheck={false} autoFocus required
                 value={username} onChange={(e) => setUsername(e.target.value)} />
        </label>
        <label className="fl">Password
          <input type="password" className="in" autoComplete="current-password" required value={password}
                 onChange={(e) => setPassword(e.target.value)} />
        </label>
        {error && <span className="bad-text small" role="alert">{error}</span>}
        <button type="submit" className="btn" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
      </form>
    </main>
  );
}
