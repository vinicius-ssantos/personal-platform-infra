# VPS-M6 — Preparação do piloto de observabilidade

**BLOQUEADO PARA IMPLANTAÇÃO:** análise Trivy identificou ocorrências críticas/altas nas quatro imagens. Consultar [qualificação de imagens](vps-m6-image-qualification.md). Não aplicar este overlay até qualificação de versões corrigidas.

Este overlay é exclusivo do piloto sintético da nova VPS; não é aplicado pelo overlay VPS geral. Não implantar antes de M4 qualificada e verificação de imagens, disponibilidade e quotas. Os manifests legados e seus serviços permanecem inalterados. As versões existentes foram fixadas por digest para reproduzir o piloto; não há avaliação de vulnerabilidades nem promoção de produção.

| Serviço | CPU limite | RAM limite |
|---|---:|---:|
| Prometheus | 250m | 384Mi |
| Loki | 300m | 512Mi |
| Alloy | 150m | 256Mi |
| Grafana | 200m | 256Mi |
| Total | 900m | 1408Mi |

Requests totais: 175m/480Mi. Quota proposta para piloto: monitoring 1000m CPU / 1536Mi RAM, requests 250m/768Mi. Para manter o teto global de 3000m, reduzir temporariamente quotas vazias mcp 500m -> 200m, bff 500m -> 200m, vos 250m -> 100m; data/edge preservados. Sem alteração nesta change. Verificar novamente consumo e quotas antes de executar; não ampliar quotas automaticamente; antes de workloads reais reavaliar orçamento e capacidade. Estratégia Recreate evita sobreposição de réplicas.

Alloy utiliza API Kubernetes e RBAC existente limitado a namespaces, sem hostPath; UID não root e token somente no coletor. Adiciona fluxo Alloy/Grafana -> Prometheus:9090 que faltava. Egress permanece aberto conforme baseline M3. Loki e Grafana mantêm regras de ingresso existentes; não criar Ingress/NodePort/LoadBalancer. Grafana requer secret admin provisionado separadamente, sem valores no Git. Removidos contact point e policy Telegram vazios no piloto; alertas externos dependem de canal autorizado. Regras legadas ainda precisam revisão de estados de erro e validação real.

Logs e métricas no piloto são efêmeros com limites emptyDir (Loki 1Gi, Prometheus 768Mi) e retenção configurada 7 dias; não provam retenção durável. Prometheus ainda tem teto TSDB 512MB (não é limite total do diretório). Antes de M6 fechar, definir PVC Loki Retain, testar retenção real e recuperação; não assumir que configuração temporal garante espaço. Sem alterações em M5. Testes iniciais: renderização, quotas e escopo de rede/segredos. Depois de M4, executar dry-run server-side, validar readiness, coleta log/métrica, RBAC negativo, disparo/recuperação e entrega de alerta; revalidar recursos, remover fixtures. Rollback: remover somente objetos do piloto, preservar dados/segredos, restaurar quotas anteriores apenas após reduzir/remover quota monitoring. Sem exposição pública.

## Preparação da persistência e dos controles
O overlay agora propõe três PVs locais Retain (Prometheus 2Gi, Loki 4Gi, Grafana 1Gi), vinculados à VPS e PVCs exclusivos. O script de preparação verifica hostname e propriedade dos diretórios sem sobrescrever dados. Os limites nominais não são quotas de filesystem; retenção, pressão de disco, restart e recuperação ainda exigem teste real. A namespace monitoring passa a exigir PSA restricted; Alloy ganha somente permissões de leitura de pods/logs/eventos nos namespaces edge, edge-connector e data, sem leitura de secrets. Erros de avaliação dos alertas não são tratados como OK. O contato externo continua pendente. As descrições anteriores de emptyDir são histórico, substituídas por esta proposta; não implantar antes de qualificar imagens e orçamento. Inventário e alvos de recuperação em vps-m6-recovery-inventory.md.
