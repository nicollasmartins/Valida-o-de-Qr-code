/** Validação local de JWT/QR: expiração e assinatura Ed25519 quando disponível.
 *
 * A validação definitiva continua server-side. A chave pública é buscada em
 * /api/v1/credentials/public-key e guardada em localStorage para o modo
 * offline (troca de endpoint / contingência LAN — ARCHITECTURE §7, §10–11).
 */

import { getEndpoint } from "../api/client";

const PUBLIC_KEY_KEY = "checkin.api.public_key";
const TIMEOUT_MS = 1500;

interface JwtPayload {
  exp?: number;
}

export function decodeJwtPayload(token: string): JwtPayload | null {
  try {
    const part = token.split(".")[1];
    if (!part) {
      return null;
    }
    return JSON.parse(bytesToText(base64UrlBytes(part))) as JwtPayload;
  } catch {
    return null;
  }
}

export function isTokenFresh(token: string | null): boolean {
  if (!token) {
    return false;
  }
  const payload = decodeJwtPayload(token);
  if (!payload || typeof payload.exp !== "number") {
    return false;
  }
  return payload.exp > Math.floor(Date.now() / 1000);
}

function base64UrlBytes(value: string): Uint8Array {
  const normalized = value.replace(/-/g, "+").replace(/_/g, "/");
  const padded = normalized.padEnd(Math.ceil(normalized.length / 4) * 4, "=");
  const binary = atob(padded);
  return Uint8Array.from(binary, (char) => char.charCodeAt(0));
}

function bytesToText(bytes: Uint8Array): string {
  return new TextDecoder().decode(bytes);
}

function pemToDer(pem: string): Uint8Array {
  return base64UrlBytes(pem.replace(/-----[^-]+-----/g, "").replace(/\s+/g, ""));
}

/** WebCrypto exige ArrayBuffer com buffer não-compartilhável (TS 5.8). */
function asArrayBuffer(value: Uint8Array): ArrayBuffer {
  return value.buffer.slice(
    value.byteOffset,
    value.byteOffset + value.byteLength,
  ) as ArrayBuffer;
}

export async function refreshPublicKey(): Promise<string | null> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), TIMEOUT_MS);
  try {
    const response = await fetch(
      `${getEndpoint()}/api/v1/credentials/public-key`,
      { signal: controller.signal },
    );
    if (!response.ok) {
      return localStorage.getItem(PUBLIC_KEY_KEY);
    }
    const pem = (await response.text()).trim();
    if (pem) {
      localStorage.setItem(PUBLIC_KEY_KEY, pem);
    }
    return pem || localStorage.getItem(PUBLIC_KEY_KEY);
  } catch {
    return localStorage.getItem(PUBLIC_KEY_KEY);
  } finally {
    window.clearTimeout(timer);
  }
}

/** null = navegador sem Ed25519 (não é possível afirmar validade localmente). */
export async function verifyEd25519(
  pem: string,
  signature: Uint8Array,
  data: Uint8Array,
): Promise<boolean | null> {
  if (!globalThis.crypto?.subtle) {
    return null;
  }
  try {
    const key = await crypto.subtle.importKey(
      "spki",
      asArrayBuffer(pemToDer(pem)),
      { name: "Ed25519" },
      false,
      ["verify"],
    );
    return await crypto.subtle.verify(
      "Ed25519",
      key,
      asArrayBuffer(signature),
      asArrayBuffer(data),
    );
  } catch (error) {
    // Sem suporte a Ed25519 a validação continua server-side; chave corrompida
    // é reprovada localmente.
    if (error instanceof DOMException && error.name === "NotSupportedError") {
      return null;
    }
    return false;
  }
}

export async function verifyTokenSignature(token: string): Promise<boolean> {
  const pem = localStorage.getItem(PUBLIC_KEY_KEY);
  if (!pem) {
    return true;
  }
  const parts = token.split(".");
  if (parts.length !== 3) {
    return false;
  }
  return (
    (await verifyEd25519(
      pem,
      base64UrlBytes(parts[2]),
      new TextEncoder().encode(`${parts[0]}.${parts[1]}`),
    )) !== false
  );
}
