// Settings > Notifications: who gets the notification e-mails and the free
// disk space that raises one (account_settings, schema 23). The addresses are
// personal: the api gives them only to a user who signed in with a password.

import { useState } from "react";
import { Link } from "react-router-dom";
import ErrorBox from "../../components/ErrorBox.jsx";
import Skeleton from "../../components/Skeleton.jsx";
import { ep } from "../../data/keys.js";
import { useQuery } from "../../data/query.js";
import { SaveBar, useDraft, useSave } from "./form.jsx";
import { addEmail, notificationsBody, notificationsDraft, notificationsProblem } from "./settings.js";

export default function NotificationsTab() {
  const save = useSave();
  const [key, url] = ep.settingsNotifications();
  const q = useQuery(key, save.w.unlocked ? url : null);
  const { draft, setDraft, dirty, reset } = useDraft(q.data, notificationsDraft, notificationsBody);
  const [entry, setEntry] = useState("");
  const [entryError, setEntryError] = useState(null);
  const add = (e) => {
    e.preventDefault();
    const r = addEmail(draft.emails, entry);
    setEntryError(r.error ?? null);
    if (r.error) return;
    setDraft({ ...draft, emails: r.emails });
    setEntry("");
  };
  const problem = draft ? notificationsProblem(draft, entry) : null;
  const onSave = () => save.run((w) => w.send("PUT", url, notificationsBody(draft), ["settings.notifications"]), "Saved.");
  return (
    <section className="card set-card" aria-labelledby="not-h">
      <div className="set-head">
        <h2 id="not-h">Notifications</h2>
        <span className="muted small">
          Who is e-mailed when a sensor goes silent or a disk runs low; security events are not e-mailed yet. E-mails
          leave only once a mail account is configured on the server.
        </span>
      </div>
      {!save.w.unlocked && <span className="muted">Sign in to see and change the recipients.</span>}
      {save.w.unlocked && q.error && <ErrorBox error={q.error} />}
      {save.w.unlocked && !draft && !q.error && <Skeleton height={180} />}
      {save.w.unlocked && draft && (
        <>
          <div>
            <div className="set-row">
              <div className="set-row-text">
                <span className="em">Recipients</span>
                <span className="muted small">Up to 20 addresses; each one gets every notification.</span>
              </div>
              <div className="mail-list">
                {draft.emails.length === 0 && <span className="muted small">No recipients yet - nobody is notified.</span>}
                {draft.emails.length > 0 && (
                  <ul>
                    {draft.emails.map((m) => (
                      <li key={m}>
                        <span>{m}</span>
                        <button type="button" className="btn2" aria-label={`Remove ${m}`}
                                onClick={() => setDraft({ ...draft, emails: draft.emails.filter((x) => x !== m) })}>
                          Remove
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
                <form className="mail-add" onSubmit={add} noValidate>
                  <input type="email" className="in" placeholder="name@example.com" aria-label="E-mail address to add"
                         aria-invalid={Boolean(entryError)} value={entry}
                         onChange={(e) => { setEntry(e.target.value); setEntryError(null); }} />
                  <button type="submit" className="btn2 btn-lg" disabled={!entry.trim()}>Add</button>
                </form>
                {entryError && <span className="bad-text small" role="alert">{entryError}</span>}
              </div>
            </div>
            <div className="set-row">
              <div className="set-row-text">
                <span className="em">Alert when free disk space falls below</span>
                <span className="muted small">On the server or on a sensor.</span>
              </div>
              <div className="set-row-control">
                <input type="number" className="in num" style={{ width: 80 }} step="0.5" value={draft.disk_min_gb}
                       aria-label="Free disk space in GB" onChange={(e) => setDraft({ ...draft, disk_min_gb: e.target.value })} />
                <span>GB</span>
              </div>
            </div>
            <div className="set-row last">
              <div className="set-row-text">
                <span className="em">Alert when a sensor sends no data for longer than</span>
                <span className="muted small">The same limit as for the sensor events, set in <Link to="/settings/detectors">Detectors</Link>.</span>
              </div>
              <div className="set-row-control"><span>{q.data?.offline_min} min</span></div>
            </div>
          </div>
          <SaveBar label="Save notifications" dirty={dirty} problem={problem} save={save} onSave={onSave}
                   onDiscard={() => { reset(); setEntry(""); setEntryError(null); save.clear(); }} />
        </>
      )}
    </section>
  );
}
