"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { api, ApiError } from "@/lib/api";
import { Button, ErrorNote, inputClass, labelClass } from "@/components/ui";

export default function LoginPage() {
  const router = useRouter();
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(undefined);
    try {
      await api("/auth/login", { method: "POST", body: { username: form.get("username"), password: form.get("password") } });
      router.replace("/");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Sign in failed");
      setBusy(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center p-4">
      <form onSubmit={submit} className="w-full max-w-sm rounded border border-slate-800 bg-slate-900 p-6">
        <h1 className="text-xl font-semibold">NetWatch NOC</h1>
        <p className="mb-5 text-xs text-slate-500">Monitor. Detect. Respond.</p>
        <ErrorNote message={error} />
        <label className={labelClass} htmlFor="username">User name</label>
        <input id="username" name="username" className={`${inputClass} mb-3`} autoComplete="username" autoFocus required />
        <label className={labelClass} htmlFor="password">Password</label>
        <input id="password" name="password" type="password" className={`${inputClass} mb-4`} autoComplete="current-password" required />
        <Button variant="primary" type="submit" disabled={busy} className="w-full py-2">{busy ? "Signing in…" : "Sign in"}</Button>
      </form>
    </main>
  );
}
