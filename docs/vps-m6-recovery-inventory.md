# M6 — Inventário de recuperação e retenção (proposta)

Responsável operacional proposto: proprietário da plataforma; confirmar custódia independente e canal de alerta antes de dados reais. Nenhum dado de aplicação real foi migrado.

| Ativo | Estratégia | RPO alvo | RTO alvo | Retenção alvo |
|---|---|---|---|---|
| PostgreSQL/pgvector | Dump por banco, roles/config separados, cifra externa e restore isolado | 24h | 4h | 30 dias |
| Redis | Backup consistente AOF/RDB e ACL, sem FLUSH em dados reais | 24h | 4h | 30 dias |
| K3s SQLite e materiais de recuperação | Cópia consistente e criptografada com inventário de identidade, token e configuração; restore isolado | 24h | 4h | 30 dias |
| Grafana | Configuração declarativa; estado local separado, exportação/backup conforme necessidade | 24h | 4h | 30 dias |
| Loki | Janela local 7 dias; não é sistema de registro nem cópia de segurança | não aplicável | 4h para recriar | 7 dias |
| Prometheus | Janela local 7 dias, TSDB 512MB; não é sistema de registro | não aplicável | 4h para recriar | 7 dias |
| Git/IaC e SOPS | Repositórios, chaves fora do repo, restauração verificada | por commit | 4h | histórico Git |
| Cloudflare/Hostinger/GitHub | Inventário de acesso, credenciais e recuperação no cofre independente | por alteração | 4h | vigente |

Alvos não são SLAs comprovados. Os drills sintéticos de PG/Redis não incluem todos os dados/roles e a chave/archive no mesmo PC não comprovam custódia independente. R2 ainda não qualificado; não contratar serviço nem armazenar segredo em Git. Alertas devem detectar falha de avaliação, falha de backup e ausência de sucesso dentro da janela; não confundir logs vazios com prova de saúde. Não usar snapshot do provedor como única cópia. PVC local Retain preserva dados após remoção de workload, não após perda do host; capacidade nominal não é quota de filesystem. Limites/alertas de disco e teste de retenção são gates de implantação.
