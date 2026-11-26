# Runbook de deploy — Projeto 7 (Smart Check-In)

Templates para **Produção (Oracle Cloud ARM)** e **fallback LAN**, sem Docker e sem
systemd. O domínio, IPs, senhas e chaves são **placeholders**: preencha no dia do
deploy e nunca versione `.env`, `secrets/` ou dumps.

## 0. Placeholders

| Placeholder | Onde aparece | Substituir por |
|---|---|---|
| `checkin.example.com` | `Caddyfile.prod`, `env.prod.template` | Domínio público definitivo (decisão aberta §14 da ARCHITECTURE) |
| `192.168.0.30` | `Caddyfile.lan`, `env.lan.template`, scripts CA | IP real do notebook/hotspot na LAN |
| `<GERAR_CHAVE_ALEATORIA>` | `env.prod.template` | Saída de `get_random_secret_key()` |
| `<SENHA_FORTE_DO_BANCO>` / `<SENHA_LOCAL>` | templates `.env` | Senha do Postgres (diferente em prod/LAN) |
| `<SALT_ALEATORIA_COMPARTILHADA>` | templates `.env` | Salt do `AuditLog`, igual nos dois ambientes |
| `API_UPSTREAM=127.0.0.1:8000` | Caddyfiles | Endereço do gunicorn no mesmo host |

## 1. Produção (Oracle Cloud — dia do evento)

1. **DNS:** criar registro `A` de `checkin.example.com` → IP público da VM.
   Aguardar propagação antes de pedir o certificado; o Caddy emite via Let's
   Encrypt automaticamente no primeiro start. Para um link temporário sem
   domínio próprio, use um subdomínio DuckDNS (ex.: `mrp2026.duckdns.org`)
   apontando para o mesmo IP — ver `deploy/GO_LIVE.md`.
2. **Dependências (wheels + hashes):** na VM aarch64/glibc com Python 3.14:

   ```bash
   python3 -m venv backend/.venv
   backend/.venv/bin/pip install --only-binary=:all: --require-hashes \
     -r deploy/requirements.prod.lock.txt
   ```

   O lockfile é específico de **aarch64/glibc/cp314**. Termux/bionic usa
   `backend/requirements.txt` (ADR 13/14). Se qualquer versão mudar, regere o
   lock com `pip download` + `pip hash` e comite o novo arquivo.
3. **Configuração:** copiar `deploy/env.prod.template` → `backend/.env`, trocar
   todos os placeholders, gerar as chaves uma única vez:

   ```bash
   backend/.venv/bin/python backend/scripts/generate_keys.py
   # secrets/ed25519_private.pem fica chmod 600; NUNCA sai da VM por chat/e-mail
   ```

4. **Banco e validação:**

   ```bash
   cd backend
   .venv/bin/python manage.py check
   .venv/bin/python manage.py migrate
   .venv/bin/python manage.py check --deploy --fail-level WARNING
   ```

   Em seguida subir o gunicorn (`bash scripts/run_server.sh`) e validar o Caddy:

   ```bash
   export DOMAIN=checkin.example.com API_UPSTREAM=127.0.0.1:8000 EXTRA_CONNECT_ORIGINS=
   caddy validate --config deploy/Caddyfile.prod --adapter caddyfile
   caddy run --config deploy/Caddyfile.prod --adapter caddyfile
   ```

5. **Smoke test:** abrir `https://checkin.example.com`, checar
   `GET /api/v1/health` (db=ok, signing=ok), câmera com HTTPS e
   `X-Request-ID` na resposta. `DEBUG` permanece `False`.

## 2. Fallback LAN (manhã do evento)

1. Subir o Postgres local: `bash backend/scripts/run_postgres.sh`.
2. **Snapshot Oracle → LAN** (sem systemd, via USB/SCP para as chaves):

   ```bash
   export PROD_DB_NAME=mrp2026 PROD_DB_USER=mrp2026 PROD_DB_PASSWORD=... \
          PROD_DB_HOST=<host-da-oracle> PROD_DB_PORT=5432 PGSSLMODE=verify-full
   export DB_NAME=mrp2026_lan DB_USER=mrp2026_lan DB_PASSWORD=... \
          DB_HOST=127.0.0.1 DB_PORT=5432
   export ED25519_PRIVATE_SRC=<caminho-usb>/ed25519_private.pem \
          ED25519_PUBLIC_SRC=<caminho-usb>/ed25519_public.pem
   bash backend/scripts/bootstrap_lan.sh
   ```

   O script usa `pg_dump -Fc` + `pg_restore --clean --if-exists` e instala as
   chaves com `chmod 600` na privada. Usar o **mesmo** `SECRET_KEY`, salt e par
   Ed25519 da Oracle: JWTs emitidos na nuvem continuam válidos no LAN.

