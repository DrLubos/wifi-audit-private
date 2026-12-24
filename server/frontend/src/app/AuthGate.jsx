// Nothing of the dashboard without a session: the login form when nobody is
// signed in, then the page the address names.

import { useEffect } from "react";
import { session, useSession } from "../data/session.js";
import Login from "./Login.jsx";

export default function AuthGate({ children }) {
  const { status, error } = useSession();
  useEffect(() => { session.refresh(); }, []);
  if (status === "in") return children;
  if (status === "out") return <Login />;
  return (
    <main className="login v2">
      {status === "error" && (
        <section className="card login-card" role="alert">
          <h1>Wi-Fi Sensor</h1>
          <span className="bad-text">{error}</span>
          <button type="button" className="btn" onClick={session.refresh}>Try again</button>
        </section>
      )}
    </main>
  );
}
