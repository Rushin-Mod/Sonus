import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api } from "./lib/api";
import { resolveRange } from "./lib/range";
import { useAsync } from "./lib/hooks";
import { Logo } from "./components/ui";
import Shell from "./components/Shell";
import SignIn from "./pages/SignIn";
import Overview from "./pages/Overview";
import Top from "./pages/Top";
import Patterns from "./pages/Patterns";
import History from "./pages/History";
import Data from "./pages/Data";

export const ROUTES = [
  { path: "/", label: "Overview", icon: "overview", component: Overview },
  { path: "/top", label: "Top", icon: "top", component: Top },
  { path: "/patterns", label: "Patterns", icon: "patterns", component: Patterns },
  { path: "/history", label: "History", icon: "history", component: History },
  { path: "/data", label: "Data", icon: "data", component: Data },
];

const AppContext = createContext(null);
export const useApp = () => useContext(AppContext);

function usePath() {
  const [path, setPath] = useState(window.location.pathname);
  useEffect(() => {
    const onPop = () => setPath(window.location.pathname);
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  const navigate = useCallback((to) => {
    if (to === window.location.pathname) return;
    window.history.pushState({}, "", to);
    setPath(to);
    window.scrollTo({ top: 0 });
  }, []);
  return [path, navigate];
}

function loadSelection() {
  try {
    return JSON.parse(localStorage.getItem("sonus.range")) || { id: "12m" };
  } catch {
    return { id: "12m" };
  }
}

export default function App() {
  const [path, navigate] = usePath();
  const [selection, setSelectionState] = useState(loadSelection);
  const [dataVersion, setDataVersion] = useState(0);
  const setup = useAsync(() => api.setup(), []);
  const me = useAsync(() => api.me().catch((e) => (e.status === 401 ? null : Promise.reject(e))), []);

  const setSelection = useCallback((s) => {
    setSelectionState(s);
    localStorage.setItem("sonus.range", JSON.stringify(s));
  }, []);

  // Keep the account's time zone in step with this browser.
  useEffect(() => {
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (me.data && tz && me.data.timezone !== tz) {
      api.updateMe({ timezone: tz }).then(() => setDataVersion((v) => v + 1)).catch(() => {});
    }
  }, [me.data]);

  const authError = useMemo(() => new URLSearchParams(window.location.search).get("auth_error"), []);
  useEffect(() => {
    if (authError) window.history.replaceState({}, "", window.location.pathname);
  }, [authError]);

  const range = useMemo(() => resolveRange(selection), [selection]);
  const ctx = useMemo(
    () => ({
      user: me.data,
      reloadUser: me.reload,
      selection,
      setSelection,
      range,
      navigate,
      path,
      dataVersion,
      bumpData: () => setDataVersion((v) => v + 1),
    }),
    [me.data, me.reload, selection, setSelection, range, navigate, path, dataVersion],
  );

  if (me.loading && !me.data && !me.error) {
    return (
      <div className="splash">
        <Logo size={44} animated />
      </div>
    );
  }
  if (!me.data) {
    return <SignIn setup={setup.data} error={authError || me.error?.message} />;
  }

  const route = ROUTES.find((r) => r.path === path) || ROUTES[0];
  const Page = route.component;
  return (
    <AppContext.Provider value={ctx}>
      <Shell route={route}>
        <Page key={route.path} />
      </Shell>
    </AppContext.Provider>
  );
}
