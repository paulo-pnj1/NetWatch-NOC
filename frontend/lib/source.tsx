"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import type { DataSource } from "./types";

export type SourceFilter = "all" | DataSource;
const Ctx = createContext<{ source: SourceFilter; setSource: (s: SourceFilter) => void }>({
  source: "all",
  setSource: () => undefined,
});
const KEY = "netwatch.source";

export function SourceProvider({ children }: { children: ReactNode }) {
  const [source, setSourceState] = useState<SourceFilter>("all");
  useEffect(() => {
    try {
      const saved = localStorage.getItem(KEY);
      if (saved === "real" || saved === "simulated" || saved === "all") setSourceState(saved);
    } catch { /* storage unavailable */ }
  }, []);
  const setSource = (value: SourceFilter) => {
    setSourceState(value);
    try { localStorage.setItem(KEY, value); } catch { /* ignore */ }
  };
  return <Ctx.Provider value={{ source, setSource }}>{children}</Ctx.Provider>;
}

export const useSource = () => useContext(Ctx);
/** Value for the `data_source` query parameter. */
export const sourceParam = (s: SourceFilter) => (s === "all" ? undefined : s);
