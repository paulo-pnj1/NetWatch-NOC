"use client";

import type { ReactNode } from "react";
import { Shell } from "@/components/Shell";
import { AuthProvider } from "@/lib/auth";
import { LiveProvider } from "@/lib/live";
import { SourceProvider } from "@/lib/source";

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <AuthProvider>
      <LiveProvider>
        <SourceProvider>
          <Shell>{children}</Shell>
        </SourceProvider>
      </LiveProvider>
    </AuthProvider>
  );
}
