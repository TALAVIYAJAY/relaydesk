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

const PRESET_ORIGINS = [
  { value: "http://localhost:8080", label: "Demo Store (http://localhost:8080)" },
  { value: "http://localhost", label: "Localhost (http://localhost)" },
];

export default function InboxesPanel({ inboxes, onRefresh }: Props) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [allowedOrigins, setAllowedOrigins] = useState<string[]>([]);
  const [demoFilled, setDemoFilled] = useState(false);
  const [extraDomain, setExtraDomain] = useState("");
  const [greeting, setGreeting] = useState("Hi! How can we help you today?");
  const [themeColor, setThemeColor] = useState("#2563eb");
  const [autoAssign, setAutoAssign] = useState(true);
  const [isEnabled, setIsEnabled] = useState(true);
  const [prechatEnabled, setPrechatEnabled] = useState(true);
  const [fields, setFields] = useState<PreChatField[]>(DEFAULT_FIELDS);
  const [error, setError] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  function resetForm() {
    setEditingId(null);
    setName("");
    setWebsiteUrl("");
    setAllowedOrigins([]);
    setDemoFilled(false);
    setExtraDomain("");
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
    setAllowedOrigins(inbox.allowed_origins.length ? inbox.allowed_origins : []);
    setExtraDomain("");
    setGreeting(inbox.greeting_message);
    setThemeColor(inbox.theme_color);
    setAutoAssign(inbox.auto_assign);
    setIsEnabled(inbox.is_enabled);
    setPrechatEnabled(inbox.prechat_enabled);
    setFields(inbox.prechat_fields.length ? inbox.prechat_fields : []);
    setError("");
  }

  function syncOriginFromUrl(urlStr: string) {
    try {
      const origin = new URL(urlStr).origin.toLowerCase();
      setAllowedOrigins((prev) => (prev.includes(origin) ? prev : [origin, ...prev]));
    } catch {
      // ignore partial URL while typing
    }
  }

  function addExtraDomain() {
    const raw = extraDomain.trim();
    if (!raw) return;
    let normalized = raw;
    try {
      normalized = new URL(raw.startsWith("http") ? raw : `https://${raw}`).origin.toLowerCase();
    } catch {
      normalized = raw.replace(/\/+$/, "").toLowerCase();
    }
    if (!allowedOrigins.includes(normalized)) {
      setAllowedOrigins([...allowedOrigins, normalized]);
    }
    setExtraDomain("");
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (allowedOrigins.length === 0) {
      setError("Please add at least one allowed website domain.");
      return;
    }
    const payload = {
      name,
      website_url: websiteUrl,
      allowed_origins: allowedOrigins,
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
          <h2 className="font-semibold text-lg">{editingId ? "Edit Inbox" : "Add Website Inbox"}</h2>
          {editingId && (
            <button type="button" onClick={resetForm} className="text-sm text-slate-500 hover:underline">
              Cancel Edit
            </button>
          )}
        </div>

        {error && <p className="text-sm text-red-600 bg-red-50 px-3 py-2 rounded">{error}</p>}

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
            <div className="flex items-center justify-between mb-1">
              <label className="block text-xs font-medium text-slate-600">Website URL</label>
              <button
                type="button"
                onClick={() => {
                  setWebsiteUrl("http://localhost:8080");
                  syncOriginFromUrl("http://localhost:8080");
                  setDemoFilled(true);
                  setTimeout(() => setDemoFilled(false), 2000);
                }}
                className={`text-[11px] font-medium px-2 py-0.5 rounded transition ${
                  demoFilled
                    ? "bg-green-100 text-green-700"
                    : "text-blue-600 hover:bg-blue-50"
                }`}
              >
                {demoFilled ? "✓ Demo Site Filled" : "Use Demo Site"}
              </button>
            </div>
            <input
              required
              value={websiteUrl}
              onChange={(e) => {
                setWebsiteUrl(e.target.value);
                syncOriginFromUrl(e.target.value);
              }}
              placeholder="https://yourwebsite.com"
              className="w-full border border-slate-300 rounded px-3 py-1.5 text-sm"
            />
          </div>
        </div>

        <div className="space-y-2">
          <label className="block text-xs font-medium text-slate-600">
            Allowed Website Domains
          </label>
          <div className="flex flex-wrap gap-4 text-xs">
            {PRESET_ORIGINS.map((opt) => (
              <label key={opt.value} className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={allowedOrigins.includes(opt.value)}
                  onChange={(e) => {
                    if (e.target.checked) {
                      setAllowedOrigins([...allowedOrigins, opt.value]);
                    } else {
                      setAllowedOrigins(allowedOrigins.filter((o) => o !== opt.value));
                    }
                  }}
                />
                {opt.label}
              </label>
            ))}
          </div>

          <details className="text-xs text-slate-600">
            <summary className="cursor-pointer text-slate-500 hover:text-slate-800">
              Custom domains ({allowedOrigins.length} selected)
            </summary>
            <div className="mt-2 space-y-2">
              <div className="flex flex-wrap gap-1.5">
                {allowedOrigins.map((org) => (
                  <span
                    key={org}
                    className="inline-flex items-center gap-1.5 bg-blue-50 text-blue-700 border border-blue-200 text-xs px-2.5 py-0.5 rounded-full"
                  >
                    {org}
                    <button
                      type="button"
                      onClick={() => setAllowedOrigins(allowedOrigins.filter((o) => o !== org))}
                      className="text-blue-500 hover:text-blue-800 font-bold"
                    >
                      ×
                    </button>
                  </span>
                ))}
              </div>
              <div className="flex gap-2">
                <input
                  value={extraDomain}
                  onChange={(e) => setExtraDomain(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      addExtraDomain();
                    }
                  }}
                  placeholder="Add custom domain (e.g. https://shop.com)"
                  className="flex-1 border border-slate-300 rounded px-3 py-1 text-xs"
                />
                <button
                  type="button"
                  onClick={addExtraDomain}
                  className="text-xs bg-slate-100 hover:bg-slate-200 px-3 py-1 rounded font-medium"
                >
                  + Add
                </button>
              </div>
            </div>
          </details>
        </div>

        <div className="grid grid-cols-3 gap-3">
          <div className="col-span-2">
            <label className="block text-xs font-medium text-slate-600 mb-1">Welcome Greeting</label>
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
            Widget Enabled
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={autoAssign} onChange={(e) => setAutoAssign(e.target.checked)} />
            Auto-assign chats (Round Robin)
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={prechatEnabled}
              onChange={(e) => setPrechatEnabled(e.target.checked)}
            />
            Ask visitor details before chat starts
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
                    placeholder="Field Label"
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
                      title="Move Up"
                      onClick={() => moveField(idx, -1)}
                      className="px-1.5 py-0.5 text-xs border rounded bg-white"
                    >
                      ↑
                    </button>
                    <button
                      type="button"
                      title="Move Down"
                      onClick={() => moveField(idx, 1)}
                      className="px-1.5 py-0.5 text-xs border rounded bg-white"
                    >
                      ↓
                    </button>
                    <button
                      type="button"
                      title="Remove"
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
                    placeholder="Options (e.g. Sales, Support, Billing)"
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
          {editingId ? "Save Changes" : "Create Inbox"}
        </button>
      </form>

      <div className="space-y-4">
        {inboxes.map((inbox) => (
          <div key={inbox.id} className="bg-white border border-slate-200 rounded-lg p-4 space-y-2.5">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="font-semibold">{inbox.name}</h3>
                <p className="text-xs text-slate-500">
                  {inbox.website_url} · {inbox.allowed_origins.length} allowed domain(s)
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
            <div className="flex items-center gap-4 text-xs">
              <button
                onClick={() => {
                  navigator.clipboard.writeText(inbox.snippet);
                  setCopiedId(inbox.id);
                  setTimeout(() => setCopiedId(null), 1500);
                }}
                className="text-blue-600 hover:underline font-medium"
              >
                {copiedId === inbox.id ? "Copied ✓" : "Copy Widget Code"}
              </button>
              <a
                href={`http://localhost:8080/?key=${encodeURIComponent(inbox.widget_key)}`}
                target="_blank"
                rel="noreferrer"
                className="text-blue-600 hover:underline font-medium"
              >
                Test on Demo Site ↗
              </a>
              <button
                type="button"
                onClick={() => setExpandedId(expandedId === inbox.id ? null : inbox.id)}
                className="ml-auto text-slate-600 hover:text-slate-900 font-medium"
              >
                {expandedId === inbox.id ? "▾ Hide Details" : "▸ Details"}
              </button>
            </div>

            {expandedId === inbox.id && (
              <div className="bg-slate-50 border border-slate-200 rounded p-3 text-xs space-y-1.5 text-slate-700">
                <div>
                  <span className="font-semibold">Allowed Domains:</span>{" "}
                  {inbox.allowed_origins.join(", ") || "None"}
                </div>
                <div className="flex items-center gap-2">
                  <span className="font-semibold">Greeting:</span> &ldquo;{inbox.greeting_message}&rdquo;
                  <span
                    className="inline-block w-3 h-3 rounded-full border border-slate-300"
                    style={{ background: inbox.theme_color }}
                    title={inbox.theme_color}
                  />
                </div>
                <div>
                  <span className="font-semibold">Round-Robin Auto-Assign:</span>{" "}
                  {inbox.auto_assign ? "On" : "Off"}
                </div>
                <div>
                  <span className="font-semibold">Pre-Chat Form:</span>{" "}
                  {inbox.prechat_enabled
                    ? inbox.prechat_fields.length
                      ? inbox.prechat_fields
                          .map((f) => {
                            const opts = f.type === "dropdown" && f.options.length ? `: ${f.options.join(", ")}` : "";
                            return `${f.label} (${f.type}${f.required ? ", Required" : ""}${opts})`;
                          })
                          .join(" · ")
                      : "Enabled (no fields)"
                    : "Disabled"}
                </div>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
