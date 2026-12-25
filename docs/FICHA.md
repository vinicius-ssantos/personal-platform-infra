# personal-platform-infra

## O que é
Repositório de infraestrutura da plataforma pessoal: manifestos Kubernetes, Compose, Ansible, scripts e runbooks dos ambientes local e VPS. Não contém código de aplicação; as imagens vêm dos repositórios de origem pelo GHCR.
Fontes: `README.md`.

## Onde roda
VPS Hostinger com Ubuntu 24.04 e K3s v1.36.1+k3s1, um único nó, sem alta disponibilidade. O K3s foi instalado por `scripts/vps-m3-install.sh`, com o binário conferido por checksum de release (SHA-256 fixado no script). Datastore SQLite com Secrets criptografados.
Fontes: `docs/vps-m3-k3s.md`, `docs/vps-m4-networking.md`.

## Dependências
PostgreSQL com pgvector e Redis no namespace `data`; aplicações em `mcp`, `bff`, `vos`, `engineering` e `knowledge`; monitoramento em `monitoring`; borda em `edge` e `edge-connector` (Traefik e Cloudflare Tunnel); GHCR para imagens; Cloudflare R2 para backups externos.
Fontes: `docs/vps-m4-networking.md`, `k8s/bootstrap/`.

## Implantação e versões
Imagens fixadas por digest, de preferência, para que cada pull seja reproduzível; o Renovate propõe as atualizações por PR. Rollback é um PR que volta a referência anterior.
Fontes: `docs/image-pinning.md`.

## Backup
Três capturas: PostgreSQL (roles em `globals.sql` e dumps custom de todos os bancos), K3s (banco SQLite, token do servidor e configuração) e Redis (arquivos AOF, sem parar o serviço). Tudo é cifrado com GPG usando só a chave pública; a chave privada fica fora da VPS. Os arquivos vão para o Cloudflare R2, prefixo `vps-m6/recovery/`.
Fontes: `docs/vps-m6-postgres-logical-backup.md`, `docs/vps-m6-k3s-encrypted-backup.md`, `docs/vps-m6-redis-online-backup.md`.

## Frequência e aviso de falha
O timer do ciclo de backup roda de hora em hora e renova o ponto a cada 12 h; o alvo de perda máxima (RPO) é de 24 h. Uma checagem de saúde horária avisa um monitor externo; se falhar, ou se o aviso não chegar, o monitor manda e-mail.
Fontes: `docs/vps-m6-backup-cycle.md`, `docs/vps-m6-external-backup-ping.md`.

## Acesso e segurança
SSH somente por chave ED25519, operador `deploy`, sem senha SSH e sem login direto como root. UFW nega a entrada por padrão e libera só a porta 22. Fail2ban: 5 falhas em 10 minutos, bloqueio de 10 minutos. Rede administrativa privada por Tailscale.
O Gateway alcança o adaptador MCP do KE só pelo endereço Tailscale da VPS (`k8s/bootstrap/vps-ke/ke-tailnet-forward.service`), com a concessão do mapa. O KE não recebe a identidade do usuário final.
Fontes: `docs/vps-m1-hardening.md`, `docs/vps-m4-networking.md`, `k8s/bootstrap/vps-ke/ke-tailnet-forward.service`, `compose/docker-compose.yml`.

## Reconstrução da VPS
Caminho preferido: host novo, `ansible/playbooks/bootstrap-vps.yml`, parar o K3s e restaurar do backup `server/token`, `server/db/state.db` e `config.yaml`; bloquear a saída de rede antes de religar; recriar volumes; restaurar PostgreSQL e Redis. A sequência completa num host limpo nunca foi executada.
Fontes: `docs/vps-rebuild-runbook.md`.

## KE na plataforma
O Engineering Knowledge Engine (KE) roda no namespace `knowledge`, Deployment `ke-context`, com os contêineres `ollama` (0.30.10) e `ke`. A API só escuta em loopback dentro do pod, sem Service nem Ingress; a consulta é por port-forward, com `scripts/consultar-vps-ke.sh`. Um agente no PC do operador consulta pela ferramenta MCP local `scripts/mcp-ke.py`, que usa SSH. A indexação de um commit é feita por `scripts/ingest-vps-ke.sh`, que emite uma credencial por repositório, válida por 30 dias, e deixa o serviço fora do ar enquanto roda. A saída de rede do pod é limitada ao PostgreSQL e ao DNS.
Fontes: `k8s/bootstrap/vps-ke/`, `scripts/consultar-vps-ke.sh`, `scripts/mcp-ke.py`, `scripts/ingest-vps-ke.sh`, `openspec/changes/vps-ke-context-service/evidencia.md`.

## Limites e recursos
KE: contêiner `ke` até 1 CPU e 768Mi de memória; contêiner `ollama` até 3 CPU e 2Gi. Cotas de limite por namespace (CPU e memória): `engineering` 2500m e 2688Mi; `mcp` 1200m e 2560Mi; `data` 1 e 2Gi; `monitoring` 1 e 1536Mi; `edge` 350m e 1Gi; `knowledge` 5 e 4Gi.
Fontes: `k8s/bootstrap/vps-ke/workloads.yaml`, `k8s/bootstrap/vps-ke/controls.yaml`, `k8s/bootstrap/vps-rebuild-quotas/quotas.yaml`.

## Quando falha
Backup com falha: investigar e reconciliar o journal antes de nova tentativa; não apagar o journal. Não há um roteiro geral de incidentes da VPS. Métricas, logs, `/etc/vps-m6/`, imagens locais e a configuração na Cloudflare não entram no backup.
Fontes: `docs/vps-m6-backup-cycle.md`, `docs/vps-rebuild-runbook.md`.