3. **CA interna (pré-requisito não-negociável):** gerar CA e certificado com SAN
   do IP real, instalar `ca.crt` nos 5+ celulares **no ensaio** e testar o
   secure-context da câmera (Android 14+: conferir confiança da CA):

   ```bash
   bash deploy/ca/create-ca.sh
   bash deploy/ca/create-host-cert.sh 'IP:192.168.0.30,DNS:lan.local'
   sudo mkdir -p /etc/caddy/lan
   sudo cp deploy/ca/lan.crt deploy/ca/lan.key /etc/caddy/lan/
   ```

4. **Configuração LAN:** copiar `deploy/env.lan.template` → `backend/.env`,
   ajustar IP/senhas e manter `LAN_INSECURE=0` (a LAN também é HTTPS). Subir
   gunicorn e Caddy:

   ```bash
   export LAN_HOST=192.168.0.30 API_UPSTREAM=127.0.0.1:8000 \
          EXTRA_CONNECT_ORIGINS=https://checkin.example.com
   caddy validate --config deploy/Caddyfile.lan --adapter caddyfile
   caddy run --config deploy/Caddyfile.lan --adapter caddyfile
   ```

5. **Troca manual:** no PWA, `Ajustes` → endpoint do LAN. **Sem auto-failover**:
   o coordenador anuncia e o grupo troca junto (evita split-brain). Badge de
   saúde passivo consulta `/health` a cada 60 s com timeout de 1500 ms.

## 3. Pós-evento — merge idempotente

1. Exportar da origem que operou o check-in (LAN, se houve contingência):

   ```bash
   backend/.venv/bin/python backend/scripts/export_checkins.py \
     --output checkin-merge.json
   ```

   O arquivo usa `CheckIn.uuid` como chave e chaves naturais para sessão e
   sujeito. **Não contém nome/e-mail**, mas contém RA e username do fiscal:
   trate como dados pessoais (fora do git, canal seguro, apagar após o merge).

2. Importar no destino (Oracle) com seca primeiro:

   ```bash
   backend/.venv/bin/python backend/scripts/import_checkins.py \
     checkin-merge.json --dry-run
   backend/.venv/bin/python backend/scripts/import_checkins.py checkin-merge.json
   ```

   UUID repetido ou duplicata lógica `(sessão, sujeito)` é ignorada — nunca
   duplicamos presença.

## 4. LGPD e segurança operacional

- `GET /api/v1/teams/me/export` e `POST /api/v1/teams/me/consent/revoke` estão
  no portal da equipe; a revogação anonimiza e inutiliza os QRs.
- Retenção: `manage.py cleanup_lgpd --dry-run` e depois sem `--dry-run`
  (12 meses → anonimização + QR revogado + limpeza de notas).
- Logs: filtro `PiiScrubber` no Django, JSON filtrado no Caddy (query,
  Authorization, Cookie e Set-Cookie redacionados; **sem body**). Nunca ligar
  `log_credentials`.
- Disco da VM e do notebook criptografado (LUKS/block volume); `secrets/`,
  dumps e `.env` fora do git.
- CSP/HSTS são reforçados no Caddy; Django fornece `nosniff`, `XFO DENY`,
  `Referrer-Policy` e redirect HTTPS quando `DEBUG=False`.
- Verificação final em cada ambiente: `manage.py check --deploy --fail-level
  WARNING`, `GET /api/v1/health`, câmera em dois aparelhos e leitura de um QR
  impresso em papel.

## 5. Códigos de inscrição (antes do evento)

1. **Data do evento:** crie a `EventSession` com a data real. Ela define o cutoff
   de 24 h (`REGISTRATION_CUTOFF_HOURS`); sem sessão futura, o cadastro fica
   aberto sem limite.

   ```bash
   cd backend
   .venv/bin/python manage.py shell -c "from datetime import date; from apps.registry.models import EventSession; EventSession.objects.get_or_create(name='Final', kind='final', date=date(2026, 12, 5), defaults={'status': 'open'})"
   ```

