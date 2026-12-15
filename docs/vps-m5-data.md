# M5 — Plataforma de dados (VPS de nó único)

Escopo: PostgreSQL 17 + pgvector e Redis 7.4, por digest OCI, com volumes locais estáticos, retenção Retain, namespaces e credenciais individuais. Dados exclusivamente sintéticos até M6 qualificar backup externo e restauração. Não migra nem substitui serviços externos. O armazenamento local não é HA; capacidade declarada de PV/PVC não equivale a quota física do filesystem. Monitorar espaço e estabelecer limites/alertas em M6. Não publicar portas, não abrir rotas Cloudflare, não usar os bancos como dependência de aplicações reais antes da M6.

## Operação
1. Verificar hostname srv2278915, SSH, K3s, uso/quotas, ausência de volumes/namespace conflitantes.
2. Rebalancear somente ResourceQuota de mcp, vos e monitoring vazios, preservando totais de 3 CPU e 9 GiB (incluindo M4). M6/M8 devem rever capacidade antes de promover aplicações. Aplicar namespace e políticas de M5 primeiro.
3. Executar scripts/vps-m5-prepare.sh como root no host alvo; não imprime nem grava credenciais no Git, não roda rotação se já existem. Se criação parcial, parar e reconciliar sem sobrescrever dados.
4. Aplicar storage e workloads. Testar apenas fixtures sintéticas; remover cliente no fim. PostgreSQL usa SCRAM, Redis ACL com usuário default desativado, senhas separadas por aplicação sintética, chave prefixada. Só Pods de teste autorizados no namespace data podem conectar; nenhum acesso de aplicações reais ainda. Tráfego interno banco-cliente sem TLS neste laboratório, restringido por NetworkPolicy. Administração por SSH/Kubernetes; RBAC não concede acesso ao namespace a aplicações.
5. Rollback não destrutivo: excluir cliente, escalar StatefulSets a zero, manter PV/PVC, diretórios e secrets; restaurar quotas anteriores apenas após remover/reduzir quota data. Nunca apagar dados automaticamente. Local PV preso ao nó; restauração e migração ficam para M6/M8.
