/** Fila offline de check-in (LGPD: só UUID opaco do QR + sessão + itens).
 *
 * Usada quando verify/presence/conformity falham por rede (status 0). Nada é
 * enviado automaticamente para outro endpoint: a sincronização usa o endpoint
 * vigente e o token de staff atual, e o backend revalida QR/revogação/exp.
 */

import { apiFetch } from "./client";
import type { ApiResult, ConformityItems, ConformityResponse, PresenceResponse } from "../types";

const QUEUE_KEY = "checkin.offline.queue";
const MAX_ITEMS = 200;

export interface QueuedOperation {
  id: string;
  kind: "presence" | "conformity";
  path: "/api/v1/checkin/presence" | "/api/v1/checkin/conformity";
  body: Record<string, unknown>;
  createdAt: string;
}

function read(): QueuedOperation[] {
  try {
    const raw = localStorage.getItem(QUEUE_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? (parsed as QueuedOperation[]) : [];
  } catch {
    return [];
  }
}

function write(items: QueuedOperation[]): void {
  localStorage.setItem(QUEUE_KEY, JSON.stringify(items.slice(-MAX_ITEMS)));
}

function newId(): string {
  return globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`;
}

export function queuedCount(): number {
  return read().length;
}

export function enqueuePresence(body: {
  qr_text: string;
  session_id: number;
}): QueuedOperation {
  const item: QueuedOperation = {
    id: newId(),
    kind: "presence",
    path: "/api/v1/checkin/presence",
    body: { ...body },
    createdAt: new Date().toISOString(),
  };
  write([...read(), item]);
  return item;
}

export function enqueueConformity(body: {
  qr_text: string;
  session_id: number;
  result: "pass" | "fail";
  items: ConformityItems;
  notes: string;
}): QueuedOperation {
  const item: QueuedOperation = {
    id: newId(),
    kind: "conformity",
    path: "/api/v1/checkin/conformity",
    body: { ...body },
    createdAt: new Date().toISOString(),
  };
  write([...read(), item]);
  return item;
}

export interface FlushResult {
  sent: number;
  rejected: number;
  remaining: number;
}

let flushing = false;

/** Reenvia na ordem; 401 mantém a fila (staff precisa logar novamente). */
export async function flushQueue(): Promise<FlushResult> {
  if (flushing) {
    return { sent: 0, rejected: 0, remaining: queuedCount() };
  }
  flushing = true;
  try {
    let sent = 0;
    let rejected = 0;
    for (const item of read()) {
      const result: ApiResult = await apiFetch(item.path, {
        method: "POST",
        body: item.body,
        auth: true,
      });
      if (result.ok) {
        write(read().filter((queued) => queued.id !== item.id));
        sent += 1;
      } else if (result.status === 401) {
        break;
      } else if (result.status !== 0) {
        // Erro de domínio (QR revogado/expirado, duplicata): descarta para não
        // travar a fila; o servidor já aplicou a decisão definitiva.
        write(read().filter((queued) => queued.id !== item.id));
        rejected += 1;
      }
    }
    return { sent, rejected, remaining: queuedCount() };
  } finally {
    flushing = false;
  }
}

/** Respostas sintéticas para a UI quando a operação ficou enfileirada. */
export function queuedPresence(tokenId: string): PresenceResponse {
  return {
    checkin_id: 0,
    duplicate: false,
    subject_type: "pending",
    subject_id: 0,
    uuid: tokenId,
    last_seen_at: new Date().toISOString(),
    queued: true,
  };
}

export function queuedConformity(): ConformityResponse {
  return {
    check_id: 0,
    vehicle_id: 0,
    result: "pending",
    conformity_status: "pending",
    checked_at: new Date().toISOString(),
    queued: true,
  };
}
