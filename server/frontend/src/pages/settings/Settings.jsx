// Settings (/settings/:tab, boards/Settings.dc.html, SettingsSensors.dc.html):
// one route per tab - Networks, Classification, Detectors, Notifications,
// Sensors, Account. Saving needs a user who signed in with a password
// (data/write.js), each save is one audited transaction.

import { Link, Navigate, useParams } from "react-router-dom";
import { session } from "../../data/session.js";
import { useWrite } from "../../data/write.js";
import AccountTab from "./AccountTab.jsx";
import ClassificationTab from "./ClassificationTab.jsx";
import DetectorsTab from "./DetectorsTab.jsx";
import NetworksTab from "./NetworksTab.jsx";
import NotificationsTab from "./NotificationsTab.jsx";
import SensorsTab from "./SensorsTab.jsx";
import { TABS } from "./settings.js";
import "./settings.css";

const PAGES = {
  networks: NetworksTab, classification: ClassificationTab, detectors: DetectorsTab, notifications: NotificationsTab,
  sensors: SensorsTab, account: AccountTab,
};

export default function Settings() {
  const { tab } = useParams();
  const w = useWrite();
  const Page = PAGES[tab];
  if (!Page) return <Navigate to="/settings/networks" replace />;
  return (
    <main className="content v2 settings" style={{ gap: 20 }}>
      <h1>Settings</h1>
      <nav aria-label="Settings sections" className="set-tabs">
        {TABS.map(([k, label]) => (
          <Link key={k} to={`/settings/${k}`} aria-current={k === tab ? "page" : undefined}>{label}</Link>
        ))}
      </nav>
      {!w.unlocked && (
        <section className="signin-box" aria-label="Read only">
          <span>You are looking at the settings read only. Sign in to change them.</span>
          <button type="button" className="btn2 btn-lg" onClick={session.showForm}>Sign in</button>
        </section>
      )}
      <Page />
    </main>
  );
}
