/** Leitura de QR: câmera → verify → presence (POST /api/v1/checkin/*).
 *
 * Sem rede, a assinatura Ed25519 é conferida localmente e a presença fica na
 * fila de sincronização; o backend revalida tudo no reenvio (ARCHITECTURE §7).
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { Html5Qrcode } from "html5-qrcode";
import { useNavigate } from "react-router-dom";
import { apiFetch, errorMessage } from "../api/client";
import {
  enqueuePresence,
  flushQueue,
  queuedCount,
  queuedPresence,
} from "../api/offlineQueue";
import { refreshPublicKey } from "../auth/jwt";
import { useAuth } from "../auth/AuthContext";
import { formatDateTime } from "../format";
import { verifyQrLocally } from "../qr";
import type {
  PresenceResponse,
  Session,
  VerifyResponse,
} from "../types";

type ScanPhase = "idle" | "scanning" | "verifying" | "confirmed" | "error";

export default function ScanPage() {
  const { logout } = useAuth();
  const navigate = useNavigate();

  const [phase, setPhase] = useState<ScanPhase>("idle");
  const [sessions, setSessions] = useState<Session[]>([]);
  const [sessionId, setSessionId] = useState<number | null>(() => {
    const stored = Number(localStorage.getItem("checkin.session.id"));
    return Number.isInteger(stored) && stored > 0 ? stored : null;
  });
  const [qrText, setQrText] = useState("");
  const [verify, setVerify] = useState<VerifyResponse | null>(null);
  const [presence, setPresence] = useState<PresenceResponse | null>(null);
  const [message, setMessage] = useState("");
  const [cameraError, setCameraError] = useState(false);
  const [queueCount, setQueueCount] = useState(() => queuedCount());

  const scannerRef = useRef<Html5Qrcode | null>(null);
  const sessionIdRef = useRef<number | null>(sessionId);
  const phaseRef = useRef<ScanPhase>("idle");

  const setPhaseBoth = useCallback((next: ScanPhase) => {
    phaseRef.current = next;
    setPhase(next);
  }, []);

  const refreshQueueCount = useCallback(() => setQueueCount(queuedCount()), []);

  useEffect(() => {
    sessionIdRef.current = sessionId;
  }, [sessionId]);

  const handleUnauthorized = useCallback(() => {
    logout();
    navigate("/login", { replace: true });
  }, [logout, navigate]);

  const loadSessions = useCallback(async () => {
    const result = await apiFetch<Session[]>("/api/v1/sessions?status=open", {
      auth: true,
    });
    if (result.status === 401) {
      handleUnauthorized();
      return;
    }
    if (result.ok && result.data && result.data.length > 0) {
      setSessions(result.data);
      const current = sessionIdRef.current;
      const selected = result.data.find((session) => session.id === current) ?? result.data[0];
      setSessionId(selected.id);
      sessionIdRef.current = selected.id;
      localStorage.setItem("checkin.session.id", String(selected.id));
    } else if (sessionIdRef.current === null) {
      setSessionId(1);
      sessionIdRef.current = 1;
    }
  }, [handleUnauthorized]);

  useEffect(() => {
    void loadSessions();
    void refreshPublicKey();
  }, [loadSessions]);

  const stopScanner = useCallback(async () => {
    const scanner = scannerRef.current;
    scannerRef.current = null;
    if (!scanner) {
      return;
    }
    try {
      await scanner.stop();
    } catch {
      // câmera já parada ou nunca iniciada
    }
    try {
      scanner.clear();
    } catch {
      // sem elemento DOM a limpar
    }
  }, []);

  // Garante que a câmera é liberada ao sair da página.
  useEffect(() => {
    return () => {
      void stopScanner();
    };
  }, [stopScanner]);

  const handleDecode = useCallback(async (decodedText: string) => {
    if (
      phaseRef.current === "verifying" ||
      phaseRef.current === "confirmed"
    ) {
      return;
    }
    if (sessionIdRef.current === null) {
      setMessage("Selecione uma sessão antes de iniciar a leitura.");
      setPhaseBoth("error");
      return;
    }
    await stopScanner();
    setQrText(decodedText);
    setPhaseBoth("verifying");

    const result = await apiFetch<VerifyResponse>("/api/v1/checkin/verify", {
      method: "POST",
      body: { qr_text: decodedText, session_id: sessionIdRef.current },
      auth: true,
    });
    if (result.status === 401) {
      handleUnauthorized();
      return;
    }
    if (result.status === 0) {
      const local = await verifyQrLocally(decodedText);
      if (!local) {
        setMessage(
          "Sem servidor e não foi possível validar a assinatura do QR localmente.",
        );
        setPhaseBoth("error");
        return;
      }
      setVerify({
        valid: true,
        subject_type: local.subjectType,
        subject_id: 0,
        token_id: local.tokenId,
        offline: true,
      });
      setPhaseBoth("confirmed");
      return;
    }
    if (!result.ok || !result.data?.valid) {
      setMessage(errorMessage(result));
      setPhaseBoth("error");
      return;
    }
    setVerify(result.data);
    setPhaseBoth("confirmed");
  }, [handleUnauthorized, setPhaseBoth, stopScanner]);

  const beginScanner = useCallback(async () => {
    if (scannerRef.current || !document.getElementById("qr-reader")) {
      return;
    }
    try {
      const scanner = new Html5Qrcode("qr-reader");
      scannerRef.current = scanner;
      await scanner.start(
        { facingMode: "environment" },
        { fps: 10, qrbox: { width: 250, height: 250 } },
        (decodedText) => {
          void handleDecode(decodedText);
        },
        () => {
          // erros por frame são esperados até um QR ser encontrado
        },
      );
    } catch {
      setCameraError(true);
      setPhaseBoth("error");
    }
  }, [handleDecode, setPhaseBoth]);

  // O container do leitor só existe após o React renderizar a fase "scanning".
  useEffect(() => {
    if (phase === "scanning") {
      void beginScanner();
    }
  }, [phase, beginScanner]);

  const startScanner = useCallback(() => {
    setCameraError(false);
    setMessage("");
    setVerify(null);
    setPresence(null);
    setPhaseBoth("scanning");
  }, [setPhaseBoth]);

  const queuePresence = () => {
    if (sessionIdRef.current === null || !verify) {
      return;
    }
    enqueuePresence({
      qr_text: qrText,
      session_id: sessionIdRef.current,
    });
    setPresence(queuedPresence(verify.token_id));
    refreshQueueCount();
    setPhaseBoth("confirmed");
  };

  const confirmPresence = async () => {
    if (!qrText || sessionIdRef.current === null) {
      return;
    }
    setMessage("");
    setPhaseBoth("verifying");
    if (verify?.offline) {
      queuePresence();
      return;
    }
    const result = await apiFetch<PresenceResponse>(
      "/api/v1/checkin/presence",
      {
        method: "POST",
        body: { qr_text: qrText, session_id: sessionIdRef.current },
        auth: true,
      },
    );
    if (result.status === 401) {
      handleUnauthorized();
      return;
    }
    if (result.status === 0) {
      queuePresence();
      return;
    }
    if (!result.ok || !result.data) {
      setMessage(errorMessage(result));
      setPhaseBoth("error");
      return;
    }
    setPresence(result.data);
    setPhaseBoth("confirmed");
  };

  const syncQueue = async () => {
    setMessage("");
    const result = await flushQueue();
    refreshQueueCount();
    if (result.sent === 0 && result.remaining > 0) {
      setMessage(
        "Não foi possível sincronizar. Confira a conexão e o login do fiscal.",
      );
      return;
    }
    setMessage(
      `${result.sent} presença(s) sincronizada(s); ${result.rejected} rejeitada(s) pelo servidor.`,
    );
  };

  const cancelScan = async () => {
    await stopScanner();
    setPhaseBoth("idle");
  };

  return (
    <div className="page">
      <h2>Leitura de QR</h2>

      {phase === "idle" && (
        <div className="card">
          <div className="field">
            <label htmlFor="scan-session">Sessão do evento</label>
            <select
              id="scan-session"
              value={sessionId ?? ""}
              onChange={(event) =>
                setSessionId(
                  event.target.value ? Number(event.target.value) : null,
                )
              }
            >
              {sessions.length > 0 ? (
                sessions.map((session) => (
                  <option key={session.id} value={session.id}>
                    {session.name}
                  </option>
                ))
              ) : (
                <option value={1}>Sessão 1</option>
              )}
            </select>
            {sessions.length === 0 && (
              <p className="hint">
                Nenhuma sessão aberta encontrada; usando a sessão padrão.
              </p>
            )}
          </div>

          <button
            type="button"
            className="primary-button"
            disabled={sessionId === null}
            onClick={() => void startScanner()}
          >
            Iniciar leitura
          </button>

          <div className="row-actions">
            <p className="hint">
              {queueCount > 0
                ? `${queueCount} presença(s) aguardando sincronização.`
                : "Fila de offline vazia."}
            </p>
            <button
              type="button"
              className="ghost-button"
              disabled={queueCount === 0}
              onClick={() => void syncQueue()}
            >
              Sincronizar fila
            </button>
          </div>
          {message && <p className="hint">{message}</p>}
        </div>
      )}

      {phase === "scanning" && (
        <div className="card">
          <div id="qr-reader" className="qr-reader" aria-label="Leitor de QR Code" />
          <p className="hint">Aponte a câmera para o QR da credencial ou do chassi.</p>
          <button
            type="button"
            className="ghost-button"
            onClick={() => void cancelScan()}
          >
            Cancelar
          </button>
        </div>
      )}

      {phase === "verifying" && (
        <div className="card status-card" role="status" aria-live="polite">
          <span className="spinner" aria-hidden="true" />
          <p>Verificando QR…</p>
        </div>
      )}

      {phase === "confirmed" && verify && (
        <div className="card">
          {verify.offline ? (
            <>
              <p className="badge badge-ok">Token válido (offline)</p>
              <p className="hint">
                Assinatura conferida no aparelho. Nome, equipe e revogação só
                podem ser conferidos quando o servidor voltar.
              </p>
            </>
          ) : verify.subject_type === "member" ? (
            <>
              <p className="badge badge-ok">Participante confirmado</p>
              <h3>{verify.member?.name}</h3>
              <dl className="details">
                <div>
                  <dt>Equipe</dt>
                  <dd>{verify.member?.team}</dd>
                </div>
                <div>
                  <dt>Função</dt>
                  <dd>{verify.member?.role === "leader" ? "Líder" : "Integrante"}</dd>
                </div>
              </dl>
            </>
          ) : (
            <>
              <p className="badge badge-ok">Veículo confirmado</p>
              <h3>{verify.vehicle?.name}</h3>
              <dl className="details">
                <div>
                  <dt>Equipe</dt>
                  <dd>{verify.vehicle?.team}</dd>
                </div>
                <div>
                  <dt>Conformidade</dt>
                  <dd>
                    {verify.vehicle?.conformity_status === "pass"
                      ? "Aprovado"
                      : verify.vehicle?.conformity_status === "fail"
                        ? "Reprovado"
                        : "Não avaliado"}
                  </dd>
                </div>
              </dl>
            </>
          )}

          {presence ? (
            <>
              <p
                className={
                  presence.queued
                    ? "notice"
                    : presence.duplicate
                      ? "notice"
                      : "success"
                }
                role="status"
              >
                {presence.queued
                  ? "Presença enfileirada; será enviada ao servidor na sincronização."
                  : presence.duplicate
                    ? "Presença já registrada anteriormente nesta sessão."
                    : "Presença registrada com sucesso."}
              </p>
              <dl className="details">
                <div>
                  <dt>Horário</dt>
                  <dd>{formatDateTime(presence.last_seen_at)}</dd>
                </div>
              </dl>
            </>
          ) : (
            <button
              type="button"
              className="primary-button"
              onClick={() => void confirmPresence()}
            >
              Registrar presença
            </button>
          )}

          <div className="row-actions">
            <button
              type="button"
              className="ghost-button"
              onClick={() => void startScanner()}
            >
              Escanear novamente
            </button>
          </div>
        </div>
      )}

      {phase === "error" && (
        <div className="card">
          <p className="error" role="alert">
            {cameraError
              ? "Não foi possível acessar a câmera. Verifique as permissões do navegador e use HTTPS."
              : message}
          </p>
          <div className="row-actions">
            <button
              type="button"
              className="primary-button"
              onClick={() => void startScanner()}
            >
              Tentar novamente
            </button>
            <button
              type="button"
              className="ghost-button"
              onClick={() => void cancelScan()}
            >
              Cancelar
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
