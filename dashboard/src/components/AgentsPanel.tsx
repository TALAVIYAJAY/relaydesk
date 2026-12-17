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
  const [editingId, setEditingId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [allInboxes, setAllInboxes] = useState(false);
  const [selectedInboxes, setSelectedInboxes] = useState<string[]>([]);
  const [maxOpen, setMaxOpen] = useState(5);
  const [error, setError] = useState("");
  const [expandedId, setExpandedId] = useState<string | null>(null);

  function resetForm() {
    setEditingId(null);
    setName("");
    setEmail("");
    setPassword("");
    setAllInboxes(false);
    setSelectedInboxes([]);
    setMaxOpen(5);
    setError("");
  }

  function startEdit(ag: User) {
    setEditingId(ag.id);
    setName(ag.name);
    setEmail(ag.email);
    setPassword("");
    setAllInboxes(ag.all_inboxes);
    setSelectedInboxes(ag.inbox_ids || []);
    setMaxOpen(ag.max_open_chats);
    setError("");
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      if (editingId) {
        const payload: Record<string, unknown> = {
          name,
          all_inboxes: allInboxes,
          inbox_ids: allInboxes ? [] : selectedInboxes,
          max_open_chats: maxOpen,
        };
        if (password.trim()) payload.password = password;
        await agentApi.update(editingId, payload);
      } else {
        await agentApi.create({
          name,
          email,
          password,
          all_inboxes: allInboxes,
          inbox_ids: allInboxes ? [] : selectedInboxes,
          max_open_chats: maxOpen,
        });
      }
      resetForm();
      onRefresh();
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setError(msg || "Failed to save agent");
    }
  }

  function toggleInbox(id: string) {
    setSelectedInboxes((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <form onSubmit={handleSubmit} className="bg-white border border-slate-200 rounded-lg p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold text-lg">{editingId ? "Edit Team Member" : "Add Team Member"}</h2>
          {editingId && (
            <button type="button" onClick={resetForm} className="text-sm text-slate-500 hover:underline">
              Cancel Edit
            </button>
          )}
        </div>
        {error && <p className="text-sm text-red-600 bg-red-50 px-3 py-2 rounded">{error}</p>}

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Full Name</label>
            <input
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Priya Sharma"
              className="w-full border border-slate-300 rounded px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Email</label>
            <input
              required
              disabled={Boolean(editingId)}
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="priya@company.com"
              className="w-full border border-slate-300 rounded px-3 py-1.5 text-sm disabled:bg-slate-100"
            />
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">
              {editingId ? "New Password (optional)" : "Password (min 8 chars)"}
            </label>
            <input
              required={!editingId}
              minLength={8}
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full border border-slate-300 rounded px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Max Simultaneous Chats</label>
            <input
              type="number"
              min={1}
              max={1000}
              value={maxOpen}
              onChange={(e) => setMaxOpen(Number(e.target.value))}
              className="w-full border border-slate-300 rounded px-3 py-1.5 text-sm"
            />
          </div>
        </div>

        <div className="space-y-2">
          <span className="block text-xs font-medium text-slate-600">Which websites can they access?</span>
          <div className="flex gap-4 text-sm">
            <label className="flex items-center gap-1.5">
              <input type="radio" checked={allInboxes} onChange={() => setAllInboxes(true)} />
              All Websites
            </label>
            <label className="flex items-center gap-1.5">
              <input type="radio" checked={!allInboxes} onChange={() => setAllInboxes(false)} />
              Selected Websites Only
            </label>
          </div>
          {!allInboxes && (
            <div className="flex flex-wrap gap-3 pt-1">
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
          )}
        </div>

        <button
          type="submit"
          className="bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded text-sm font-medium"
        >
          {editingId ? "Save Changes" : "Create Agent"}
        </button>
      </form>

      <div className="space-y-3">
        {agents.map((ag) => {
          const accessNames = ag.all_inboxes
            ? "All Websites"
            : inboxes
                .filter((ib) => ag.inbox_ids.includes(ib.id))
                .map((ib) => ib.name)
                .join(", ") || "None";

          return (
            <div key={ag.id} className="bg-white border border-slate-200 rounded-lg p-4 space-y-2.5">
              <div className="flex items-center justify-between">
                <div>
                  <div className="font-semibold flex items-center gap-2">
                    {ag.name}
                    <span className="text-xs font-normal px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 capitalize">
                      {ag.status}
                    </span>
                    {!ag.is_active && (
                      <span className="text-xs font-normal px-2 py-0.5 rounded-full bg-red-100 text-red-700">
                        Deactivated
                      </span>
                    )}
                  </div>
                  <div className="text-xs text-slate-500 mt-0.5">
                    {ag.email} · Max chats: {ag.max_open_chats} ·{" "}
                    {ag.all_inboxes ? "All websites" : `${ag.inbox_ids.length} website(s)`}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setExpandedId(expandedId === ag.id ? null : ag.id)}
                    className="text-xs text-slate-600 hover:text-slate-900 font-medium px-1.5"
                  >
                    {expandedId === ag.id ? "▾ Details" : "▸ Details"}
                  </button>
                  <button
                    onClick={() => startEdit(ag)}
                    className="text-xs border border-slate-300 px-2.5 py-1 rounded hover:bg-slate-50"
                  >
                    Edit
                  </button>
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

              {expandedId === ag.id && (
                <div className="bg-slate-50 border border-slate-200 rounded p-3 text-xs space-y-1 text-slate-700">
                  <div>
                    <span className="font-semibold">Account Status:</span>{" "}
                    {ag.is_active ? "Active" : "Deactivated"} ·{" "}
                    <span className="capitalize">{ag.status}</span>
                  </div>
                  <div>
                    <span className="font-semibold">Max Simultaneous Chats:</span> {ag.max_open_chats}
                  </div>
                  <div>
                    <span className="font-semibold">Website Access:</span> {accessNames}
                  </div>
                </div>
              )}
            </div>
          );
        })}
        {agents.length === 0 && (
          <div className="bg-white border border-slate-200 rounded-lg p-6 text-center text-sm text-slate-400">
            No agents yet. Add your first team member on the left.
          </div>
        )}
      </div>
    </div>
  );
}
