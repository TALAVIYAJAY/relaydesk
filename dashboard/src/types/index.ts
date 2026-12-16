export interface User {
  id: string;
  email: string;
  name: string;
  role: "admin" | "agent";
  is_active: boolean;
  all_inboxes: boolean;
  status: "online" | "busy" | "offline";
  max_open_chats: number;
  inbox_ids: string[];
}

export interface PreChatField {
  id: string;
  label: string;
  type: "text" | "email" | "phone" | "dropdown" | "textarea";
  required: boolean;
  options: string[];
}

export interface Inbox {
  id: string;
  name: string;
  website_url: string;
  allowed_origins: string[];
  greeting_message: string;
  theme_color: string;
  auto_assign: boolean;
  is_enabled: boolean;
  prechat_enabled: boolean;
  prechat_fields: PreChatField[];
  widget_key: string;
  snippet: string;
  created_at: string;
}

export interface Message {
  id: string;
  conversation_id: string;
  seq: number;
  sender_type: "visitor" | "staff" | "system";
  sender_id: string | null;
  sender_name: string;
  body: string;
  client_msg_id: string | null;
  event_type: string | null;
  created_at: string;
}

export interface Conversation {
  id: string;
  inbox_id: string;
  assigned_agent_id: string | null;
  assigned_agent_name: string | null;
  visitor_name: string | null;
  visitor_email: string | null;
  prechat_answers: Record<string, string>;
  status: "open" | "pending" | "resolved";
  last_seq: number;
  unread_staff_count: number;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}
