interface PreChatField {
  id: string;
  label: string;
  type: "text" | "email" | "phone" | "dropdown" | "textarea";
  required: boolean;
  options: string[];
}

interface WidgetConfig {
  inbox_id: string;
  name: string;
  greeting_message: string;
  theme_color: string;
  is_enabled: boolean;
  prechat_enabled: boolean;
  prechat_fields: PreChatField[];
}

interface ChatMessage {
  id: string;
  seq: number;
  sender_type: "visitor" | "staff" | "system";
  sender_name: string;
  body: string;
  client_msg_id?: string | null;
  created_at: string;
}

(() => {
  const scriptEl =
    (document.currentScript as HTMLScriptElement | null) ||
    (document.querySelector("script[data-widget-key]") as HTMLScriptElement | null);
  if (!scriptEl) return;

  const widgetKey = scriptEl.dataset.widgetKey || "";
  const apiUrl = (scriptEl.dataset.apiUrl || window.location.origin).replace(/\/$/, "");
  if (!widgetKey) return;

  const storageKey = `relaydesk_session_${widgetKey}`;
  let visitorToken: string | null = null;
  let conversationId: string | null = null;
  try {
    const saved = localStorage.getItem(storageKey);
    if (saved) {
      const parsed = JSON.parse(saved);
      visitorToken = parsed.visitorToken || null;
      conversationId = parsed.conversationId || null;
    }
  } catch {
    // ignore storage errors
  }

  let config: WidgetConfig | null = null;
  let ws: WebSocket | null = null;
  let reconnectTimer: number | null = null;
  let typingTimer: number | null = null;
  let isOpen = false;
  let lastSeq = 0;
  const seenIds = new Set<string>();
  const messages: ChatMessage[] = [];

  // Host container + Shadow DOM for full CSS isolation
  const host = document.createElement("div");
  host.id = "relaydesk-widget-host";
  document.body.appendChild(host);
  const shadow = host.attachShadow({ mode: "open" });

  const style = document.createElement("style");
  style.textContent = `
    :host { all: initial; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
    .rd-launcher { position: fixed; bottom: 20px; right: 20px; z-index: 999999; width: 56px; height: 56px;
      border-radius: 50%; border: none; color: #fff; font-size: 24px; cursor: pointer;
      box-shadow: 0 4px 16px rgba(0,0,0,0.22); display: flex; align-items: center; justify-content: center; }
    .rd-box { position: fixed; bottom: 88px; right: 20px; z-index: 999999; width: 350px; max-width: calc(100vw - 32px);
      height: 490px; max-height: calc(100vh - 110px); background: #fff; border-radius: 12px;
      box-shadow: 0 12px 32px rgba(0,0,0,0.2); display: none; flex-direction: column; overflow: hidden; border: 1px solid #e5e7eb; }
    .rd-box.open { display: flex; }
    .rd-head { padding: 14px 16px; color: #fff; display: flex; justify-content: space-between; align-items: center; }
    .rd-title { font-weight: 600; font-size: 15px; }
    .rd-close { background: transparent; border: none; color: #fff; font-size: 20px; cursor: pointer; line-height: 1; }
    .rd-body { flex: 1; overflow-y: auto; padding: 14px; display: flex; flex-direction: column; gap: 8px; background: #f9fafb; }
    .rd-msg { max-width: 82%; padding: 8px 12px; border-radius: 10px; font-size: 13.5px; line-height: 1.4; word-break: break-word; }
    .rd-msg.visitor { align-self: flex-end; color: #fff; border-bottom-right-radius: 2px; }
    .rd-msg.staff { align-self: flex-start; background: #fff; color: #111827; border: 1px solid #e5e7eb; border-bottom-left-radius: 2px; }
    .rd-sender { font-size: 11px; opacity: 0.75; margin-bottom: 2px; }
    .rd-typing { font-size: 12px; color: #6b7280; padding: 0 14px 6px; min-height: 18px; background: #f9fafb; }
    .rd-foot { padding: 10px; border-top: 1px solid #e5e7eb; display: flex; gap: 8px; background: #fff; }
    .rd-input { flex: 1; padding: 8px 10px; border: 1px solid #d1d5db; border-radius: 8px; font-size: 13.5px; outline: none; }
    .rd-btn { padding: 8px 14px; border: none; border-radius: 8px; color: #fff; font-weight: 600; cursor: pointer; font-size: 13.5px; }
    .rd-form { display: flex; flex-direction: column; gap: 10px; padding: 14px; overflow-y: auto; flex: 1; }
    .rd-label { font-size: 12.5px; font-weight: 600; color: #374151; display: block; margin-bottom: 4px; }
    .rd-field { width: 100%; box-sizing: border-box; padding: 8px 10px; border: 1px solid #d1d5db; border-radius: 6px; font-size: 13.5px; }
    .rd-err { color: #dc2626; font-size: 12.5px; }
    .rd-notice { padding: 16px; text-align: center; color: #4b5563; font-size: 14px; }
  `;
  shadow.appendChild(style);

  const launcher = document.createElement("button");
  launcher.className = "rd-launcher";
  launcher.style.background = "#2563eb";
  launcher.textContent = "💬";
  shadow.appendChild(launcher);

  const box = document.createElement("div");
  box.className = "rd-box";
  shadow.appendChild(box);

  const head = document.createElement("div");
  head.className = "rd-head";
  head.style.background = "#2563eb";
  const titleEl = document.createElement("div");
  titleEl.className = "rd-title";
  titleEl.textContent = "Support";
  const subEl = document.createElement("div");
  subEl.style.cssText = "font-size:11px;opacity:0.85;";
  subEl.textContent = "Online · Replies in minutes";
  const titleWrap = document.createElement("div");
  titleWrap.append(titleEl, subEl);
  const closeBtn = document.createElement("button");
  closeBtn.className = "rd-close";
  closeBtn.textContent = "×";
  head.append(titleWrap, closeBtn);
  box.appendChild(head);

  const contentArea = document.createElement("div");
  contentArea.style.cssText = "display:flex;flex-direction:column;flex:1;overflow:hidden;";
  box.appendChild(contentArea);

  function addMessage(m: ChatMessage) {
    if (seenIds.has(m.id)) return;
    seenIds.add(m.id);
    messages.push(m);
    messages.sort((a, b) => a.seq - b.seq);
    if (m.seq > lastSeq) lastSeq = m.seq;
    if (m.sender_type === "staff" && typingEl) typingEl.textContent = "";
    renderMessages();
  }

  let msgBodyEl: HTMLDivElement | null = null;
  let typingEl: HTMLDivElement | null = null;

  function renderMessages() {
    if (!msgBodyEl) return;
    msgBodyEl.textContent = "";
    const theme = config?.theme_color || "#2563eb";

    if (config?.greeting_message) {
      const greet = document.createElement("div");
      greet.className = "rd-msg staff";
      greet.textContent = config.greeting_message;
      msgBodyEl.appendChild(greet);
    }

    for (const m of messages) {
      const bubble = document.createElement("div");
      bubble.className = `rd-msg ${m.sender_type === "visitor" ? "visitor" : "staff"}`;
      if (m.sender_type === "visitor") bubble.style.background = theme;

      const sender = document.createElement("div");
      sender.className = "rd-sender";
      sender.textContent = m.sender_name;

      const body = document.createElement("div");
      body.textContent = m.body; // XSS-safe textContent

      bubble.append(sender, body);
      msgBodyEl.appendChild(bubble);
    }
    msgBodyEl.scrollTop = msgBodyEl.scrollHeight;
  }

  function renderChatView() {
    contentArea.textContent = "";
    const theme = config?.theme_color || "#2563eb";

    msgBodyEl = document.createElement("div");
    msgBodyEl.className = "rd-body";
    typingEl = document.createElement("div");
    typingEl.className = "rd-typing";

    const foot = document.createElement("form");
    foot.className = "rd-foot";
    const input = document.createElement("input");
    input.className = "rd-input";
    input.placeholder = "Type a message...";
    input.maxLength = 2000;
    const sendBtn = document.createElement("button");
    sendBtn.className = "rd-btn";
    sendBtn.style.background = theme;
    sendBtn.type = "submit";
    sendBtn.textContent = "Send";

    let typingSent = false;
    input.addEventListener("input", () => {
      if (!ws || ws.readyState !== WebSocket.OPEN) return;
      if (!typingSent) {
        typingSent = true;
        ws.send(JSON.stringify({ type: "typing", is_typing: true }));
      }
      if (typingTimer) window.clearTimeout(typingTimer);
      typingTimer = window.setTimeout(() => {
        typingSent = false;
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "typing", is_typing: false }));
        }
      }, 1500);
    });

    foot.addEventListener("submit", (e) => {
      e.preventDefault();
      const text = input.value.trim();
      if (!text || !ws || ws.readyState !== WebSocket.OPEN) return;
      const clientMsgId = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      ws.send(JSON.stringify({ type: "message.send", body: text, client_msg_id: clientMsgId }));
      input.value = "";
    });

    foot.append(input, sendBtn);
    contentArea.append(msgBodyEl, typingEl, foot);
    renderMessages();
  }

  function connectWebSocket() {
    if (!visitorToken) return;
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) return;

    const wsBase = apiUrl.replace(/^http/, "ws");
    ws = new WebSocket(`${wsBase}/ws/visitor?token=${encodeURIComponent(visitorToken)}`);

    ws.onopen = () => {
      subEl.textContent = "Online · Replies in minutes";
      ws?.send(JSON.stringify({ type: "sync", after_seq: lastSeq }));
    };

    ws.onmessage = (ev) => {
      try {
        const data = JSON.parse(ev.data);
        if (data.type === "sync.messages" && Array.isArray(data.messages)) {
          for (const m of data.messages) addMessage(m);
        } else if (data.type === "message.new" || data.type === "message.ack") {
          if (data.message) addMessage(data.message);
        } else if (data.type === "typing" && data.sender_type === "staff" && typingEl) {
          typingEl.textContent = data.is_typing ? `${data.sender_name || "Agent"} is typing...` : "";
        } else if (data.type === "error" && typingEl) {
          typingEl.textContent = data.detail || "Unable to send message";
        }
      } catch {
        // ignore malformed frames
      }
    };

    ws.onclose = () => {
      subEl.textContent = "Reconnecting...";
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      reconnectTimer = window.setTimeout(connectWebSocket, 2000);
    };
  }

  function renderPreChatForm() {
    if (!config) return;
    contentArea.textContent = "";
    const theme = config.theme_color || "#2563eb";

    if (!config.is_enabled) {
      const notice = document.createElement("div");
      notice.className = "rd-notice";
      notice.textContent = "This chat inbox is currently offline.";
      contentArea.appendChild(notice);
      return;
    }

    const form = document.createElement("form");
    form.className = "rd-form";

    const intro = document.createElement("div");
    intro.className = "rd-msg staff";
    intro.textContent = config.greeting_message;
    form.appendChild(intro);

    const inputs: Record<string, HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement> = {};
    if (config.prechat_enabled) {
      for (const f of config.prechat_fields) {
        const wrap = document.createElement("div");
        const label = document.createElement("label");
        label.className = "rd-label";
        label.textContent = f.required ? `${f.label} *` : f.label;
        wrap.appendChild(label);

        let el: HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement;
        if (f.type === "textarea") {
          el = document.createElement("textarea");
          el.rows = 3;
        } else if (f.type === "dropdown") {
          const sel = document.createElement("select");
          const emptyOpt = document.createElement("option");
          emptyOpt.value = "";
          emptyOpt.textContent = "Select...";
          sel.appendChild(emptyOpt);
          for (const opt of f.options || []) {
            const o = document.createElement("option");
            o.value = opt;
            o.textContent = opt;
            sel.appendChild(o);
          }
          el = sel;
        } else {
          const inp = document.createElement("input");
          inp.type = f.type === "email" ? "email" : f.type === "phone" ? "tel" : "text";
          el = inp;
        }
        el.className = "rd-field";
        el.required = f.required;
        inputs[f.id] = el;
        wrap.appendChild(el);
        form.appendChild(wrap);
      }
    }

    const errEl = document.createElement("div");
    errEl.className = "rd-err";
    form.appendChild(errEl);

    const startBtn = document.createElement("button");
    startBtn.type = "submit";
    startBtn.className = "rd-btn";
    startBtn.style.background = theme;
    startBtn.textContent = "Start Chat";
    form.appendChild(startBtn);

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      errEl.textContent = "";
      const answers: Record<string, string> = {};
      for (const [id, el] of Object.entries(inputs)) {
        answers[id] = el.value.trim();
      }
      try {
        const res = await fetch(`${apiUrl}/api/widget/session`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ widget_key: widgetKey, answers }),
        });
        const data = await res.json();
        if (!res.ok) {
          errEl.textContent = data.detail || "Unable to start chat";
          return;
        }
        visitorToken = data.visitor_token;
        conversationId = data.conversation_id;
        try {
          localStorage.setItem(storageKey, JSON.stringify({ visitorToken, conversationId }));
        } catch {
          // ignore
        }
        renderChatView();
        connectWebSocket();
      } catch {
        errEl.textContent = "Network error. Please try again.";
      }
    });

    contentArea.appendChild(form);
  }

  async function initWidget() {
    try {
      const res = await fetch(`${apiUrl}/api/widget/config?widget_key=${encodeURIComponent(widgetKey)}`);
      if (!res.ok) {
        contentArea.textContent = "";
        const notice = document.createElement("div");
        notice.className = "rd-notice";
        notice.textContent = "Chat unavailable on this origin.";
        contentArea.appendChild(notice);
        return;
      }
      config = await res.json();
      if (config) {
        titleEl.textContent = config.name;
        head.style.background = config.theme_color || "#2563eb";
        launcher.style.background = config.theme_color || "#2563eb";
      }
      if (visitorToken) {
        renderChatView();
        connectWebSocket();
      } else {
        renderPreChatForm();
      }
    } catch {
      // ignore
    }
  }

  launcher.addEventListener("click", () => {
    isOpen = !isOpen;
    box.classList.toggle("open", isOpen);
    if (isOpen) initWidget();
  });

  closeBtn.addEventListener("click", () => {
    isOpen = false;
    box.classList.remove("open");
  });
})();
