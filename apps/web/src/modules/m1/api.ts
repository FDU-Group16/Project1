import { request, jsonBody } from '../../shared/api/client';
export { idempotencyKey } from '../../shared/api/idempotencyKey';
export type SocketFilter = 'ANY' | 'ANY_SOCKET' | 'FIXED' | 'RAIL';
export type SocketType = 'FIXED' | 'RAIL' | 'NONE';
export interface BookingSettings { maxReservationHours: number; bookingHorizonDays: number; maxUpcomingReservations: number }
export interface Seat {
  id: string; roomId: string; roomName: string; number: string; hasSocket: boolean; socketType: SocketType;
  departmentId?: string | null; building?: string; roomCode?: string; openHour?: number; closeHour?: number;
}
export interface SearchRoom {
  id: string; name: string; code: string; building: string; departmentId: string | null;
  active: boolean; retired: boolean; seatReservable: boolean;
}
export interface SearchResult {
  items: Seat[];
  userConflict?: boolean;
  conflict?: Pick<Reservation, 'id' | 'roomName' | 'seatNumber' | 'startsAt' | 'endsAt'>;
}
export interface Reservation { id: string; userId: string; roomId: string; roomName: string; seatId: string; seatNumber: string; startsAt: string; endsAt: string; status: 'RESERVED' | 'CHECKED_IN' | 'CANCELLED' | 'NO_SHOW' | 'COMPLETED'; createdAt: string; checkedInAt: string | null; waiverReason?: 'WAIVED_ROOM_UNDER_REPAIR'; dependencyMode?: string }
export interface Breach { id: string; reservationId: string; reason: string; occurredAt: string; roomId: string; roomName: string; seatId: string; seatNumber: string }
export interface BreachSummary { last30Days: number; total: number }
export interface Counts { reservations: number; checkedIn: number; cancelled: number; noShows: number; reservedHours: number }
export interface Operations { startsAt: string; endsAt: string; totals: Counts; rooms: Array<Counts & { roomId: string; roomName: string; seats: Array<Counts & { seatId: string; seatNumber: string }> }> }
export interface Provenance { id: string; sourceSystem: string; sourceId: string; roomId: string; action: string; createdAt: string; detail: unknown }
export const statusLabel: Record<Reservation['status'], string> = { RESERVED: '待签到', CHECKED_IN: '已签到', CANCELLED: '已取消', NO_SHOW: '未签到', COMPLETED: '已完成' };
export const formatTime = (value: string) => new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(new Date(value));
export const m1Api = {
  seats: (startsAt: string, endsAt: string, socket: SocketFilter, building?: string, roomId?: string, signal?: AbortSignal) => {
    const params = new URLSearchParams({ startsAt, endsAt, socket });
    if (building) params.set('building', building);
    if (roomId) params.set('roomId', roomId);
    return request<SearchResult>('m1', `/api/v1/seats?${params}`, { signal });
  },
  searchRooms: (signal?: AbortSignal) => request<{ items: SearchRoom[] }>('d', '/api/v1/rooms?seatReservable=true', { signal }),
  settings: (signal?: AbortSignal) => request<BookingSettings>('m1', '/api/v1/settings', { signal }),
  updateSettings: (settings: BookingSettings) => request<BookingSettings>('m1', '/api/v1/settings', { method: 'PUT', body: jsonBody(settings) }),
  reserve: (value: { seatId: string; roomId: string; startsAt: string; endsAt: string }, key: string, signal?: AbortSignal) => request<Reservation>('m1', '/api/v1/reservations', { method: 'POST', headers: { 'Idempotency-Key': key }, body: jsonBody(value), signal }),
  reservations: (scope: string, offset = 0) => request<{ items: Reservation[]; total: number }>('m1', `/api/v1/reservations?${new URLSearchParams({ scope, offset: String(offset), limit: '10' })}`),
  reservation: (id: string) => request<Reservation>('m1', `/api/v1/reservations/${encodeURIComponent(id)}`),
  cancel: (id: string) => request<Reservation>('m1', `/api/v1/reservations/${encodeURIComponent(id)}/cancel`, { method: 'POST' }),
  checkIn: (id: string, code: string) => request<Reservation>('m1', `/api/v1/reservations/${encodeURIComponent(id)}/check-in`, { method: 'POST', body: jsonBody({ code }) }),
  checkInCandidate: (roomId: string) => request<Reservation>('m1', '/api/v1/check-in?' + new URLSearchParams({ roomId })),
  checkInByRoom: (roomId: string, code: string) => request<Reservation>('m1', '/api/v1/check-in', { method: 'POST', body: jsonBody({ roomId, code }) }),
  rebook: (id: string, startsAt: string, endsAt: string, key: string) => request<Reservation>('m1', `/api/v1/reservations/${encodeURIComponent(id)}/rebook`, { method: 'POST', headers: { 'Idempotency-Key': key }, body: jsonBody({ startsAt, endsAt }) }),
  breaches: (offset = 0) => request<{ items: Breach[]; total: number }>('m1', `/api/v1/breaches?offset=${offset}&limit=10`),
  breachesSummary: () => request<BreachSummary>('m1', '/api/v1/breaches/summary'),
  operations: (startsAt: string, endsAt: string) => request<Operations>('m1', `/api/v1/operations?${new URLSearchParams({ startsAt, endsAt })}`),
  code: (roomId: string) => request<{ roomId: string; roomName: string; date: string; code: string; expiresAt: string }>('m1', `/api/v1/rooms/${encodeURIComponent(roomId)}/check-in-code`),
  provenance: (roomId: string, offset = 0) => request<{ items: Provenance[]; total: number }>('m1', `/api/v1/rooms/${encodeURIComponent(roomId)}/provenance?offset=${offset}&limit=10`),
};
