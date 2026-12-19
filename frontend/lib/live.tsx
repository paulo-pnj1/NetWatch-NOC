"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";

type Live = { tick: number; connected: boolean };
const LiveContext = createContext<Live>({ tick: 0, connected: false });

/** Opens the WebSocket and bumps `tick` (debounced) whenever the backend reports a change. */
export function LiveProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<Live>({ tick: 0, connected: false });

  useEffect(() => {
    let socket: WebSocket | null = null;
    let retry: ReturnType<typeof setTimeout>;
    let debounce: ReturnType<typeof setTimeout> | undefined;
    let closed = false;
    let delay = 1000;

    function connect() {
      const base =
        process.env.NEXT_PUBLIC_WS_URL ??
        `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/events`;
      socket = new WebSocket(base);
      socket.onopen = () => {
        delay = 1000;
        setState((s) => ({ ...s, connected: true, tick: s.tick + 1 }));
      };
      socket.onmessage = () => {
        clearTimeout(debounce);
        debounce = setTimeout(() => setState((s) => ({ ...s, tick: s.tick + 1 })), 400);
      };
      socket.onclose = () => {
        setState((s) => ({ ...s, connected: false }));
        if (!closed) {
          retry = setTimeout(connect, delay);
          delay = Math.min(delay * 2, 15000);
        }
      };
    }
    connect();
    return () => {
      closed = true;
      clearTimeout(retry);
      clearTimeout(debounce);
      socket?.close();
    };
  }, []);

  return <LiveContext.Provider value={state}>{children}</LiveContext.Provider>;
}

export const useLive = () => useContext(LiveContext);

type QueryState<T> = { data?: T; error?: string; loading: boolean };

/** Loads data, and reloads it on live events, on a timer (faster when the socket is down), and on demand. */
export function useQuery<T>(fetcher: () => Promise<T>, deps: unknown[]) {
  const { tick, connected } = useLive();
  const [state, setState] = useState<QueryState<T>>({ loading: true });
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;
  const generation = useRef(0);

  const reload = useCallback(async () => {
    const mine = ++generation.current;
    try {
      const data = await fetcherRef.current();
      if (mine === generation.current) setState({ data, loading: false });
    } catch (error) {
      if (mine === generation.current)
        setState((s) => ({ data: s.data, error: error instanceof Error ? error.message : "Error", loading: false }));
    }
  }, []);

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { void reload(); }, [reload, tick, ...deps]);
  useEffect(() => {
    const id = setInterval(() => void reload(), connected ? 30000 : 5000);
    return () => clearInterval(id);
  }, [reload, connected]);

  return { ...state, reload };
}
