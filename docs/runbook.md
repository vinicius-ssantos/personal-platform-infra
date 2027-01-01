# Runbook

## Service readiness

Before changing runtime wiring, check the [service integration matrix](service-integration-matrix.md).

## Recovery and rebuild

For VPS rebuilds or local workstation resets, use the [recovery and bootstrap runbook](disaster-recovery.md).

## VPS image releases

For immutable image versions, rollback guidance, and mutable tag policy, use the [image pinning strategy](image-pinning.md).

## Start local compose

```bash
just compose-up-github
```

Compose reads image tags from `.env`. Select a context with `just compose-up-vos`,
`just compose-up-deploy`, `just compose-up-social`, `just compose-up-sandbox`,
`just compose-up-workflow-engine`, `just compose-up-gateway-integration`, or
`just compose-up-all`. To test a temporary local or branch image, override the
relevant image variable in `.env` instead of editing `compose/docker-compose.yml`.

### Sandbox sob demanda

O sandbox local pode ficar preparado, mas parado. Uma chamada autenticada do
gateway para `sandbox.*` acorda somente `mcp-code-sandbox` e seu socket proxy;
apos `SANDBOX_IDLE_SECONDS` (900 por padrao) sem requisicao real, ambos param.
O controlador aceita apenas o token ja usado entre gateway e sandbox e so opera
esses dois nomes fixos de servico.

Depois de alterar a imagem do sandbox ou executar `just compose-down`, prepare
o par uma vez e mantenha o gateway normal em execucao:

```bash
just sandbox-lifecycle-enable
just compose-up-gateway-integration
```

Before starting a runtime, use `just runtime-status` (or `just runtime-status 7`).
It reports whether Compose and k3d are both active and aggregates gateway audit
events without printing payloads or credentials.

## Stop local compose

```bash
just compose-down
```

## Reset Local Environment

```bash
just clean
```

This stops Compose with volumes and deletes the local `personal-platform` k3d
cluster. Use `just clean-compose` or `just clean-k3d` for narrower cleanup.

## Start local Kubernetes

```bash
just k8s-local-up
```

## Sleep all Kubernetes workloads

```bash
just sleep-all
```

## Rollout-restart workloads

Rolling restart de pods sem troca de imagem. Útil para aplicar patches de manifest,
recuperar pods travados ou rotacionar secrets montados.

Não é o caminho para deploy de código novo — esse é coberto pelo bump de digest
via Renovate (ver `docs/image-pinning.md`).

```bash
# Restart todos os serviços principais
just rollout-restart

# Restart serviço específico
just rollout-restart github-unified-mcp
```

> **Escopo:** `just rollout-restart all` cobre **apenas os 9 deployments de aplicação**
> (namespaces `mcp`, `bff`, `vos`). O `graceful-shutdown-patch.yaml` é global e
> aplica-se também ao namespace `monitoring` (Alloy, Grafana, Loki, Prometheus).
> O patch usa `preStop.exec` com `/bin/sh` — ver
> [`docs/graceful-shutdown-distroless-fallback.md`](graceful-shutdown-distroless-fallback.md)
> para o fallback sem shell (`preStop.sleep`) caso uma imagem distroless seja
> adicionada no futuro.
>
> Para reiniciar monitoring separadamente:
> ```bash
> kubectl rollout restart deploy -n monitoring --all
> kubectl rollout status deploy -n monitoring --timeout=120s
> ```

## Wake GitHub MCP stack

```bash
just wake-github
```

## Smoke GitHub MCP locally

```bash
just smoke-github
```

The smoke check starts only the `github` Compose profile, calls the configured
health URL, and prints the service status. By default it checks
`http://localhost:8765/healthz`; override it with
`GITHUB_UNIFIED_MCP_HEALTH_URL` if the upstream service exposes a different
health endpoint.

Common failure modes:

- missing `.env`: copy `.env.example` to `.env` and fill local values.
- missing image: confirm `GITHUB_UNIFIED_MCP_IMAGE` points to an available GHCR
  or local image tag.
- port already in use: free local port `8765` or override the Compose port for
  a local-only test.
- invalid token: refresh `GITHUB_TOKEN` or `MCP_BEARER_TOKEN` in `.env`.
- container exited: inspect logs with `just compose-logs`.

Teardown:

```bash
just compose-down
```

## Wake VOS stack

```bash
just wake-vos
```

## Logs

```bash
just logs
```

## Centralized Logs

