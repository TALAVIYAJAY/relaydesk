"use client";
import { useState } from "react";
import { agentApi } from "@/lib/api";
import type { Inbox, User } from "@/types";

interface Props {
  agents: User[];
  inboxes: Inbox[];
  onRefresh: () => void;
}

export default function AgentsPanel({ agents, inboxes, onRefresh }: Props) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [allInboxes, setAllInboxes] = useState(false);
  const [selectedInboxes, setSelectedInboxes] = useState<string[]>([]);
  const [maxOpen, setMaxOpen] = useState(5);
  const [error, setError] = useState("");

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await agentApi.create({
        name,
        email,
        password,
        all_inboxes: allInboxes,
        inbox_ids: allInboxes ? [] : selectedInboxes,
        max_open_chats: maxOpen,
      });
      setName("");
      setEmail("");
      setPassword("");
      setAllInboxes(false);
      setSelectedInboxes([]);
      setMaxOpen(5);
      onRefresh();
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setError(msg || "Failed to create agent");
    }
  }

  function toggleInbox(id: string) {
    setSelectedInboxes((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <form onSubmit={handleCreate} className="bg-white border border-slate-200 rounded-lg p-5 space-y-4">
        <h2 className="font-semibold text-lg">Add Agent</h2>
        {error && <p className="text-sm text-red-600">{error}</p>}

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Name</label>
            <input
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full border border-slate-300 rounded px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Email</label>
            <input
              required
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full border border-slate-300 rounded px-3 py-1.5 text-sm"
            />
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Password (min 8 chars)</label>
            <input
              required
              minLength={8}
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full border border-slate-300 rounded px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Max Open Chats</label>
            <input
              type="number"
              min={1}
              max={100}
              value={maxOpen}
              onChange={(e) => setMaxOpen(Number(e.target.value))}
              className="w-full border border-slate-300 rounded px-3 py-1.5 text-sm"
            />
          </div>
        </div>

        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={allInboxes} onChange={(e) => setAllInboxes(e.target.checked)} />
          Grant access to all inboxes
        </label>

        {!allInboxes && (
          <div className="space-y-1">
            <span className="text-xs font-medium text-slate-600">Select Inboxes</span>
            <div className="flex flex-wrap gap-3">
              {inboxes.map((ib) => (
                <label key={ib.id} className="flex items-center gap-1.5 text-sm">
                  <input
                    type="checkbox"
                    checked={selectedInboxes.includes(ib.id)}
                    onChange={() => toggleInbox(ib.id)}
                  />
                  {ib.name}
                </label>
              ))}
            </div>
          </div>
        )}

        <button
          type="submit"
          className="bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded text-sm font-medium"
        >
          Create Agent
        </button>
      </form>

      <div className="space-y-3">
        {agents.map((ag) => (
          <div
            key={ag.id}
            className="bg-white border border-slate-200 rounded-lg p-4 flex items-center justify-between"
          >
            <div>
              <div className="font-semibold">
                {ag.name}{" "}
                <span className="text-xs font-normal text-slate-500">({ag.status})</span>
              </div>
              <div className="text-xs text-slate-500">
                {ag.email} · Max chats: {ag.max_open_chats} ·{" "}
                {ag.all_inboxes ? "All inboxes" : `${ag.inbox_ids.length} inbox(es)`}
              </div>
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={async () => {
                  await agentApi.update(ag.id, { is_active: !ag.is_active });
                  onRefresh();
                }}
                className="text-xs border border-slate-300 px-2.5 py-1 rounded hover:bg-slate-50"
              >
                {ag.is_active ? "Deactivate" : "Activate"}
              </button>
              <button
                onClick={async () => {
                  await agentApi.remove(ag.id);
                  onRefresh();
                }}
                className="text-xs border border-red-200 text-red-600 px-2.5 py-1 rounded hover:bg-red-50"
              >
                Delete
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
