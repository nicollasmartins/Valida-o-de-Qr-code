/** Verificação offline do QR MRP1 (sem PII, sem DB).
 *
 * Espelha `backend/apps/credentials/services/signing.py`: JSON canônico com
 * chaves ordenadas e assinatura Ed25519 sobre esses bytes. Não substitui a
 * verificação server-side (revogação/sujeito só existem no banco) — habilita
 * apenas o modo "Token válido" + fila de sincronização quando a rede cai.
 */

import { refreshPublicKey, verifyEd25519 } from "./auth/jwt";

const QR_MATCHER = /^MRP1\.([A-Za-z0-9_-]+)\.([A-Za-z0-9_-]+)$/;
const QR_VERSION = 1;

export interface LocalQrResult {
  subjectType: "member" | "vehicle";
  tokenId: string;
}

function base64UrlBytes(value: string): Uint8Array {
  const normalized = value.replace(/-/g, "+").replace(/_/g, "/");
  const padded = normalized.padEnd(Math.ceil(normalized.length / 4) * 4, "=");
  const binary = atob(padded);
  return Uint8Array.from(binary, (char) => char.charCodeAt(0));
}

function canonicalJson(payload: Record<string, unknown>): Uint8Array {
  const sorted: Record<string, unknown> = {};
  for (const key of Object.keys(payload).sort()) {
    sorted[key] = payload[key];
  }
  return new TextEncoder().encode(JSON.stringify(sorted));
}

/** Válido apenas se assinatura, versão, janela de tempo e tipo estiverem íntegros. */
export async function verifyQrLocally(qrText: string): Promise<LocalQrResult | null> {
  const match = QR_MATCHER.exec(qrText);
  if (!match) {
    return null;
  }
  let payload: Record<string, unknown>;
  try {
    payload = JSON.parse(new TextDecoder().decode(base64UrlBytes(match[1])));
  } catch {
    return null;
  }
  if (payload === null || typeof payload !== "object" || Array.isArray(payload)) {
    return null;
  }

  const now = Math.floor(Date.now() / 1000);
  const iat = payload.iat;
  const exp = payload.exp;
  if (
    payload.v !== QR_VERSION ||
    (payload.k !== "m" && payload.k !== "v") ||
    typeof payload.ti !== "string" ||
    typeof iat !== "number" ||
    !Number.isInteger(iat) ||
    iat > now + 300 ||
    typeof exp !== "number" ||
    !Number.isInteger(exp) ||
    exp <= now
  ) {
    return null;
  }

  const pem =
    localStorage.getItem("checkin.api.public_key") ?? (await refreshPublicKey());
  if (!pem) {
    return null;
  }
  const signature = base64UrlBytes(match[2]);
  if (signature.length !== 64) {
    return null;
  }
  const valid = await verifyEd25519(pem, signature, canonicalJson(payload));
  if (valid !== true) {
    return null;
  }
  return {
    subjectType: payload.k === "m" ? "member" : "vehicle",
    tokenId: payload.ti,
  };
}