```bash
just logs-ui
```

Create the Grafana admin Secret before first access:

```bash
GRAFANA_ADMIN_PASSWORD='change-me-local-only' just grafana-secret
```

Open `http://localhost:3000` and sign in with the credentials from the
`monitoring/grafana-admin` Secret. The Grafana deployment is wired to the
in-cluster Loki service.

### Responding to alerts

Grafana provisions LogQL alert rules (folder `Platform Health`) that notify a
Telegram contact point. See `docs/monitoring.md` for the rule list, Telegram
setup, and how to add rules. Quick triage when an alert fires:

| Alert | First check |
|---|---|
| `platform-service-fatal` | `kubectl get pods -A` for CrashLoopBackOff; `just logs <svc>` for the panic |
| `platform-high-error-rate` | `just logs <svc>` and filter recent errors; check upstream/secret config |
| `gateway-auth-failures` | Verify gateway bearer/OAuth config; check for external probing in logs |

## Central MCP Gateway

The `central-mcp-gateway` is an optional Compose service that aggregates all
internal MCP services behind a single public endpoint with centralized auth,
tool allowlist and audit. It runs alongside the individual MCP services and does
not replace them in phase 1.

Start the gateway together with its upstreams:

```bash
just smoke-gateway-sh
```

Or start it manually:

```bash
docker compose --env-file .env -f compose/docker-compose.yml \
  --profile gateway --profile github --profile deploy --profile social --profile vos \
  up -d central-mcp-gateway
```

The gateway listens on `http://localhost:8040`. Check it:

### Blue/green gateway promotion

For frequent local gateway updates, start and validate the inactive slot before
switching Caddy without recreating the public frontdoor:

```bash
just gateway-promote-blue
# or
just gateway-promote-green
```

The command keeps the previous slot running. Remove it only after the gateway
drain metrics report no active requests or streams. Redis remains shared across
slots; each slot has its own SQLite audit volume.

```bash
# health / readiness
curl http://localhost:8040/healthz
curl http://localhost:8040/readyz

# MCP initialize (always call before tools/list in a fresh session)
curl -X POST http://localhost:8040/mcp \
  -H "Authorization: Bearer $CENTRAL_MCP_GATEWAY_PUBLIC_BEARER_TOKEN" \
  -H "Content-Type: application/json" \
  --data '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"local","version":"1.0"}}}'

# List available tools
curl -X POST http://localhost:8040/mcp \
  -H "Authorization: Bearer $CENTRAL_MCP_GATEWAY_PUBLIC_BEARER_TOKEN" \
  -H "Content-Type: application/json" \
  --data '{"jsonrpc":"2.0","id":2,"method":"tools/list"}'
```

The `GATEWAY_TOOL_ALLOWLIST` in `.env` controls which tools the gateway exposes
publicly. Upstream service URLs (`GATEWAY_UPSTREAM_*`) use internal Docker
network names and must not be changed to `localhost` addresses.

### mcp-dev-workspace via ChatGPT (local Compose)

The Java workspace deliberately **cannot** be reached through
`gateway.invoke_discovered_tool`. It requires the audited static `workspace.*`
catalog entries, `workspace:read` scope and an enabled workspace upstream.

The local Compose gateway startup appends the nine read-only static routes
(`workspace.list`, `describe`, `context`, `tree`, `search`, `file_read`,
`git_status`, `git_diff`, `task_list`) and `workspace:read` to the OAuth
scope configuration. It preserves existing operator allowlist entries, including
values from older, local, ignored `.env` files. The Kubernetes/VPS ConfigMap is
**unchanged**.

1. Confirm the Java upstream is actually accessible to the gateway container
   (e.g., private Docker service DNS or `host.docker.internal`, not Windows
   `localhost`). If no dynamic upstream registration exists, set
   `GATEWAY_UPSTREAM_WORKSPACE_URL` to its authenticated `/mcp` endpoint and
   set `GATEWAY_WORKSPACE_MCP_BEARER_TOKEN` to the **dedicated Java credential**.
   Never reuse the public Gateway bearer, version credentials, or print them.
   Keep `workspace:optional-enabled` in `GATEWAY_UPSTREAM_LIFECYCLE` (unless
   an intentionally disabled environment is being preserved).
2. Recreate **only** the affected Compose gateway container or promote a
   validated blue/green slot. A GitHub commit alone does not reconfigure the
   already-running Gateway.
