"use client";
import { useState } from "react";
import { inboxApi } from "@/lib/api";
import type { Inbox, PreChatField } from "@/types";

interface Props {
  inboxes: Inbox[];
  onRefresh: () => void;
}

const DEFAULT_FIELDS: PreChatField[] = [
  { id: "name", label: "Name", type: "text", required: true, options: [] },
  { id: "email", label: "Email", type: "email", required: true, options: [] },
];

export default function InboxesPanel({ inboxes, onRefresh }: Props) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [websiteUrl, setWebsiteUrl] = useState("http://localhost:8080");
  const [allowedOrigins, setAllowedOrigins] = useState("http://localhost:8080, http://localhost");
  const [originsEdited, setOriginsEdited] = useState(false);
  const [greeting, setGreeting] = useState("Hi! How can we help you today?");
  const [themeColor, setThemeColor] = useState("#2563eb");
  const [autoAssign, setAutoAssign] = useState(true);
  const [isEnabled, setIsEnabled] = useState(true);
  const [prechatEnabled, setPrechatEnabled] = useState(true);
  const [fields, setFields] = useState<PreChatField[]>(DEFAULT_FIELDS);
  const [error, setError] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);

  function resetForm() {
    setEditingId(null);
    setName("");
    setWebsiteUrl("http://localhost:8080");
    setAllowedOrigins("http://localhost:8080, http://localhost");
    setOriginsEdited(false);
    setGreeting("Hi! How can we help you today?");
    setThemeColor("#2563eb");
    setAutoAssign(true);
    setIsEnabled(true);
    setPrechatEnabled(true);
    setFields(DEFAULT_FIELDS);
    setError("");
  }

  function startEdit(inbox: Inbox) {
    setEditingId(inbox.id);
    setName(inbox.name);
    setWebsiteUrl(inbox.website_url);
    setAllowedOrigins(inbox.allowed_origins.join(", "));
    setGreeting(inbox.greeting_message);
    setThemeColor(inbox.theme_color);
    setAutoAssign(inbox.auto_assign);
    setIsEnabled(inbox.is_enabled);
    setPrechatEnabled(inbox.prechat_enabled);
    setFields(inbox.prechat_fields.length ? inbox.prechat_fields : []);
    setError("");
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    const origins = allowedOrigins
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const payload = {
      name,
      website_url: websiteUrl,
      allowed_origins: origins,
      greeting_message: greeting,
      theme_color: themeColor,
      auto_assign: autoAssign,
      is_enabled: isEnabled,
      prechat_enabled: prechatEnabled,
      prechat_fields: fields,
    };
    try {
      if (editingId) {
        await inboxApi.update(editingId, payload);
      } else {
        await inboxApi.create(payload);
      }
      resetForm();
      onRefresh();
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setError(msg || "Failed to save inbox");
    }
  }

  function addField() {
    setFields([
      ...fields,
      { id: `field_${Date.now()}`, label: "New Field", type: "text", required: false, options: [] },
    ]);
  }

  function moveField(idx: number, dir: -1 | 1) {
    const target = idx + dir;
    if (target < 0 || target >= fields.length) return;
    const copy = [...fields];
    [copy[idx], copy[target]] = [copy[target], copy[idx]];
    setFields(copy);
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <form onSubmit={handleSave} className="bg-white border border-slate-200 rounded-lg p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold text-lg">{editingId ? "Edit Inbox" : "Create Inbox"}</h2>
          {editingId && (
            <button type="button" onClick={resetForm} className="text-sm text-slate-500 hover:underline">
              Cancel Edit
            </button>
          )}
        </div>

        {error && <p className="text-sm text-red-600">{error}</p>}

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Inbox Name</label>
            <input
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Acme Support"
              className="w-full border border-slate-300 rounded px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Website URL</label>
            <input
              required
              value={websiteUrl}
              onChange={(e) => {
                const val = e.target.value;
                setWebsiteUrl(val);
                if (!originsEdited) {
                  try {
                    const origin = new URL(val).origin;
                    setAllowedOrigins(`${origin}, http://localhost`);
                  } catch {
                    // ignore partial URL while typing
                  }
                }
              }}
              className="w-full border border-slate-300 rounded px-3 py-1.5 text-sm"
            />
          </div>
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-600 mb-1">
            Allowed Website Origins <span className="text-slate-400 font-normal">(auto-filled from Website URL)</span>
          </label>
          <input
            required
            value={allowedOrigins}
            onChange={(e) => {
              setOriginsEdited(true);
              setAllowedOrigins(e.target.value);
            }}
            className="w-full border border-slate-300 rounded px-3 py-1.5 text-sm"
          />
        </div>

        <div className="grid grid-cols-3 gap-3">
          <div className="col-span-2">
            <label className="block text-xs font-medium text-slate-600 mb-1">Greeting Message</label>
            <input
              required
              value={greeting}
              onChange={(e) => setGreeting(e.target.value)}
              className="w-full border border-slate-300 rounded px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">Theme Color</label>
            <input
              type="color"
              value={themeColor}
              onChange={(e) => setThemeColor(e.target.value)}
              className="w-full h-9 border border-slate-300 rounded p-0.5"
            />
          </div>
        </div>

        <div className="flex flex-wrap gap-5 text-sm">
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={isEnabled} onChange={(e) => setIsEnabled(e.target.checked)} />
            Enabled
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={autoAssign} onChange={(e) => setAutoAssign(e.target.checked)} />
            Auto-assign (Round Robin)
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={prechatEnabled}
              onChange={(e) => setPrechatEnabled(e.target.checked)}
            />
            Pre-chat Form Enabled
          </label>
        </div>

        {prechatEnabled && (
          <div className="border-t border-slate-200 pt-3 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold">Pre-Chat Form Fields</span>
              <button
                type="button"
                onClick={addField}
                className="text-xs bg-slate-100 hover:bg-slate-200 px-2.5 py-1 rounded font-medium"
              >
                + Add Field
              </button>
            </div>
            {fields.map((f, idx) => (
              <div key={f.id} className="border border-slate-200 rounded p-2.5 space-y-2 bg-slate-50">
                <div className="grid grid-cols-12 gap-2 items-center">
                  <input
                    value={f.label}
                    onChange={(e) => {
                      const copy = [...fields];
                      copy[idx] = { ...f, label: e.target.value };
                      setFields(copy);
                    }}
                    placeholder="Label"
                    className="col-span-4 border border-slate-300 rounded px-2 py-1 text-xs bg-white"
                  />
                  <select
                    value={f.type}
                    onChange={(e) => {
                      const copy = [...fields];
                      copy[idx] = { ...f, type: e.target.value as PreChatField["type"] };
                      setFields(copy);
                    }}
                    className="col-span-3 border border-slate-300 rounded px-2 py-1 text-xs bg-white"
                  >
                    <option value="text">Text</option>
                    <option value="email">Email</option>
                    <option value="phone">Phone</option>
                    <option value="dropdown">Dropdown</option>
                    <option value="textarea">Textarea</option>
                  </select>
                  <label className="col-span-2 flex items-center gap-1 text-xs">
                    <input
                      type="checkbox"
                      checked={f.required}
                      onChange={(e) => {
                        const copy = [...fields];
                        copy[idx] = { ...f, required: e.target.checked };
                        setFields(copy);
                      }}
                    />
                    Required
                  </label>
                  <div className="col-span-3 flex justify-end gap-1">
                    <button
                      type="button"
                      onClick={() => moveField(idx, -1)}
                      className="px-1.5 py-0.5 text-xs border rounded bg-white"
                    >
                      ↑
                    </button>
                    <button
                      type="button"
                      onClick={() => moveField(idx, 1)}
                      className="px-1.5 py-0.5 text-xs border rounded bg-white"
                    >
                      ↓
                    </button>
                    <button
                      type="button"
                      onClick={() => setFields(fields.filter((_, i) => i !== idx))}
                      className="px-1.5 py-0.5 text-xs border rounded text-red-600 bg-white"
                    >
                      ×
                    </button>
                  </div>
                </div>
                {f.type === "dropdown" && (
                  <input
                    value={f.options.join(", ")}
                    onChange={(e) => {
                      const copy = [...fields];
                      copy[idx] = {
                        ...f,
                        options: e.target.value
                          .split(",")
                          .map((s) => s.trim())
                          .filter(Boolean),
                      };
                      setFields(copy);
                    }}
                    placeholder="Dropdown options (comma-separated)"
                    className="w-full border border-slate-300 rounded px-2 py-1 text-xs bg-white"
                  />
                )}
              </div>
            ))}
          </div>
        )}

        <button
          type="submit"
          className="bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded text-sm font-medium"
        >
          {editingId ? "Update Inbox" : "Create Inbox"}
        </button>
      </form>

      <div className="space-y-4">
        {inboxes.map((inbox) => (
          <div key={inbox.id} className="bg-white border border-slate-200 rounded-lg p-4 space-y-2">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="font-semibold">{inbox.name}</h3>
                <p className="text-xs text-slate-500">
                  {inbox.website_url} · Origins: {inbox.allowed_origins.join(", ")}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <span
                  className={`text-xs px-2 py-0.5 rounded-full ${
                    inbox.is_enabled ? "bg-green-100 text-green-700" : "bg-slate-200 text-slate-600"
                  }`}
                >
                  {inbox.is_enabled ? "Enabled" : "Disabled"}
                </span>
                <button
                  onClick={() => startEdit(inbox)}
                  className="text-xs border border-slate-300 px-2.5 py-1 rounded hover:bg-slate-50"
                >
                  Edit
                </button>
                <button
                  onClick={async () => {
                    await inboxApi.update(inbox.id, { is_enabled: !inbox.is_enabled });
                    onRefresh();
                  }}
                  className="text-xs border border-slate-300 px-2.5 py-1 rounded hover:bg-slate-50"
                >
                  {inbox.is_enabled ? "Disable" : "Enable"}
                </button>
              </div>
            </div>

            <div className="bg-slate-900 text-slate-100 p-2.5 rounded text-xs font-mono overflow-x-auto">
              {inbox.snippet}
            </div>
            <div className="flex items-center gap-3 text-xs">
              <button
                onClick={() => {
                  navigator.clipboard.writeText(inbox.snippet);
                  setCopiedId(inbox.id);
                  setTimeout(() => setCopiedId(null), 1500);
                }}
                className="text-blue-600 hover:underline font-medium"
              >
                {copiedId === inbox.id ? "Copied!" : "Copy Snippet"}
              </button>
              <a
                href={`http://localhost:8080/?key=${encodeURIComponent(inbox.widget_key)}`}
                target="_blank"
                rel="noreferrer"
                className="text-blue-600 hover:underline font-medium"
              >
                Open Demo Site with Widget ↗
              </a>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