2. **Códigos:** gere uma equipe por grupo participante e exporte os UUIDs:

   ```bash
   .venv/bin/python manage.py create_registration_codes \
     --count 20 --prefix "Equipe 2026" --output media/registration-codes.csv
   ```

   O comando é idempotente: repeti-lo não duplica equipes nem troca códigos.
   Equipes já registradas são ignoradas. O CSV contém
   `team_id,name,registration_code` — **sem senha, nome ou e-mail de pessoa**.
   A senha do portal é escolhida pelo participante no formulário.

3. **Distribuição:** envie a cada equipe apenas o **link do PWA `/register`** e o
   UUID correspondente, por canal seguro. Trate o CSV como confidencial e
   apague-o após a distribuição (`backend/media/` já é ignorado pelo git).

4. **Cadastro:** a equipe abre `/register`, informa o UUID, escolhe a senha,
   preenche 3–5 integrantes (1 líder), o chassi e aceita o termo. Ao final é
   redirecionada para `/team/login`.

## 6. Certificados pós-evento (extensão autorizada ao P7)

O texto original do Projeto 7 não prevê entrega de certificado por e-mail; esta
seção registra a extensão autorizada. O PDF `Certificado de Participação -
Mousetrap Racing.pdf` fica na raiz do pacote (fora do `backend/`). O comando
sobrepõe apenas o nome e a data da sessão; o coordenador e o layout permanecem
do arquivo fornecido.

1. Preencher `EMAIL_*` no `.env` (ver `env.prod.template`). A senha do SMTP
   **nunca** entra no git. O remetente padrão é `DEFAULT_FROM_EMAIL`.
2. Ensaiar sem envio:

   ```bash
   cd backend
   .venv/bin/python manage.py send_certificates --dry-run \
     --output-dir media/certificates
   ```

   O diretório `media/` já é ignorado pelo git. Confira um PDF gerado antes de
   seguir — o texto de saída traz apenas `member_id`/`session_id` (sem PII).

3. Enviar de fato na Oracle (após fechar as sessões com `status=closed`):

   ```bash
   .venv/bin/python manage.py send_certificates
   ```

   Regras: todo membro com `CheckIn` em sessão fechada; se compareceu em mais
   de uma, vale a sessão mais recente; integrantes com consentimento revogado
   ou e-mail anonimizado são ignorados. `--session <id>` restringe a uma sessão,
   `--limit N` limita a quantidade e `--force` reenvia mesmo após entrega
   registrada.

4. Idempotência: `CertificateDelivery` guarda `(member, session)`, `status` e
   um código de erro opaco — **sem nome/e-mail**. Um reenvio sem `--force` é
   ignorado; falhas ficam registradas como `failed` e podem ser repetidas.

5. LGPD: o termo do portal passou para `consent_version=2` e agora declara o
   envio do certificado por e-mail como finalidade. Participantes cadastrados
   na versão 1 já possuem consentimento para credenciamento; a rodada usa
   `consent_at` como critério e não exige recadastro.

## 7. Validação feita no pacote (Windows, sem Postgres/Caddy)

- `python manage.py check` — OK.
- `pre-commit run --all-files` — 10 hooks verdes (ruff, ruff-format,
  end-of-file-fixer, trailing-whitespace, check-yaml/json, merge-conflict,
  mixed-line-ending e detect-secrets com baseline limpo).
- `python manage.py test --settings=config.settings_sqlite` — 159 testes (2
  constraints `nulls_distinct` skipados em SQLite; no PostgreSQL são executados),
  incluindo geração/idempotência de códigos, seleção de presentes, overlay do
  PDF e idempotência/reenvio de certificados.
- `python manage.py check --deploy --fail-level WARNING` com env de produção —
  sem issues.
- `pip install --dry-run --require-hashes -r deploy/requirements.prod.lock.txt`
  com plataforma aarch64/cp314 — hashes conferem.
- `npx tsc --noEmit` e `npm run build` — OK (aviso de chunk >500 kB do Vite,
  não bloqueante).

> O `settings_sqlite.py` existe **somente** para validar regras de domínio sem
> servidor Postgres. Produção continua em PostgreSQL 18 com `sslmode=verify-full`.
