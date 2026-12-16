"use client";
import Link from "next/link";
import { useState } from "react";

type FlowKey = "chat" | "roundrobin" | "transcript" | "security";

interface FlowInfo {
  title: string;
  subtitle: string;
  activeNodes: string[];
  activeEdges: string[];
  steps: string[];
}

const FLOWS: Record<FlowKey, FlowInfo> = {
  chat: {
    title: "1. Live Cross-Instance Chat (Zero Lost Messages)",
    subtitle: "Visitor on backend-1 sends a message; Agent on backend-2 receives it in real time.",
    activeNodes: ["visitor", "nginx", "b1", "pg", "redis", "b2", "agent"],
    activeEdges: ["e-v-n", "e-n-b1", "e-b1-pg", "e-b1-r", "e-r-b2", "e-b2-n", "e-n-a"],
    steps: [
      "1. Visitor on http://localhost:8080 sends message.send over WS /ws/visitor.",
      "2. Nginx (:80) routes the WebSocket to backend-1.",
      "3. backend-1 locks the Conversation row, increments seq, and saves to PostgreSQL BEFORE sending message.ack.",
      "4. backend-1 publishes message.new to Redis Pub/Sub (conv:{id} & staff:inbox:{id}).",
      "5. backend-2's PubSubHub receives it via PSUBSCRIBE and pushes it live to the Agent on /ws/staff.",
    ],
  },
  roundrobin: {
    title: "2. Atomic Round-Robin Across 2+ Backends",
    subtitle: "Simultaneous chats never double-assign or skip an agent (100 ± 2 fairness).",
    activeNodes: ["visitor", "nginx", "b1", "redis", "pg", "agent"],
    activeEdges: ["e-v-n", "e-n-b1", "e-b1-r", "e-b1-pg", "e-n-a"],
    steps: [
      "1. Visitor submits Pre-Chat Form -> POST /api/widget/session.",
      "2. Server validates Origin + required fields, then queries online agents with inbox access & open_chats < max.",
      "3. Backend runs atomic Redis INCR inbox:rr:{inbox_id} (lock-free, sub-millisecond across all instances).",
      "4. Picks eligible[seq % len(eligible)], saves assigned_agent_id in PostgreSQL, and notifies staff live.",
    ],
  },
  transcript: {
    title: "3. Resolve Chat -> Background Transcript Email",
    subtitle: "Heavy SMTP work runs asynchronously in Arq Worker so the API responds instantly.",
    activeNodes: ["agent", "nginx", "b2", "pg", "redis", "worker", "mailpit"],
    activeEdges: ["e-a-n", "e-n-b2", "e-b2-pg", "e-b2-r", "e-r-w", "e-w-m"],
    steps: [
      "1. Agent clicks 'Resolve Chat' -> PATCH /api/conversations/{id}/status.",
      "2. backend-2 updates status='resolved', frees agent's slot (drains waiting queue), and enqueues Arq job.",
      "3. Arq Worker picks up send_transcript_email from Redis (up to 5 retries).",
      "4. Worker checks transcript_sent == False (idempotency), emails transcript via SMTP to Mailpit (:8025), and marks transcript_sent=True.",
    ],
  },
  security: {
    title: "4. Server-Side Security & Rate Limiting",
    subtitle: "Every request passes Nginx OWASP headers, Origin allowlist, JWT/RBAC, and Redis rate limits.",
    activeNodes: ["visitor", "nginx", "b1", "redis", "pg"],
    activeEdges: ["e-v-n", "e-n-b1", "e-b1-r", "e-b1-pg"],
    steps: [
      "1. Nginx adds OWASP headers (CSP, X-Frame-Options: DENY, X-Content-Type-Options: nosniff, server_tokens off).",
      "2. Widget endpoints verify the Origin header against inbox.allowed_origins on the server (403 if blocked).",
      "3. Redis enforces fixed-window rate limits (login lockout after 5 fails, 60 msg/min per visitor).",
      "4. Staff REST & WS check JWT role + AgentInboxAccess on every call (403 on unauthorized inbox).",
    ],
  },
};

