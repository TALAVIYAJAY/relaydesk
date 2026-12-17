"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import AgentsPanel from "@/components/AgentsPanel";
import ConversationsPanel from "@/components/ConversationsPanel";
import InboxesPanel from "@/components/InboxesPanel";
import { agentApi, authApi, inboxApi } from "@/lib/api";
import type { Inbox, User } from "@/types";

export default function HomePage() {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [tab, setTab] = useState<"inbox" | "inboxes" | "agents">("inbox");
  const [inboxes, setInboxes] = useState<Inbox[]>([]);

  function switchTab(next: "inbox" | "inboxes" | "agents") {
    setTab(next);
    if (typeof window !== "undefined") {
      const url = new URL(window.location.href);
      if (next === "inbox") url.searchParams.delete("tab");
      else url.searchParams.set("tab", next);
      window.history.replaceState({}, "", url.toString());
    }
  }
  const [agents, setAgents] = useState<User[]>([]);

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [signingIn, setSigningIn] = useState(false);
  const [loginError, setLoginError] = useState("");

  async function loadDashboardData(u: User) {
    const accessible = u.role === "admin" ? await inboxApi.listAll() : await inboxApi.listAccessible();
    setInboxes(accessible);
    if (u.role === "admin") {
      setAgents(await agentApi.list());
    }
  }

  useEffect(() => {
    const t = new URLSearchParams(window.location.search).get("tab");
    if (t === "inboxes" || t === "agents" || t === "inbox") {
      setTab(t);
    }
    const saved = localStorage.getItem("rd_token");
    if (saved) {
      setToken(saved);
      authApi
        .me()
        .then((u) => {
          setUser(u);
          return loadDashboardData(u);
        })
        .catch(() => {
          localStorage.removeItem("rd_token");
          setToken(null);
        });
    }
  }, []);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    setLoginError("");
    setSigningIn(true);
    try {
      const res = await authApi.login(email, password);
      localStorage.setItem("rd_token", res.access_token);
      setToken(res.access_token);
      setUser(res.user);
      await loadDashboardData(res.user);
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setLoginError(msg || "Invalid email or password");
    } finally {
      setSigningIn(false);
    }
  }

  if (!user || !token) {
    return (
      <div className="min-h-screen flex items-center justify-center p-4">
        <form
          onSubmit={handleLogin}
          className="w-full max-w-sm bg-white border border-slate-200 rounded-xl p-6 space-y-4 shadow-sm"
        >
          <div>
            <h1 className="text-xl font-bold text-slate-900">RelayDesk Support</h1>
            <p className="text-xs text-slate-500 mt-0.5">Sign in to manage chats and websites</p>
          </div>
          {loginError && <p className="text-sm text-red-600 bg-red-50 px-3 py-2 rounded">{loginError}</p>}
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Email</label>
            <input
              required
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@company.com"
              className="w-full border border-slate-300 rounded px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Password</label>
            <input
              required
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full border border-slate-300 rounded px-3 py-2 text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={signingIn}
            className="w-full bg-blue-600 hover:bg-blue-700 disabled:opacity-60 text-white py-2 rounded font-medium text-sm"
          >
            {signingIn ? "Signing in..." : "Sign In"}
          </button>
        </form>
      </div>
    );
  }

  return (
    <div className="min-h-screen flex flex-col">
      <header className="bg-white border-b border-slate-200 px-6 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-6">
          <span className="font-bold text-lg text-blue-600">RelayDesk</span>
          <nav className="flex gap-2 text-sm">
            <button
              onClick={() => switchTab("inbox")}
              className={`px-3 py-1.5 rounded font-medium ${tab === "inbox" ? "bg-blue-50 text-blue-700" : "text-slate-600 hover:bg-slate-50"}`}
            >
              Chats
            </button>
            {user.role === "admin" && (
              <>
                <button
                  onClick={() => switchTab("inboxes")}
                  className={`px-3 py-1.5 rounded font-medium ${tab === "inboxes" ? "bg-blue-50 text-blue-700" : "text-slate-600 hover:bg-slate-50"}`}
                >
                  Inboxes & Widget
                </button>
                <button
                  onClick={() => switchTab("agents")}
                  className={`px-3 py-1.5 rounded font-medium ${tab === "agents" ? "bg-blue-50 text-blue-700" : "text-slate-600 hover:bg-slate-50"}`}
                >
                  Agents
                </button>
              </>
            )}
          </nav>
        </div>

        <div className="flex items-center gap-4 text-sm">
          <div className="flex items-center gap-1.5 bg-slate-100 p-1 rounded-lg">
            {(
              [
                { val: "online", label: "🟢 Online" },
                { val: "busy", label: "🟡 Busy" },
                { val: "offline", label: "⚫ Offline" },
              ] as const
            ).map((opt) => (
              <button
                key={opt.val}
                onClick={async () => {
                  const updated = await agentApi.setMyStatus(opt.val);
                  setUser(updated);
                }}
                className={`px-2.5 py-1 rounded text-xs font-medium transition ${
                  user.status === opt.val ? "bg-white shadow-sm text-slate-900" : "text-slate-500 hover:text-slate-800"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <span className="text-xs text-slate-600">
            {user.name} <span className="text-slate-400">({user.role})</span>
          </span>
          <Link href="/architecture" className="text-xs text-blue-600 hover:underline font-medium">
            Architecture
          </Link>
          <button
            onClick={() => {
              localStorage.removeItem("rd_token");
              setToken(null);
              setUser(null);
            }}
            className="text-xs text-red-600 hover:underline"
          >
            Logout
          </button>
        </div>
      </header>

      <main className="flex-1 p-6 max-w-7xl w-full mx-auto">
        {tab === "inbox" && <ConversationsPanel user={user} inboxes={inboxes} token={token} />}
        {tab === "inboxes" && user.role === "admin" && (
          <InboxesPanel inboxes={inboxes} onRefresh={() => loadDashboardData(user)} />
        )}
        {tab === "agents" && user.role === "admin" && (
          <AgentsPanel agents={agents} inboxes={inboxes} onRefresh={() => loadDashboardData(user)} />
        )}
      </main>
    </div>
  );
}
