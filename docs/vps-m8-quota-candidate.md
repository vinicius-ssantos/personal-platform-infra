# M8 — Plano candidato reversível de CPU (16/12/2026)

Inventário real de ResourceQuota via SSH autorizado, somente leitura, sete quotas, total limits.cpu 3000m e limits.memory 9216Mi. Nenhum patch aplicado.

| Namespace | Limite atual | Uso declarado | Limite candidato | Reserva após |
|---|---:|---:|---:|---:|
| data | 1000m | 700m | 800m | 100m |
| edge | 350m | 200m | 250m | 50m |
| edge-connector | 150m | 100m | 150m | 50m |
| monitoring | 1000m | 700m | 800m | 100m |
| bff | 200m | 0m | 0m | 0m |
| vos | 100m | 0m | 0m | 0m |
| mcp | 200m | 0m | 1000m | 0m após ativar candidatos |
| Total | 3000m | 1700m | 3000m | 300m após ativação |

A diferença 800m exige 300m de BFF/VOS e 500m das reservas ativas. Não é decisão definitiva: BFF/VOS perderiam capacidade de agendamento, data/monitoring/edge perderiam folga. Sem medidas representativas e política das reservas, NÃO aplicar. Preservar integralmente requests.cpu dos namespaces ativos e MCP (100m; verificar soma real dos requests dos três workloads), requests/limits de memória, pods, PVCs, storage e exposição zero. Limites de 300/400/300m e 512Mi cada são candidatos; total MCP 1000m/1536Mi cabe no hard candidato 1000m/2Gi, mas não prova performance. Os 300m remanescentes estão reservados aos serviços ativos, não constituem quota livre global.

## Ferramenta offline

scripts/vps-m8-quota-plan.py reserve|restore recebe snapshot JSON via stdin. Chaves: namespaces, quotas (List Kubernetes), bff_pods, bff_controllers, vos_pods, vos_controllers, mcp_pods, mcp_controllers (Lists explicitamente vazias); custom_controller_review=no_pending_reconciliation deve ser preenchido somente após inventário independente de APIs/controladores customizados e reconciliação GitOps, não é prova automática. O snapshot deve estar fresco, incluir uid/resourceVersion, spec.hard/status.hard/used completos. Preflight M7 anterior só verificou BFF e não substitui inventário VOS/MCP.

Em reserve, gera JSON Patch com teste de UID/resourceVersion/hard antes de replace, reduz doadores antes de ampliar MCP. Em restore exige MCP drenado, sem controllers nem pods, reduz MCP antes de restaurar os doadores. Saída explicitamente applied=false e promotion_allowed=false. Não executa kubectl, não altera quota, não confere autorização de apply. 15/15 testes locais (incluindo drift, falta de headroom, canário concorrente, namespace ativo, controle de concorrência e restore) PASS.

## Execução futura condicionada

Apenas após M6/M7, risco/proveniência, capacidade simultânea qualificada e decisão de capacidade BFF/VOS: registrar snapshot e plano no change control; serializar contra reconciliadores; validar cada patch com server dry-run; reavaliar usage e resourceVersion antes de cada alteração; aplicar um por vez e confirmar readback. Se falhar no meio, não reexecutar cegamente nem tentar compensação pelo plano completo: reconciliar estado parcial e construir rollback inverso apenas para alterações confirmadas, com novos testes de identidade e concorrência. Drenar MCP antes de restaurar quota antiga; não reduzir abaixo de uso. Preservar tráfego anterior. Não usar dry-run como comprovação de capacidade nem contornar gates de M7. Plano não aplicado.