const TABLES = [
  {
    id: "users",
    name: "users",
    x: 20,
    y: 25,
    w: 245,
    h: 145,
    desc: "Staff accounts (Admin & Agent) with bcrypt hashes, online/busy/offline status, and max_open_chats.",
    cols: ["id (UUID PK)", "email (UNIQUE)", "password_hash", "role (admin|agent)", "all_inboxes (bool)", "status | max_open_chats"],
    links: ["agent_inbox_access", "conversations"],
  },
  {
    id: "agent_inbox_access",
    name: "agent_inbox_access",
    x: 335,
    y: 40,
    w: 245,
    h: 95,
    desc: "Many-to-many join table controlling which specific inboxes each agent can access.",
    cols: ["user_id (PK, FK -> users)", "inbox_id (PK, FK -> inboxes)"],
    links: ["users", "inboxes"],
  },
  {
    id: "inboxes",
    name: "inboxes",
    x: 650,
    y: 25,
    w: 250,
    h: 145,
    desc: "Each inbox represents one website with allowed_origins, prechat_fields (JSONB), and widget_key.",
    cols: ["id (UUID PK)", "name | website_url", "allowed_origins (JSONB)", "prechat_fields (JSONB)", "widget_key (UNIQUE)", "is_enabled | auto_assign"],
    links: ["agent_inbox_access", "conversations"],
  },
  {
    id: "conversations",
    name: "conversations",
    x: 165,
    y: 235,
    w: 280,
    h: 155,
    desc: "One chat thread per visitor session. Tracks assigned agent, status, last_seq, and transcript_sent.",
    cols: ["id (UUID PK)", "inbox_id (FK -> inboxes)", "assigned_agent_id (FK -> users)", "visitor_session_id (UUID)", "status (open|pending|resolved)", "last_seq | transcript_sent"],
    links: ["inboxes", "users", "messages"],
  },
  {
    id: "messages",
    name: "messages",
    x: 545,
    y: 235,
    w: 295,
    h: 155,
    desc: "Ordered chat & system timeline. Partial unique index on client_msg_id prevents duplicates.",
    cols: ["id (UUID PK)", "conversation_id (FK -> conversations)", "seq (UNIQUE w/ conv_id)", "sender_type (visitor|staff|system)", "body", "client_msg_id (PARTIAL UNIQUE)"],
    links: ["conversations"],
  },
];

const FK_EDGES = [
  { from: "users", to: "agent_inbox_access", x1: 265, y1: 80, x2: 335, y2: 80, lx: 300, ly: 70, label: "1:N user_id" },
  { from: "inboxes", to: "agent_inbox_access", x1: 650, y1: 80, x2: 580, y2: 80, lx: 615, ly: 70, label: "1:N inbox_id" },
  { from: "users", to: "conversations", x1: 145, y1: 170, x2: 245, y2: 235, lx: 155, ly: 212, label: "assigned_agent_id" },
  { from: "inboxes", to: "conversations", x1: 720, y1: 170, x2: 385, y2: 235, lx: 560, ly: 196, label: "inbox_id" },
  { from: "conversations", to: "messages", x1: 445, y1: 312, x2: 545, y2: 312, lx: 495, ly: 300, label: "1:N conv_id" },
];

