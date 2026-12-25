# personal-platform-infra

## O que é
Repositório de infraestrutura da plataforma pessoal: manifestos Kubernetes, Compose, Ansible, scripts e runbooks dos ambientes local e VPS. Não contém código de aplicação; as imagens vêm dos repositórios de origem pelo GHCR.
Fontes: `README.md`.

## Onde roda
VPS Hostinger com Ubuntu 24.04 e K3s v1.36.1+k3s1, um único nó, sem alta disponibilidade. O K3s foi instalado por `scripts/vps-m3-install.sh`, com o binário conferido por checksum de release (SHA-256 fixado no script). Datastore SQLite com Secrets criptografados.
Fontes: `docs/vps-m3-k3s.md`, `docs/vps-m4-networking.md`.

## Dependências
PostgreSQL com pgvector e Redis no namespace `data`; monitoramento em `monitoring`; borda em `edge` e `edge-connector` (Traefik e Cloudflare Tunnel); GHCR para imagens; Cloudflare R2 para backups externos.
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
Fontes: `docs/vps-m1-hardening.md`, `docs/vps-m4-networking.md`.

## Reconstrução da VPS
Caminho preferido: host novo, `ansible/playbooks/bootstrap-vps.yml`, parar o K3s e restaurar do backup `server/token`, `server/db/state.db` e `config.yaml`; bloquear a saída de rede antes de religar; recriar volumes; restaurar PostgreSQL e Redis. A sequência completa num host limpo nunca foi executada.
Fontes: `docs/vps-rebuild-runbook.md`.

## Quando falha
Backup com falha: investigar e reconciliar o journal antes de nova tentativa; não apagar o journal. Não há um roteiro geral de incidentes da VPS. Métricas, logs, `/etc/vps-m6/`, imagens locais e a configuração na Cloudflare não entram no backup.
Fontes: `docs/vps-m6-backup-cycle.md`, `docs/vps-rebuild-runbook.md`.