3. Reconnect the ChatGPT Gateway app so it requests a fresh OAuth token
   containing `workspace:read` and refreshes its advertised static tool list.
   Tokens minted before the scope change will still lack `workspace:read`.
4. Check `gateway.explain_authorization` for `workspace.list` and then call
   `workspace.list` through its **static public tool**, not dynamic invocation.
   Expect `allowed=true` before testing `workspace.file_read` on a trusted
   workspace. Do not claim end-to-end success from upstream health alone.

Editing and task/process execution remain **off by default**. A private
single-owner local Gateway may explicitly set
`GATEWAY_WORKSPACE_OWNER_TOOLS_ENABLED=true` to append the seven
`workspace:write`/`workspace:execute` tools and scopes. **Important: this
also grants the scopes to the Gateway's public/owner bearer defaults.** Enable
it only when credentials are private, the owner identity check is verified,
the Java workspace trust/path/secret guards are configured, and the operator
accepts that expanded local scope. It is not suitable for a shared/public
Gateway; use dedicated scoped OAuth credentials instead. Write/execute still
require owner authorization, and protected/destructive actions may require
additional confirmation. Always verify `gateway.explain_authorization` before
trying an action.

### End-to-end smoke

Beyond per-service health checks, `just smoke-e2e` exercises the real request
path through the gateway: `initialize` → `tools/list` (asserts an allowlisted
tool is present) → `tools/call` → and confirms a non-allowlisted tool is
rejected. It needs the gateway running and `CENTRAL_MCP_GATEWAY_PUBLIC_BEARER_TOKEN`
(env or `.env`), and `jq`.

```bash
just smoke-e2e                                   # Compose gateway on :8040
GATEWAY_URL=http://localhost:18040 just smoke-e2e  # k3d port-forward
```

To also verify the gateway↔upstream routing path (not just the gateway's own
`gateway.status` handler), set `E2E_UPSTREAM_TOOL` to any allowlisted upstream
tool:

```bash
E2E_UPSTREAM_TOOL=github.search_issues just smoke-e2e
```

This step is skipped when `E2E_UPSTREAM_TOOL` is unset so the smoke works in CI
without live upstream containers.

`just smoke-k3d` runs this automatically after the health checks (skipped with a
notice if the bearer token is not configured).

Kubernetes base/overlays for the gateway and a Cloudflare public route are
follow-up work after local validation is complete.

## Runtime configuration ownership

Configuration is split across three layers. Add values to the correct layer
to avoid local assumptions leaking into the VPS (enforced by `check-policy.sh`):

| Layer | Purpose | Example values |
|---|---|---|
| `k8s/base/` | Neutral structural defaults — same shape in all environments | Port numbers, service account name, secret key references, cluster-local DNS (`*.svc.cluster.local`) |
| `k8s/overlays/local/` | Local dev overrides | `BFF_ENV: development`, `COOKIE_SECURE: "false"`, `FRONTEND_URL: http://localhost:5173`, `local-dev-token` secrets |
| `k8s/overlays/vps/` | VPS production values | `BFF_ENV: production`, `COOKIE_SECURE: "true"`, `FRONTEND_URL: https://studio.example.com`, SOPS-managed secrets |

The `check-policy.sh` script fails the CI if any of the following patterns
appear in `k8s/base`: `local-dev-token`, `localhost`, `APP_ENV: development`,
`BFF_ENV: development`, `COOKIE_SECURE: "false"`.

## KEDA HTTP Pilot

Install KEDA and the HTTP Add-on, then apply the GitHub MCP pilot routes:

```bash
just keda-http-install
```

Run the smoke through the interceptor proxy:

```bash
just smoke-keda-http
```

The pilot covers `github-unified-mcp` and `github-unified-mcp-bff`. Production
ingress must route `mcp-github.example.com` and `github-bff.example.com` to the
KEDA interceptor proxy service for scale-from-zero to work.

The checked-in hostnames are placeholders. Use the same names managed by the
Cloudflare layer for each environment:

| Environment | GitHub MCP hostname | GitHub BFF hostname |
|---|---|---|
| Local tunnel | `mcp-github.<domain>` | `github-bff.<domain>` |
| VPS | `mcp-github.<domain>` | `github-bff.<domain>` |

For local tunnel mode, Cloudflare Tunnel routes those hostnames to local Compose
ports. For VPS mode, DNS points at the VPS and ingress must forward those
hostnames to the KEDA HTTP interceptor proxy. Keep the pilot limited to these
two services until the ownership and routing model is proven.