export default function ArchitecturePage() {
  const [flow, setFlow] = useState<FlowKey>("chat");
  const [selectedTable, setSelectedTable] = useState<string>("conversations");
  const active = FLOWS[flow];
  const selTableObj = TABLES.find((t) => t.id === selectedTable) || TABLES[3];

  const nodeCls = (id: string) =>
    active.activeNodes.includes(id)
      ? "fill-blue-50 stroke-blue-600 stroke-2"
      : "fill-slate-50 stroke-slate-300 stroke-1 opacity-45";

  const edgeCls = (id: string) =>
    active.activeEdges.includes(id) ? "stroke-blue-600 stroke-[2.5] flow-line" : "stroke-slate-200 stroke-1";

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <style>{`
        @keyframes dashMove { to { stroke-dashoffset: -24; } }
        .flow-line { stroke-dasharray: 6 6; animation: dashMove 0.8s linear infinite; }
      `}</style>

      <header className="bg-white border-b border-slate-200 px-6 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-4">
          <span className="font-bold text-lg text-blue-600">RelayDesk Architecture</span>
          <span className="text-xs bg-blue-50 text-blue-700 px-2.5 py-0.5 rounded-full font-medium">
            Interactive System Explorer
          </span>
        </div>
        <div className="flex items-center gap-4 text-xs font-medium">
          <Link href="/" className="text-blue-600 hover:underline">← Back to Dashboard</Link>
          <a href="/docs" target="_blank" rel="noreferrer" className="text-slate-700 hover:text-blue-600">Swagger API (/docs) ↗</a>
          <a href="http://localhost:8080" target="_blank" rel="noreferrer" className="text-slate-700 hover:text-blue-600">Demo Store (:8080) ↗</a>
          <a href="http://localhost:8025" target="_blank" rel="noreferrer" className="text-slate-700 hover:text-blue-600">Mailpit (:8025) ↗</a>
        </div>
      </header>

      <main className="max-w-7xl mx-auto p-6 space-y-8">
        {/* Section 1: Animated Live Request Flows */}
        <section className="bg-white border border-slate-200 rounded-xl p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h1 className="text-xl font-bold">{active.title}</h1>
              <p className="text-sm text-slate-500">{active.subtitle}</p>
            </div>
            <div className="flex flex-wrap gap-2">
              {(
                [
                  { id: "chat", label: "Live WS Chat" },
                  { id: "roundrobin", label: "Round-Robin" },
                  { id: "transcript", label: "Transcript Email" },
                  { id: "security", label: "Security & Limits" },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  onClick={() => setFlow(tab.id)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
                    flow === tab.id ? "bg-blue-600 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          </div>

          <div className="overflow-x-auto border border-slate-100 rounded-lg bg-slate-50/50 p-3">
            <svg viewBox="0 0 920 300" className="w-full min-w-[740px] h-auto">
              {/* Edges */}
              <line x1="150" y1="75" x2="250" y2="150" className={edgeCls("e-v-n")} />
              <line x1="150" y1="225" x2="250" y2="150" className={edgeCls("e-a-n")} />
              <line x1="250" y1="150" x2="150" y2="225" className={edgeCls("e-n-a")} />
              <line x1="360" y1="135" x2="450" y2="75" className={edgeCls("e-n-b1")} />
              <line x1="360" y1="165" x2="450" y2="225" className={edgeCls("e-n-b2")} />
              <line x1="450" y1="225" x2="360" y2="165" className={edgeCls("e-b2-n")} />

              <line x1="570" y1="75" x2="670" y2="75" className={edgeCls("e-b1-pg")} />
              <line x1="570" y1="225" x2="670" y2="75" className={edgeCls("e-b2-pg")} />
              <line x1="570" y1="90" x2="670" y2="180" className={edgeCls("e-b1-r")} />
              <line x1="570" y1="225" x2="670" y2="180" className={edgeCls("e-b2-r")} />
              <line x1="670" y1="180" x2="570" y2="225" className={edgeCls("e-r-b2")} />

              <line x1="790" y1="195" x2="825" y2="195" className={edgeCls("e-r-w")} />
              <line x1="730" y1="215" x2="730" y2="250" className={edgeCls("e-r-w")} />
              <line x1="790" y1="270" x2="820" y2="270" className={edgeCls("e-w-m")} />

              {/* Nodes */}
              <g>
                <rect x="20" y="45" width="130" height="60" rx="10" className={nodeCls("visitor")} />
                <text x="85" y="72" textAnchor="middle" className="text-xs font-bold fill-slate-800">Visitor Widget</text>
                <text x="85" y="90" textAnchor="middle" className="text-[11px] fill-slate-500">localhost:8080</text>
              </g>
              <g>
                <rect x="20" y="195" width="130" height="60" rx="10" className={nodeCls("agent")} />
                <text x="85" y="222" textAnchor="middle" className="text-xs font-bold fill-slate-800">Staff Dashboard</text>
                <text x="85" y="240" textAnchor="middle" className="text-[11px] fill-slate-500">localhost:80</text>
              </g>
              <g>
                <rect x="250" y="120" width="110" height="60" rx="10" className={nodeCls("nginx")} />
                <text x="305" y="147" textAnchor="middle" className="text-xs font-bold fill-slate-800">Nginx LB</text>
                <text x="305" y="165" textAnchor="middle" className="text-[11px] fill-slate-500">Port 80 + OWASP</text>
              </g>
              <g>
                <rect x="450" y="45" width="120" height="60" rx="10" className={nodeCls("b1")} />
                <text x="510" y="72" textAnchor="middle" className="text-xs font-bold fill-slate-800">backend-1</text>
                <text x="510" y="90" textAnchor="middle" className="text-[11px] fill-slate-500">FastAPI (2 workers)</text>
              </g>
              <g>
                <rect x="450" y="195" width="120" height="60" rx="10" className={nodeCls("b2")} />
                <text x="510" y="222" textAnchor="middle" className="text-xs font-bold fill-slate-800">backend-2</text>
                <text x="510" y="240" textAnchor="middle" className="text-[11px] fill-slate-500">FastAPI (2 workers)</text>
              </g>
              <g>
                <rect x="670" y="45" width="125" height="60" rx="10" className={nodeCls("pg")} />
                <text x="732" y="72" textAnchor="middle" className="text-xs font-bold fill-slate-800">PostgreSQL 16</text>
                <text x="732" y="90" textAnchor="middle" className="text-[11px] fill-slate-500">Source of Truth</text>
              </g>
              <g>
                <rect x="670" y="155" width="125" height="60" rx="10" className={nodeCls("redis")} />
                <text x="732" y="182" textAnchor="middle" className="text-xs font-bold fill-slate-800">Redis 7</text>
                <text x="732" y="200" textAnchor="middle" className="text-[11px] fill-slate-500">Pub/Sub + RR + Limits</text>
              </g>
              <g>
                <rect x="670" y="245" width="120" height="45" rx="8" className={nodeCls("worker")} />
                <text x="730" y="272" textAnchor="middle" className="text-xs font-bold fill-slate-800">Arq Worker</text>
              </g>
              <g>
                <rect x="820" y="245" width="90" height="45" rx="8" className={nodeCls("mailpit")} />
                <text x="865" y="272" textAnchor="middle" className="text-xs font-bold fill-slate-800">Mailpit :8025</text>
              </g>
            </svg>
          </div>

          <ol className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs text-slate-700 bg-slate-50 p-4 rounded-lg border border-slate-200">
            {active.steps.map((s) => (
              <li key={s} className="leading-relaxed">{s}</li>
            ))}
          </ol>
        </section>

        {/* Section 2: Interactive Database ER Diagram */}
        <section className="bg-white border border-slate-200 rounded-xl p-6 space-y-4">
          <div>
            <h2 className="text-lg font-bold">Database Schema & Foreign Keys (Click any table)</h2>
            <p className="text-xs text-slate-500">Visual ER diagram with foreign-key lines connecting related tables. Click a table to highlight its relationships.</p>
          </div>

          <div className="overflow-x-auto border border-slate-100 rounded-lg bg-slate-50/50 p-3">
            <svg viewBox="0 0 920 415" className="w-full min-w-[760px] h-auto">
              {FK_EDGES.map((e) => {
                const isActive = e.from === selectedTable || e.to === selectedTable;
                return (
                  <g key={`${e.from}-${e.to}`}>
                    <line
                      x1={e.x1}
                      y1={e.y1}
                      x2={e.x2}
                      y2={e.y2}
                      className={isActive ? "stroke-blue-600 stroke-[2.5] flow-line" : "stroke-slate-300 stroke-[1.5]"}
                    />
                    <rect x={e.lx - 44} y={e.ly - 10} width="88" height="16" rx="4" className={isActive ? "fill-blue-100" : "fill-slate-100"} />
                    <text x={e.lx} y={e.ly + 2} textAnchor="middle" className={`text-[10px] font-mono ${isActive ? "fill-blue-800 font-bold" : "fill-slate-500"}`}>
                      {e.label}
                    </text>
                  </g>
                );
              })}

              {TABLES.map((t) => {
                const isSelected = t.id === selectedTable;
                const isLinked = selTableObj.links.includes(t.id);
                const boxCls = isSelected
                  ? "fill-blue-50 stroke-blue-600 stroke-2"
                  : isLinked
                    ? "fill-amber-50 stroke-amber-500 stroke-[1.8]"
                    : "fill-white stroke-slate-300 stroke-1";
                const headCls = isSelected ? "fill-blue-600" : isLinked ? "fill-amber-500" : "fill-slate-700";

                return (
                  <g key={t.id} onClick={() => setSelectedTable(t.id)} className="cursor-pointer">
                    <rect x={t.x} y={t.y} width={t.w} height={t.h} rx="8" className={boxCls} />
                    <rect x={t.x} y={t.y} width={t.w} height="24" rx="8" className={headCls} />
                    <rect x={t.x} y={t.y + 16} width={t.w} height="8" className={headCls} />
                    <text x={t.x + 10} y={t.y + 16} className="text-xs font-mono font-bold fill-white">
                      {t.name}
                    </text>
                    {t.cols.map((col, idx) => (
                      <text key={col} x={t.x + 10} y={t.y + 42 + idx * 18} className="text-[11px] font-mono fill-slate-700">
                        {col}
                      </text>
                    ))}
                  </g>
                );
              })}
            </svg>
          </div>

          <div className="bg-slate-50 border border-slate-200 rounded-lg p-4 text-xs text-slate-700">
            <span className="font-mono font-bold text-blue-700">{selTableObj.name}:</span> {selTableObj.desc}{" "}
            <span className="text-slate-500">
              (Connected to: {selTableObj.links.join(", ")})
            </span>
          </div>
        </section>

        {/* Section 3: Localhost Map */}
        <section className="grid grid-cols-1 md:grid-cols-4 gap-4">
          {[
            { url: "http://localhost", title: "Staff Dashboard (:80)", desc: "Admin & Agent login, Inboxes, Agents, Live Chats" },
            { url: "http://localhost:8080", title: "Demo Storefront (:8080)", desc: "Customer website embedding /widget.js (separate origin)" },
            { url: "http://localhost:8025", title: "Mailpit (:8025)", desc: "Local SMTP inbox catching resolved transcript emails" },
            { url: "http://localhost/docs", title: "Swagger OpenAPI (/docs)", desc: "Interactive REST API schema & test runner" },
          ].map((item) => (
            <a
              key={item.url}
              href={item.url}
              target="_blank"
              rel="noreferrer"
              className="bg-white border border-slate-200 rounded-lg p-4 hover:border-blue-400 transition block"
            >
              <div className="font-semibold text-sm text-blue-600">{item.title} ↗</div>
              <p className="text-xs text-slate-500 mt-1">{item.desc}</p>
            </a>
          ))}
        </section>
      </main>
    </div>
  );
}
