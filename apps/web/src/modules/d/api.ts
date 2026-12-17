import { request, jsonBody } from '../../shared/api/client';
export const roomTypes = { STUDY_ROOM: '自习室', CLASSROOM: '教室', LECTURE_HALL: '报告厅', OTHER: '其他' };
export const facilityLabels = { PROJECTOR: '投影仪', AIR_CONDITIONER: '空调', WHITEBOARD: '白板', MICROPHONE: '麦克风', COMPUTER: '电脑' };
export const socketLabels = { NONE: '无插座', FIXED: '固定插座', RAIL: '导轨插座' };
export type RoomType = keyof typeof roomTypes;
export type Facility = keyof typeof facilityLabels;
export type SocketType = keyof typeof socketLabels;

export interface Room {
  id: string;
  code: string;
  name: string;
  building: string;
  floor: number;
  roomType: RoomType;
  capacity: number;
  seatReservable: boolean;
  roomReservable: boolean;
  facilities: Facility[];
  departmentId: string | null;
  openHour: number;
  closeHour: number;
  weekdays: number[];
  active: boolean;
  retired: boolean;
}

export interface Seat {
  id: string;
  roomId: string;
  number: string;
  socketType: SocketType;
  hasSocket: boolean;
  active: boolean;
  retired: boolean;
}

export type RoomInput = Omit<Room, 'id' | 'retired'>;
export type RoomUpdate = Partial<Omit<RoomInput, 'code'>>;
export type SeatInput = Pick<Seat, 'number' | 'socketType' | 'active'>;
export const weekdays = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'];
export const dApi = {
  rooms: () => request<{ items: Room[] }>('d', '/api/v1/rooms'),
  room: (id: string) => request<Room>('d', `/api/v1/rooms/${encodeURIComponent(id)}`),
  createRoom: (value: RoomInput) => request<Room>('d', '/api/v1/rooms', { method: 'POST', body: jsonBody(value) }),
  updateRoom: (id: string, value: RoomUpdate) => request<Room>('d', `/api/v1/rooms/${encodeURIComponent(id)}`, { method: 'PATCH', body: jsonBody(value) }),
  retireRoom: (id: string) => request<Room>('d', `/api/v1/rooms/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  seats: (roomId: string) => request<{ items: Seat[] }>('d', `/api/v1/rooms/${encodeURIComponent(roomId)}/seats`),
  createSeat: (roomId: string, value: SeatInput) => request<Seat>('d', `/api/v1/rooms/${encodeURIComponent(roomId)}/seats`, { method: 'POST', body: jsonBody(value) }),
  updateSeat: (id: string, value: Partial<SeatInput>) => request<Seat>('d', `/api/v1/seats/${encodeURIComponent(id)}`, { method: 'PATCH', body: jsonBody(value) }),
  retireSeat: (id: string) => request<Seat>('d', `/api/v1/seats/${encodeURIComponent(id)}`, { method: 'DELETE' }),
};
