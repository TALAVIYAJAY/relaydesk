import axios from "axios";
import type { Conversation, Inbox, Message, User } from "@/types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost").replace(/\/$/, "");

export const api = axios.create({
  baseURL: API_URL,
  headers: { "Content-Type": "application/json" },
});

api.interceptors.request.use((config) => {
  if (typeof window !== "undefined") {
    const token = localStorage.getItem("rd_token");
    if (token) config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

export const authApi = {
  login: async (email: string, password: string) => {
    const { data } = await api.post<{ access_token: string; user: User }>("/api/auth/login", { email, password });
    return data;
  },
  me: async () => {
    const { data } = await api.get<User>("/api/auth/me");
    return data;
  },
};

export const inboxApi = {
  listAll: async () => (await api.get<Inbox[]>("/api/inboxes")).data,
  listAccessible: async () => (await api.get<Inbox[]>("/api/inboxes/accessible")).data,
  create: async (payload: Partial<Inbox>) => (await api.post<Inbox>("/api/inboxes", payload)).data,
  update: async (id: string, payload: Partial<Inbox>) => (await api.patch<Inbox>(`/api/inboxes/${id}`, payload)).data,
  remove: async (id: string) => api.delete(`/api/inboxes/${id}`),
};

export const agentApi = {
  list: async () => (await api.get<User[]>("/api/agents")).data,
  assignable: async (inboxId: string) =>
    (await api.get<User[]>("/api/agents/assignable", { params: { inbox_id: inboxId } })).data,
  create: async (payload: {
    email: string;
    password: string;
    name: string;
    all_inboxes: boolean;
    inbox_ids: string[];
    max_open_chats: number;
  }) => (await api.post<User>("/api/agents", payload)).data,
  update: async (id: string, payload: Record<string, unknown>) =>
    (await api.patch<User>(`/api/agents/${id}`, payload)).data,
  remove: async (id: string) => api.delete(`/api/agents/${id}`),
  setMyStatus: async (status: "online" | "busy" | "offline") =>
    (await api.patch<User>("/api/agents/me/status", { status })).data,
};

export const conversationApi = {
  list: async (params: { view: "mine" | "unassigned" | "all"; inbox_id?: string; status?: string }) =>
    (await api.get<Conversation[]>("/api/conversations", { params })).data,
  get: async (id: string) =>
    (await api.get<{ conversation: Conversation; messages: Message[] }>(`/api/conversations/${id}`)).data,
  sendMessage: async (id: string, body: string, client_msg_id: string) =>
    (await api.post<Message>(`/api/conversations/${id}/messages`, { body, client_msg_id })).data,
  markRead: async (id: string) => api.post(`/api/conversations/${id}/read`),
  transfer: async (id: string, target_user_id: string, note?: string) =>
    (await api.post<Conversation>(`/api/conversations/${id}/transfer`, { target_user_id, note })).data,
  updateStatus: async (id: string, status: "open" | "pending" | "resolved") =>
    (await api.patch<Conversation>(`/api/conversations/${id}/status`, { status })).data,
};
