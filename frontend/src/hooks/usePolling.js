import { useCallback, useEffect, useRef, useState } from "react";

/** Calls `load()` now and every `ms` while the tab is visible. Returns { data, error, loading, refresh, serverOffset }.
 *  `serverOffset` = server clock - browser clock (ms), taken from `data.server_now` when present. */
export default function usePolling(load, ms = 10000) {
  const [state, setState] = useState({ data: null, error: null, loading: true, serverOffset: 0 });
  const loadRef = useRef(load);
  loadRef.current = load;
  const alive = useRef(false);

  const refresh = useCallback(async () => {
    try {
      const data = await loadRef.current();
      if (alive.current) setState({ data, error: null, loading: false, serverOffset: data?.server_now ? Date.parse(data.server_now) - Date.now() : 0 });
      return data;
    } catch (error) {
      if (alive.current) setState((s) => ({ ...s, error, loading: false }));
      return null;
    }
  }, []);

  useEffect(() => {
    alive.current = true;
    let timer = null;
    let busy = false;
    const tick = async () => {
      if (!alive.current || document.visibilityState !== "visible" || busy) return;
      busy = true;
      await refresh();
      busy = false;
      if (alive.current && document.visibilityState === "visible") timer = setTimeout(tick, ms);
    };
    const onVisible = () => { clearTimeout(timer); if (document.visibilityState === "visible") void tick(); };
    void tick();
    document.addEventListener("visibilitychange", onVisible);
    return () => { alive.current = false; clearTimeout(timer); document.removeEventListener("visibilitychange", onVisible); };
  }, [ms, refresh]);

  return { ...state, refresh };
}
