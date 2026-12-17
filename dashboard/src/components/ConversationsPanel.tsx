"use client";
import { useEffect, useRef, useState } from "react";
import { agentApi, API_URL, conversationApi } from "@/lib/api";
import type { Conversation, Inbox, Message, User } from "@/types";

interface Props {
  user: User;
  inboxes: Inbox[];
  token: string;
}

const STATUS_BADGE: Record<Conversation["status"], string> = {
  open: "bg-green-100 text-green-700",
  pending: "bg-amber-100 text-amber-700",
  resolved: "bg-slate-200 text-slate-600",
};

export default function ConversationsPanel({ inboxes, token }: Props) {
  const [view, setView] = useState<"mine" | "unassigned" | "all">("all");
  const [inboxFilter, setInboxFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [activeConv, setActiveConv] = useState<Conversation | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [assignable, setAssignable] = useState<User[]>([]);
  const [transferTarget, setTransferTarget] = useState("");
  const [transferNote, setTransferNote] = useState("");
  const [transferredMsg, setTransferredMsg] = useState(false);
  const [reply, setReply] = useState("");
  const [visitorTyping, setVisitorTyping] = useState(false);

  const wsRef = useRef<WebSocket | null>(null);
  const selectedIdRef = useRef<string | null>(null);
  const typingTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  selectedIdRef.current = selectedId;

  async function loadList() {
    const list = await conversationApi.list({
      view,
      inbox_id: inboxFilter || undefined,
      status: statusFilter || undefined,
    });
    setConversations(list);
  }

  async function openConversation(id: string) {
    setSelectedId(id);
    setVisitorTyping(false);
    const data = await conversationApi.get(id);
    setActiveConv(data.conversation);
    setMessages(data.messages);
    await conversationApi.markRead(id);
    setConversations((prev) => prev.map((c) => (c.id === id ? { ...c, unread_staff_count: 0 } : c)));
    const staff = await agentApi.assignable(data.conversation.inbox_id);
    setAssignable(staff);
    setTransferTarget(staff[0]?.id || "");
  }

  useEffect(() => {
    loadList();
  }, [view, inboxFilter, statusFilter]);

  useEffect(() => {
    if (!token) return;
    let closed = false;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;

    function connect() {
      const wsBase = API_URL.replace(/^http/, "ws");
      const ws = new WebSocket(`${wsBase}/ws/staff?token=${encodeURIComponent(token)}`);
      wsRef.current = ws;

      ws.onmessage = (ev) => {
        try {
          const data = JSON.parse(ev.data);
          if (
            data.type === "conversation.created" ||
            data.type === "conversation.assigned" ||
            data.type === "conversation.transferred" ||
            data.type === "conversation.updated"
          ) {
            loadList();
            const cid = data.conversation_id || data.conversation?.id;
            if (cid && cid === selectedIdRef.current) {
              conversationApi.get(cid).then((res) => {
                setActiveConv(res.conversation);
                setMessages(res.messages);
              });
            }
          } else if (data.type === "message.new" || data.type === "message.ack") {
            const msg: Message | undefined = data.message;
            if (!msg) return;
            loadList();
            if (msg.conversation_id === selectedIdRef.current) {
              setMessages((prev) =>
                prev.some((m) => m.id === msg.id) ? prev : [...prev, msg].sort((a, b) => a.seq - b.seq)
              );
              if (msg.sender_type === "visitor") {
                setVisitorTyping(false);
                conversationApi.markRead(msg.conversation_id);
              }
            }
          } else if (data.type === "typing" && data.sender_type === "visitor") {
            if (data.conversation_id === selectedIdRef.current) {
              setVisitorTyping(Boolean(data.is_typing));
            }
          }
        } catch {
          // ignore
        }
      };

      ws.onclose = () => {
        if (!closed) {
          retryTimer = setTimeout(connect, 2000);
        }
      };
    }

    connect();
    return () => {
      closed = true;
      if (retryTimer) clearTimeout(retryTimer);
      wsRef.current?.close();
    };
  }, [token]);

  async function handleSend(e: React.FormEvent) {
    e.preventDefault();
    if (!reply.trim() || !selectedId) return;
    const text = reply.trim();
    const clientMsgId = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    setReply("");

    if (typingTimeoutRef.current) clearTimeout(typingTimeoutRef.current);
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "typing", conversation_id: selectedId, is_typing: false }));
      wsRef.current.send(
        JSON.stringify({
          type: "message.send",
          conversation_id: selectedId,
          body: text,
          client_msg_id: clientMsgId,
        })
      );
    } else {
      const msg = await conversationApi.sendMessage(selectedId, text, clientMsgId);
      setMessages((prev) => (prev.some((m) => m.id === msg.id) ? prev : [...prev, msg]));
    }
  }

  async function changeStatus(st: Conversation["status"]) {
    if (!activeConv) return;
    const updated = await conversationApi.updateStatus(activeConv.id, st);
    setActiveConv(updated);
    const full = await conversationApi.get(activeConv.id);
    setMessages(full.messages);
    loadList();
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 h-[calc(100vh-120px)]">
      {/* Left: Chat List */}
      <div className="lg:col-span-3 bg-white border border-slate-200 rounded-lg flex flex-col overflow-hidden">
        <div className="p-3 border-b border-slate-200 space-y-2">
          <div className="flex gap-1">
            {(
              [
                { id: "mine", label: "My Chats" },
                { id: "unassigned", label: "Waiting" },
                { id: "all", label: "All" },
              ] as const
            ).map((v) => (
              <button
                key={v.id}
                onClick={() => setView(v.id)}
                className={`flex-1 py-1 text-xs font-medium rounded ${
                  view === v.id ? "bg-blue-600 text-white" : "bg-slate-100 text-slate-700"
                }`}
              >
                {v.label}
              </button>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-2">
            <select
              value={inboxFilter}
              onChange={(e) => setInboxFilter(e.target.value)}
              className="border border-slate-300 rounded px-2 py-1 text-xs"
            >
              <option value="">All Websites</option>
              {inboxes.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.name}
                </option>
              ))}
            </select>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="border border-slate-300 rounded px-2 py-1 text-xs"
            >
              <option value="">All Status</option>
              <option value="open">Open</option>
              <option value="pending">Pending</option>
              <option value="resolved">Resolved</option>
            </select>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto divide-y divide-slate-100">
          {conversations.map((c) => (
            <button
              key={c.id}
              onClick={() => openConversation(c.id)}
              className={`w-full text-left p-3 hover:bg-slate-50 ${selectedId === c.id ? "bg-blue-50" : ""}`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-sm truncate">
                  {c.visitor_name || c.visitor_email || "Website Visitor"}
                </span>
                {c.unread_staff_count > 0 && (
                  <span className="bg-blue-600 text-white text-xs px-1.5 py-0.5 rounded-full">
                    {c.unread_staff_count}
                  </span>
                )}
              </div>
              <div className="text-xs text-slate-500 flex items-center justify-between mt-1">
                <span className="truncate">{c.assigned_agent_name || "Waiting in queue"}</span>
                <span className={`px-1.5 py-0.5 rounded-full text-[11px] capitalize ${STATUS_BADGE[c.status]}`}>
                  {c.status}
                </span>
              </div>
            </button>
          ))}
          {conversations.length === 0 && (
            <div className="p-6 text-center text-xs text-slate-400">No chats match these filters.</div>
          )}
        </div>
      </div>

      {/* Center: Chat Window */}
      <div className="lg:col-span-6 bg-white border border-slate-200 rounded-lg flex flex-col overflow-hidden">
        {activeConv ? (
          <>
            <div className="p-3 border-b border-slate-200 flex items-center justify-between">
              <div>
                <div className="font-semibold text-sm flex items-center gap-2">
                  {activeConv.visitor_name || activeConv.visitor_email || "Website Visitor"}
                  <span className={`px-2 py-0.5 rounded-full text-[11px] capitalize ${STATUS_BADGE[activeConv.status]}`}>
                    {activeConv.status}
                  </span>
                </div>
                <div className="text-xs text-slate-500">
                  Assigned to: {activeConv.assigned_agent_name || "Waiting in queue"}
                </div>
              </div>
              <div className="flex gap-1.5">
                {activeConv.status === "resolved" ? (
                  <button
                    onClick={() => changeStatus("open")}
                    className="px-3 py-1 text-xs rounded bg-blue-600 text-white font-medium hover:bg-blue-700"
                  >
                    Reopen Chat
                  </button>
                ) : (
                  <>
                    <button
                      onClick={() => changeStatus("pending")}
                      className="px-2.5 py-1 text-xs rounded border border-slate-300 text-slate-700 hover:bg-slate-50"
                    >
                      Mark Pending
                    </button>
                    <button
                      onClick={() => changeStatus("resolved")}
                      className="px-3 py-1 text-xs rounded bg-green-600 text-white font-medium hover:bg-green-700"
                    >
                      Resolve Chat
                    </button>
                  </>
                )}
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-3 bg-slate-50">
              {messages.map((m) =>
                m.sender_type === "system" ? (
                  <div key={m.id} className="text-center text-xs text-slate-500 py-1">
                    <span className="bg-slate-200 px-2.5 py-0.5 rounded-full">{m.body}</span>
                  </div>
                ) : (
                  <div
                    key={m.id}
                    className={`max-w-[78%] rounded-lg px-3 py-2 text-sm ${
                      m.sender_type === "staff"
                        ? "ml-auto bg-blue-600 text-white"
                        : "bg-white border border-slate-200 text-slate-900"
                    }`}
                  >
                    <div className="text-[11px] opacity-75 mb-0.5">{m.sender_name}</div>
                    <div className="whitespace-pre-wrap break-words">{m.body}</div>
                  </div>
                )
              )}
            </div>

            <div className="px-4 py-1 text-xs text-slate-500 min-h-[20px] bg-slate-50">
              {visitorTyping ? "Visitor is typing..." : ""}
            </div>

            <form onSubmit={handleSend} className="p-3 border-t border-slate-200 flex gap-2">
              <input
                value={reply}
                onChange={(e) => {
                  setReply(e.target.value);
                  if (wsRef.current?.readyState === WebSocket.OPEN && selectedId) {
                    wsRef.current.send(
                      JSON.stringify({ type: "typing", conversation_id: selectedId, is_typing: true })
                    );
                    if (typingTimeoutRef.current) clearTimeout(typingTimeoutRef.current);
                    typingTimeoutRef.current = setTimeout(() => {
                      if (wsRef.current?.readyState === WebSocket.OPEN && selectedId) {
                        wsRef.current.send(
                          JSON.stringify({ type: "typing", conversation_id: selectedId, is_typing: false })
                        );
                      }
                    }, 1500);
                  }
                }}
                placeholder="Type a reply..."
                maxLength={2000}
                className="flex-1 border border-slate-300 rounded px-3 py-2 text-sm"
              />
              <button
                type="submit"
                className="bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded text-sm font-medium"
              >
                Send
              </button>
            </form>
          </>
        ) : (
          <div className="flex-1 flex items-center justify-center text-sm text-slate-400">
            Select a chat on the left to reply
          </div>
        )}
      </div>

      {/* Right: Visitor Details & Transfer */}
      <div className="lg:col-span-3 bg-white border border-slate-200 rounded-lg p-4 space-y-5 overflow-y-auto">
        {activeConv ? (
          <>
            <div>
              <h3 className="font-semibold text-sm mb-2">Visitor Details</h3>
              <div className="text-xs space-y-1.5 text-slate-700">
                {Object.entries(activeConv.prechat_answers || {}).map(([k, v]) => (
                  <div key={k}>
                    <span className="font-medium">{k}:</span> {v}
                  </div>
                ))}
                {Object.keys(activeConv.prechat_answers || {}).length === 0 && (
                  <div className="text-slate-400">No pre-chat form answers.</div>
                )}
                <div className="text-[11px] text-slate-400 pt-2">Chat ID: {activeConv.id.slice(0, 8)}...</div>
              </div>
            </div>

            <div className="border-t border-slate-200 pt-4 space-y-2">
              <h3 className="font-semibold text-sm">Transfer Chat</h3>
              <select
                value={transferTarget}
                onChange={(e) => setTransferTarget(e.target.value)}
                className="w-full border border-slate-300 rounded px-2.5 py-1.5 text-xs"
              >
                {assignable.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name} ({a.role})
                  </option>
                ))}
              </select>
              <input
                value={transferNote}
                onChange={(e) => setTransferNote(e.target.value)}
                placeholder="Note for teammate (optional)"
                className="w-full border border-slate-300 rounded px-2.5 py-1.5 text-xs"
              />
              <button
                onClick={async () => {
                  if (!transferTarget) return;
                  const updated = await conversationApi.transfer(
                    activeConv.id,
                    transferTarget,
                    transferNote || undefined
                  );
                  setActiveConv(updated);
                  setTransferNote("");
                  setTransferredMsg(true);
                  setTimeout(() => setTransferredMsg(false), 2000);
                  const full = await conversationApi.get(activeConv.id);
                  setMessages(full.messages);
                  loadList();
                }}
                className="w-full bg-slate-800 hover:bg-slate-900 text-white py-1.5 rounded text-xs font-medium"
              >
                {transferredMsg ? "Transferred ✓" : "Transfer"}
              </button>
            </div>
          </>
        ) : (
          <div className="text-xs text-slate-400">No chat selected.</div>
        )}
      </div>
    </div>
  );
}
