import { useEffect, useRef, useState } from "react";
import { ROUTES, useApp } from "../App";
import { api } from "../lib/api";
import { relative } from "../lib/format";
import { useAsync, useInterval } from "../lib/hooks";
import { PRESETS, rangeLabel, todayIso } from "../lib/range";
import { Icon, Logo } from "./ui";

export default function Shell({ route, children }) {
  const { navigate, path } = useApp();
  return (
    <div className="shell">
      <aside className="sidebar">
        <a className="brand" href="/" onClick={(e) => (e.preventDefault(), navigate("/"))}>
          <Logo size={22} />
          <span>Sonus</span>
        </a>
        <nav className="nav" aria-label="Main">
          {ROUTES.map((r) => (
            <a key={r.path} href={r.path} className={`nav__item ${path === r.path ? "is-active" : ""}`} aria-current={path === r.path ? "page" : undefined} onClick={(e) => (e.preventDefault(), navigate(r.path))}>
              <Icon name={r.icon} />
              <span>{r.label}</span>
            </a>
          ))}
        </nav>
        <SyncBadge />
      </aside>
      <div className="main">
        <header className="topbar">
          <h1 className="topbar__title">{route.label}</h1>
          <div className="topbar__tools">
            {route.path !== "/data" && <RangePicker />}
            <UserMenu />
          </div>
        </header>
        <main className="content">{children}</main>
      </div>
      <nav className="tabbar" aria-label="Main">
        {ROUTES.map((r) => (
          <a key={r.path} href={r.path} className={path === r.path ? "is-active" : ""} onClick={(e) => (e.preventDefault(), navigate(r.path))}>
            <Icon name={r.icon} size={20} />
            <span>{r.label}</span>
          </a>
        ))}
      </nav>
    </div>
  );
}

function SyncBadge() {
  const { navigate, dataVersion, bumpData } = useApp();
  const status = useAsync(() => api.syncStatus(), [dataVersion]);
  const [busy, setBusy] = useState(false);
  const [, tick] = useState(0);
  useInterval(() => tick((n) => n + 1), 30_000);
  useInterval(() => status.reload(), 120_000);
  const s = status.data;
  const lastRun = s?.runs?.find((r) => r.kind === "live");
  const failing = lastRun?.status === "error";

  const syncNow = async () => {
    setBusy(true);
    try {
      await api.syncNow();
      bumpData();
    } catch {
      status.reload();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className={`syncbadge ${failing ? "is-error" : ""}`}>
      <button className="syncbadge__info" onClick={() => navigate("/data")} title="Sync details">
        <span className={`dot ${failing ? "dot--error" : s?.connected ? "dot--live" : ""}`} />
        <span>
          {!s ? "Checking sync…" : !s.connected ? "Spotify not connected" : failing ? "Sync needs attention" : `Synced ${relative(s.last_success_at)}`}
        </span>
      </button>
      <button className="iconbtn" onClick={syncNow} disabled={busy || !s?.connected} aria-label="Sync now" title="Sync now">
        <Icon name="sync" size={16} className={busy ? "spin" : ""} />
      </button>
    </div>
  );
}

function RangePicker() {
  const { selection, setSelection } = useApp();
  const [open, setOpen] = useState(false);
  const [custom, setCustom] = useState({ start: selection.start || "", end: selection.end || todayIso() });
  const ref = useRef(null);
  useClickAway(ref, () => setOpen(false));

  return (
    <div className="range" ref={ref}>
      <div className="range__presets" role="radiogroup" aria-label="Date range">
        {PRESETS.map((p) => (
          <button key={p.id} role="radio" aria-checked={selection.id === p.id} className={selection.id === p.id ? "is-active" : ""} onClick={() => setSelection({ id: p.id })}>
            {p.label}
          </button>
        ))}
        <button className={`range__custom ${selection.id === "custom" ? "is-active" : ""}`} onClick={() => setOpen((o) => !o)} aria-expanded={open}>
          <Icon name="calendar" size={15} />
          <span>{selection.id === "custom" ? rangeLabel(selection) : "Custom"}</span>
        </button>
      </div>
      <select className="range__select" value={selection.id} onChange={(e) => (e.target.value === "custom" ? setOpen(true) : setSelection({ id: e.target.value }))} aria-label="Date range">
        {PRESETS.map((p) => (
          <option key={p.id} value={p.id}>
            {p.label}
          </option>
        ))}
        <option value="custom">{selection.id === "custom" ? rangeLabel(selection) : "Custom…"}</option>
      </select>
      {open && (
        <form
          className="popover range__popover"
          onSubmit={(e) => {
            e.preventDefault();
            setSelection({ id: "custom", ...custom });
            setOpen(false);
          }}
        >
          <label>
            From
            <input type="date" value={custom.start} max={custom.end || undefined} onChange={(e) => setCustom((c) => ({ ...c, start: e.target.value }))} required />
          </label>
          <label>
            To
            <input type="date" value={custom.end} min={custom.start || undefined} onChange={(e) => setCustom((c) => ({ ...c, end: e.target.value }))} required />
          </label>
          <button className="btn btn--primary btn--sm" type="submit">
            Apply
          </button>
        </form>
      )}
    </div>
  );
}

function UserMenu() {
  const { user, navigate } = useApp();
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useClickAway(ref, () => setOpen(false));
  const signOut = async () => {
    await api.logout().catch(() => {});
    window.location.href = "/";
  };
  return (
    <div className="usermenu" ref={ref}>
      <button className="avatar" onClick={() => setOpen((o) => !o)} aria-label="Account" aria-expanded={open}>
        {user.avatar_url ? <img src={user.avatar_url} alt="" /> : <span>{(user.display_name || "?")[0].toUpperCase()}</span>}
      </button>
      {open && (
        <div className="popover usermenu__menu">
          <div className="usermenu__who">
            <strong>{user.display_name}</strong>
            <span className="muted">{user.spotify_id}</span>
          </div>
          <button onClick={() => (setOpen(false), navigate("/data"))}>Data & settings</button>
          {user.profile_url && (
            <a href={user.profile_url} target="_blank" rel="noreferrer">
              Spotify profile <Icon name="external" size={14} />
            </a>
          )}
          <button onClick={signOut}>
            Sign out <Icon name="logout" size={14} />
          </button>
        </div>
      )}
    </div>
  );
}

function useClickAway(ref, onAway) {
  useEffect(() => {
    const handler = (e) => ref.current && !ref.current.contains(e.target) && onAway();
    const esc = (e) => e.key === "Escape" && onAway();
    document.addEventListener("mousedown", handler);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", handler);
      document.removeEventListener("keydown", esc);
    };
  }, [ref, onAway]);
}
