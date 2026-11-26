# Checklist para colocar o cadastro no ar

Status em 2026-11-26: há **commit local** (`8ead6ae chore: importa projeto 7`),
mas **não há remote, servidor nem domínio**. Este ambiente não tem `gh` nem OCI
CLI instalados, então as três criações abaixo precisam ser feitas por você.
Depois disso eu continuo a configuração e a validação.

## 1. Você cria (fora daqui)

### 1.1 Repositório GitHub/GitLab

- Crie um repositório **vazio** (sem README, `.gitignore` ou license) para
  evitar conflito com o commit local.
- Sugestão de nome: `mrp2026-checkin`.
- Me informe a URL HTTPS do repo, ex.:
  `https://github.com/<usuario>/mrp2026-checkin.git`.
- **Não envie tokens ou senhas pelo chat.** Se o ambiente estiver com
  credenciais Git configuradas, eu faço o push; caso contrário, você mesmo faz.

### 1.2 Servidor

- Uma VM ARM (Oracle Always Free serve) com Ubuntu 24.04/26.04.
- Abrir portas **22 (SSH), 80 (HTTP) e 443 (HTTPS)**.
- Anotar: **IP público**, **usuário SSH** (ex.: `ubuntu`) e garantir que a chave
  privada SSH esteja disponível no ambiente de execução.
- **Não cole a chave privada no chat.**

### 1.3 Link temporário (subdomínio/IP)

Para facilitar a divulgação aos participantes, use um subdomínio dinâmico:

1. Acesse `https://www.duckdns.org/` e entre com uma conta Google/GitHub.
2. Crie um domínio, ex.: `mrp2026.duckdns.org`.
3. Aponte-o para o **IP público da VM**.
4. Se o IP da VM mudar, atualize no site (ou configure o script de update com
   `DUCKDNS_TOKEN` — nunca versionar o token).

O link final divulgado será:

```
https://mrp2026.duckdns.org/register
```

Substitua `mrp2026` pelo nome que você escolher.

## 2. Eu faço depois que você informar os dados

1. `git remote add origin <URL>` + `git push -u origin main`.
2. Na VM, seguir `deploy/README.md` §1:
   - clonar o repo;
   - criar `backend/.venv` e instalar
     `deploy/requirements.prod.lock.txt` com `--require-hashes`;
   - preencher `backend/.env` a partir de `deploy/env.prod.template`, trocando
     `checkin.example.com` pelo subdomínio real;
   - `manage.py migrate`;
   - criar a `EventSession` com a data do evento (`deploy/README.md` §5.1);
   - `manage.py create_registration_codes --count N ...` (`deploy/README.md` §5.2);
   - build do PWA e cópia para o servidor;
   - subir gunicorn + Caddy com `DOMAIN=<subdomínio>`.
3. Validação obrigatória antes de divulgar:
   - `manage.py check --deploy --fail-level WARNING`;
   - `GET /api/v1/health` com `db=ok` e `signing=ok`;
   - abrir `https://<subdomínio>/register` no celular;
   - fazer **um cadastro de teste** com um código fictício;
   - conferir que `/team/login` e `/me` geram os QRs.
4. Só então enviar aos participantes: **link + UUID da equipe**.

## 3. Dados que preciso de você

| Item | Valor |
|---|---|
| URL do repo GitHub/GitLab | pendente |
| IP público da VM | pendente |
| Usuário SSH | pendente |
| Subdomínio DuckDNS (ou IP a divulgar) | pendente |
| Data real do evento | pendente (ex.: 2026-12-05) |
| Quantidade de equipes | pendente |
| SMTP para certificados | pendente (pode ficar para depois do cadastro) |

> O envio de certificado por e-mail já está implementado. O SMTP só é
> necessário após o evento; não bloqueia a abertura das inscrições.