When the pilot is enabled for a workload, KEDA owns its replica lifecycle during
normal operation. Do not use manual `wake-*` or `sleep-all` for that workload
except as break-glass recovery. See `docs/lifecycle.md` for the full ownership
rules.

## Platform status

```bash
just status
```

Prints k3d cluster state, all pods, Compose container health, and VPS cluster
reachability. Set `KUBECONFIG_VPS=/path/to/vps-kubeconfig` to include the VPS
section.

## Public access

Use Cloudflare Access before exposing MCP/BFF hostnames publicly. See
`docs/cloudflare-access.md` for Terraform variables, human identity policy and
service token request headers.

For account-less temporary Cloudflare URLs, Terraform is not involved. Start one
quick tunnel per local service with `cloudflared tunnel --url
http://localhost:<port>`, copy the generated `trycloudflare.com` URLs into
`.env`, and validate them with:

```bash
just status-public
```

On Windows, the local quick-tunnel workflow starts only the gateway, GitHub MCP,
and repository research services. It creates a public URL for the gateway:

```bash
just quick-tunnel-up
```

This starts the minimum Compose profiles, writes the generated gateway URL into
`.env`, preserves existing tokens, generates missing local tokens, and runs
gateway health checks. Start every service and create one tunnel per service
only when required:

```bash
just quick-tunnel-up-full
```

By default, the command keeps existing `trycloudflare.com` URLs when they are
still healthy. This avoids Cloudflare Quick Tunnel rate limits. To force new
temporary URLs, run:

```bash
just quick-tunnel-refresh
```

Quick Tunnel creation can return Cloudflare `429 Too Many Requests` if tunnels
are recreated repeatedly in a short window. Wait a few minutes and retry.

Use `.env.quick-tunnel.example` as the template for this mode. Use
`terraform/cloudflare/terraform.tfvars.local-tunnel.example` only after you own
a domain and want stable Cloudflare-managed DNS.

## Ngrok Static Domain

Ngrok is the preferred no-owned-domain option when you need one stable public
URL. Authenticate ngrok once on the workstation:

```bash
ngrok config add-authtoken <your-token>
```

If your free ngrok account has a reserved static domain, set it in `.env`:

```env
NGROK_STATIC_DOMAIN=your-domain.ngrok-free.app
```

Then run:

```bash
just ngrok-up
```

To start this local path-routed environment automatically after a Windows logon,
install the scheduled task once:

```powershell
just install-ngrok-startup-task
```

The task runs `ngrok-up`, which starts the required Compose profiles before
publishing the tunnel.

This starts the minimum runtime, the local path proxy on `localhost:8088`, and
ngrok for the central gateway. To start every service and expose all
path-routed endpoints, use `just ngrok-up-full`. The full-stack paths are:

```text
/github-mcp
/deploy-mcp
/social-mcp
/github-bff
/vos-mcp
/vos-bff
```

The ngrok path proxy requires a private edge header before forwarding any
request to the services:

```http
X-Platform-Token: <PUBLIC_EDGE_TOKEN>
```

`just ngrok-up` falha se `PUBLIC_EDGE_TOKEN` estiver ausente.

### Credencial só para health (status board)

`X-Status-Health-Token: <STATUS_HEALTH_TOKEN>` libera apenas `GET`/`HEAD` em `/github-mcp/healthz`,
`/deploy-mcp/healthz`, `/social-mcp/health`, `/github-bff/healthz`, `/vos-mcp/health` e `/vos-bff/healthz`.
O `PUBLIC_EDGE_TOKEN` continua valendo. Gere um valor próprio (`openssl rand -hex 32`), nunca igual ao da
plataforma; sem valor, a credencial fica desativada.

Ativação: definir o valor, recriar o proxy, passar o status board (`personal-platform-status-board`) a enviar
o novo header e só então trocar o `PUBLIC_EDGE_TOKEN` que o board conhecia.
This blocks anonymous use before traffic reaches the MCP/BFF containers. Ngrok
may still count rejected requests against free-tier request limits because they
already reached the ngrok edge, so keep the public URL private and stop ngrok
when it is not needed.

### CI runner autoscaler webhook

When developing on this workstation, `ci-self-hosted-runner` can keep Docker
stopped until a signed GitHub `workflow_job` webhook requests an allowlisted
runner. With ngrok active, configure each repository webhook at:

```text
https://<your-ngrok-domain>/runner-autoscaler/webhook
```

