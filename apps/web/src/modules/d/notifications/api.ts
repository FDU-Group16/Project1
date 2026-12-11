// D-03-02 站内信接口（D 服务，浏览器经 /api/d/api/v1/… 访问）。
import { request } from '../../../shared/api/client';

export type NotificationItem = {
  id: string;
  category: string;
  title: string;
  body: string;
  link: string | null;
  sourceSystem: 'D' | 'M1' | 'M2' | 'M3';
  sourceRef: string | null;
  createdAt: string;
  readAt: string | null;
};

export const notificationsApi = {
  list: (unreadOnly: boolean, offset: number, limit = 20) =>
    request<{ items: NotificationItem[]; total: number }>('d', `/api/v1/notifications?unreadOnly=${unreadOnly}&offset=${offset}&limit=${limit}`),
  markRead: (id: string) =>
    request<{ id: string; readAt: string }>('d', `/api/v1/notifications/${encodeURIComponent(id)}/read`, { method: 'POST' }),
  markAllRead: () => request<{ updated: number }>('d', '/api/v1/notifications/read-all', { method: 'POST' }),
};
