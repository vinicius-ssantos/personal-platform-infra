# Reconstrução da VPS

Estado em 25/12/2026: **as partes foram ensaiadas isoladamente; a sequência completa num host limpo nunca foi executada.**

## O que precisa existir fora da VPS
| Item | Onde | Situação |
|---|---|---|
| Chave de recuperação e acesso R2 | `%LOCALAPPDATA%\VPS-M6\recovery\.env` | cópia única; falta a segunda |
| Backups K3s, PostgreSQL, Redis | R2 `vps-m6/recovery/` | a cada 12 h |
| Imagem do proxy de saída (`localhost/m8-squid-ubuntu`) | `%LOCALAPPDATA%\PlatformVpsOperations\images\` | copiada em 25/12; não existe em registry |
| Token de leitura do GHCR (imagens privadas) | operador | o `ghcr-pull-secret` está no backup; validade não conferida |
| Chave SSH e console Hostinger | operador | |

Só a imagem do Gateway é baixável sem credencial; orquestrador, GitHub MCP e Repo Research são privadas.

## Sequência (caminho preferido: restaurar o estado do K3s)
1. Host novo; `ansible/playbooks/bootstrap-vps.yml` (K3s `v1.36.1+k3s1`). Parar o K3s.
2. Do backup K3s: `server/token`, `server/db/state.db`, `config.yaml` e a unit.
3. **Antes de religar:** o estado restaurado traz credenciais reais (túnel, GitHub, assinatura do Claude). Bloquear a saída de rede, ou subir com `--disable-agent`, até zerar as réplicas de `edge-connector` e `engineering`.
4. Criar os diretórios dos volumes (abaixo) e importar a imagem do proxy: `k3s ctr -n k8s.io images import`.
5. Restaurar PostgreSQL e Redis.
6. **Revisar ou revogar concessões** do orquestrador: consumo e revogações posteriores ao backup voltam atrás.
7. Reinstalar o M6 (`ansible/files/vps-m6/`, keyring público, `r2.env`, `healthcheck.url`) e liberar a saída.

## Sem o backup do K3s (a partir do Git)
Bootstraps `vps-m3`, `m4`, `m5`, monitoramento **via** `scripts/render-vps-m6-collectors.py`, `vps-m9`, overlay `m8-wave1-private-canary`, e por último `vps-rebuild-quotas`. Os Secrets precisam ser recriados pelos scripts de provisionamento.

## Volumes locais
| Caminho em `/var/lib/platform-data` | Dono | Modo |
|---|---|---|
| `m5/postgres`, `m5/redis` | 999:999 | 2770 |
| `m6/loki` | 10001:10001 | 2770 |
| `m6/prometheus` | 65534:65534 | 2770 |
| `m8/gateway-audit` | 10001:10001 | 0750 |

## Não coberto pelo backup
Métricas, logs, auditoria do Gateway, `/etc/vps-m6/` (credencial R2, URL de aviso), imagens locais e a configuração na Cloudflare.