The endpoint is intentionally outside the `X-Platform-Token` proxy guard. Its
authentication is the GitHub webhook HMAC signature, verified by the local
autoscaler. Configure its secret only in `ci-self-hosted-runner/.env`; do not
place it in this repository or a public URL.

## Tailscale Funnel

Tailscale Funnel is an optional no-owned-domain path for testing ChatGPT against
the local `central-mcp-gateway`. It does not replace ngrok or Cloudflare Tunnel;
it only exposes the gateway public URL through the device's `*.ts.net` name.

Prerequisites:

- Tailscale installed and logged in on the workstation.
- MagicDNS enabled for the tailnet.
- HTTPS certificates enabled for the tailnet.
- Funnel allowed for this user/device in the tailnet policy.

Start Compose gateway dependencies, expose `localhost:8040` through Funnel,
write the `*.ts.net` URL into `.env`, restart the gateway with the public OAuth
issuer, and validate `/mcp`:

```powershell
just tailscale-funnel-up
```

Use this URL in ChatGPT:

```text
https://<device>.<tailnet>.ts.net/mcp
```

ChatGPT custom MCP connector settings:

- Connection: server URL.
- Authentication: OAuth.
- Client ID: `chatgpt`.
- Client secret: leave empty.
- Token endpoint auth method: `none`.
- OIDC: disabled.

Admin UI is separate from the ChatGPT MCP connector. Use the local URL for
administration and the `CENTRAL_MCP_GATEWAY_ADMIN_TOKEN` from `.env`:

```text
http://localhost:8040/admin/ui/login
```

Do not use the public Tailscale/ngrok/quick-tunnel URL for routine admin access.

If Windows resolves the `*.ts.net` name to the local Tailscale IP and the
browser times out during OAuth, keep Funnel enabled and run:

```powershell
& "C:\Program Files\Tailscale\tailscale.exe" up --accept-dns=false
just tailscale-funnel-up
```

Stop only the public Funnel exposure:

```powershell
just tailscale-funnel-down
```

The local app containers are left running. Use `just compose-down` to stop the
Compose runtime.

## Tailscale Container Funnel

Use this alternative when the Windows Tailscale client is unhealthy or when you
want the public edge to be owned by Docker Compose. This does not remove the
workstation Tailscale flow above; it adds a separate `tailscale/tailscale`
sidecar node.

Create a Tailscale auth key in the admin console:

```text
https://login.tailscale.com/admin/settings/keys
```

Recommended dev settings:

- pre-authorized: enabled
- reusable: enabled
- ephemeral: disabled if you want the hostname to stay stable

Set these values in the uncommitted `.env`:

```env
TAILSCALE_AUTHKEY=tskey-auth-...
TAILSCALE_CONTAINER_HOSTNAME=personal-platform-gateway
TAILSCALE_CONTAINER_HTTPS_PORT=443
```

Start the containerized Funnel:

```powershell
just tailscale-container-up
```

The command starts the central gateway and upstream MCPs, registers the
container node, writes `TAILSCALE_CONTAINER_PUBLIC_URL` and
`CENTRAL_MCP_GATEWAY_PUBLIC_URL` into `.env`, recreates the gateway with the
public OAuth issuer, and enables Funnel to `http://127.0.0.1:8080` inside the
shared gateway network namespace.

Use the printed MCP URL in ChatGPT:

```text
https://personal-platform-gateway.<tailnet>.ts.net/mcp
```

Stop only the Tailscale sidecar/Funnel:

```powershell
just tailscale-container-down
```

The Docker volume `tailscale-gateway-state` is preserved so normal restarts keep
the same node identity.

## Upgrade k3s (VPS)

Run on the VPS as root:

```bash
just k3s-upgrade
```

The script:
1. Scales all workloads to 0 (safe drain)
2. Drains the node
3. Installs the latest stable k3s
4. Waits for the node to be `Ready`
5. Uncordons the node

After upgrade, restore workloads:

```bash
export VPS_DOMAIN=example.org   # base domain; renders the __VPS_DOMAIN__ token
just k8s-vps-apply              # = render-vps-overlay.sh | kubectl apply -f -
just wake-github
```

**Rollback:** install a specific version with:
```bash
curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION=v1.29.4+k3s1 sh -
```

## Reset local environment

```bash
just clean
```

Stops Compose (with volumes), deletes the k3d cluster, and prunes orphaned
Docker volumes. Use when something is stuck or you need a clean slate.
