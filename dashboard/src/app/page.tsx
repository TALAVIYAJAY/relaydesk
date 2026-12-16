"use client";
import { useEffect, useState } from "react";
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
  const [agents, setAgents] = useState<User[]>([]);

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loginError, setLoginError] = useState("");

  async function loadDashboardData(u: User) {
    const accessible = u.role === "admin" ? await inboxApi.listAll() : await inboxApi.listAccessible();
    setInboxes(accessible);
    if (u.role === "admin") {
      setAgents(await agentApi.list());
    }
  }

  useEffect(() => {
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
    try {
      const res = await authApi.login(email, password);
      localStorage.setItem("rd_token", res.access_token);
      setToken(res.access_token);
      setUser(res.user);
      await loadDashboardData(res.user);
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setLoginError(msg || "Login failed");
    }
  }

  if (!user || !token) {
    return (
      <div className="min-h-screen flex items-center justify-center p-4">
        <form onSubmit={handleLogin} className="w-full max-w-sm bg-white border border-slate-200 rounded-xl p-6 space-y-4 shadow-sm">
          <h1 className="text-xl font-bold">RelayDesk Sign In</h1>
          {loginError && <p className="text-sm text-red-600">{loginError}</p>}
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Email</label>
            <input
              required
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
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
            className="w-full bg-blue-600 hover:bg-blue-700 text-white py-2 rounded font-medium text-sm"
          >
            Sign In
          </button>
        </form>
      </div>
    );
  }

  return (
    <div className="min-h-screen flex flex-col">
      <header className="bg-white border-b border-slate-200 px-6 py-3 flex items-center justify-between">
        <div className="flex items-center gap-6">
          <span className="font-bold text-lg text-blue-600">RelayDesk</span>
          <nav className="flex gap-2 text-sm">
            <button
              onClick={() => setTab("inbox")}
              className={`px-3 py-1.5 rounded font-medium ${tab === "inbox" ? "bg-blue-50 text-blue-700" : "text-slate-600"}`}
            >
              Conversations
            </button>
            {user.role === "admin" && (
              <>
                <button
                  onClick={() => setTab("inboxes")}
                  className={`px-3 py-1.5 rounded font-medium ${tab === "inboxes" ? "bg-blue-50 text-blue-700" : "text-slate-600"}`}
                >
                  Inboxes & Widget
                </button>
                <button
                  onClick={() => setTab("agents")}
                  className={`px-3 py-1.5 rounded font-medium ${tab === "agents" ? "bg-blue-50 text-blue-700" : "text-slate-600"}`}
                >
                  Agents
                </button>
              </>
            )}
          </nav>
        </div>

        <div className="flex items-center gap-4 text-sm">
          <select
            value={user.status}
            onChange={async (e) => {
              const updated = await agentApi.setMyStatus(e.target.value as User["status"]);
              setUser(updated);
            }}
            className="border border-slate-300 rounded px-2 py-1 text-xs font-medium"
          >
            <option value="online">🟢 Online</option>
            <option value="busy">🟡 Busy</option>
            <option value="offline">⚫ Offline</option>
          </select>
          <span className="text-xs text-slate-600">
            {user.name} ({user.role})
          </span>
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
