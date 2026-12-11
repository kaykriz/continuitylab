import { Suspense, lazy, useEffect, useState } from "react";
import { api, Health } from "./api";
import { useHashRoute, navigate } from "./hooks";
import Overview from "./views/Overview";
import Runs from "./views/Runs";
import RunDetail from "./views/RunDetail";
import Fixtures from "./views/Fixtures";
import Versions from "./views/Versions";
import Scenarios from "./views/Scenarios";
import Contracts from "./views/Contracts";
import Explore from "./views/Explore";
import Settings from "./views/Settings";
import History from "./views/History";
import Matrix from "./views/Matrix";

// The quest graph pulls in @xyflow/react (React Flow) — the heaviest new
// dependency. It is lazy-loaded so the initial bundle stays lean; the chunk
// loads when the Quest graph view is first visited.
const QuestGraph = lazy(() => import("./views/QuestGraph"));

const NAV: { view: string; label: string; icon: string }[] = [
  { view: "overview", label: "Overview", icon: "◧" },
  { view: "runs", label: "Runs", icon: "▶" },
  { view: "matrix", label: "Matrix", icon: "▦" },
  { view: "history", label: "History", icon: "◷" },
  { view: "explore", label: "Explore", icon: "⚌" },
  { view: "quests", label: "Quest graph", icon: "❖" },
  { view: "fixtures", label: "Save Museum", icon: "▤" },
  { view: "scenarios", label: "Scenarios", icon: "☰" },
  { view: "contracts", label: "Contracts", icon: "✓" },
  { view: "versions", label: "Versions", icon: "⌥" },
  { view: "settings", label: "Settings", icon: "⚙" },
];

export default function App() {
  const route = useHashRoute();
  const [health, setHealth] = useState<Health | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);

  useEffect(() => {
    api
      .health()
      .then(setHealth)
      .catch((e) => setHealthError(e instanceof Error ? e.message : String(e)));
  }, []);

  let content;
  switch (route.view) {
    case "overview":
      content = <Overview />;
      break;
    case "runs":
      content = route.param ? <RunDetail runId={route.param} /> : <Runs />;
      break;
    case "matrix":
      content = <Matrix />;
      break;
    case "history":
      content = <History />;
      break;
    case "explore":
      content = <Explore />;
      break;
    case "quests":
      content = (
        <Suspense fallback={<div className="muted">Loading quest graph…</div>}>
          <QuestGraph />
        </Suspense>
      );
      break;
    case "fixtures":
      content = <Fixtures />;
      break;
    case "scenarios":
      content = <Scenarios />;
      break;
    case "contracts":
      content = <Contracts />;
      break;
    case "versions":
      content = <Versions />;
      break;
    case "settings":
      content = <Settings />;
      break;
    default:
      content = <div className="empty muted">Unknown view: {route.view}</div>;
  }

  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="brand" onClick={() => navigate("/overview")}>
          <span className="brand-mark">CL</span>
          <div>
            <div className="brand-name">ContinuityLab</div>
            <div className="brand-sub muted">compatibility lab</div>
          </div>
        </div>
        <nav>
          {NAV.map((item) => (
            <a
              key={item.view}
              href={`#/${item.view}`}
              className={route.view === item.view ? "nav-item active" : "nav-item"}
            >
              <span className="nav-icon">{item.icon}</span>
              {item.label}
            </a>
          ))}
        </nav>
        <div className="sidebar-foot muted">
          {health ? (
            <span title={`tool ${health.tool_version}`}>
              ● {health.project_id}
            </span>
          ) : healthError ? (
            <span className="red" title={healthError}>
              ● offline
            </span>
          ) : (
            <span>● …</span>
          )}
        </div>
      </aside>
      <main className="content">{content}</main>
    </div>
  );
}