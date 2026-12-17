import { request } from '../../../shared/api/client';

export interface AuditActor {
  type: 'USER' | 'SYSTEM' | 'SERVICE';
  id: string;
  displayName?: string | null;
}

export interface AuditTarget {
  type: string;
  id: string;
  code?: string | null;
}

export interface AuditEvent {
  eventId: string;
  occurredAt: string;
  sourceSystem: 'D' | 'M1' | 'M2' | 'M3';
  actor: AuditActor;
  action: string;
  target: AuditTarget;
  result: 'SUCCESS' | 'FAILURE';
  detail: Record<string, unknown>;
  traceId?: string | null;
  receivedAt: string;
}

export interface AuditEventPage {
  items: AuditEvent[];
  total: number;
  offset: number;
  limit: number;
}

export interface AuditQuery {
  sourceSystem?: string;
  action?: string;
  actorId?: string;
  targetType?: string;
  targetId?: string;
  result?: string;
  from?: string;
  to?: string;
  offset?: number;
  limit?: number;
}

export function listAuditEvents(query: AuditQuery) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && String(value).trim() !== '') {
      params.set(key, String(value).trim());
    }
  }
  const suffix = params.toString() ? `?${params.toString()}` : '';
  return request<AuditEventPage>('d', `/api/v1/audit-events${suffix}`);
}
