# M6.1 — promoção incremental dos coletores

Prometheus, Loki e Alloy passaram no scan HIGH/CRITICAL; Grafana Alpine apresentou 9 HIGH e a variante Ubuntu 4 HIGH, incluindo Tempo. A fase de coletores é sintética, limitada ao namespace monitoring, sem Grafana e sem leitura de logs de aplicações. Renderizador fail-closed usa digests candidatos, exclui seis objetos Grafana e RBAC fora de monitoring. O overlay integral permanece não autorizado para implantação; a etapa não altera o escopo final da M6.

Antes do deploy: validar configuração com binários candidatos, dry-run, preflight das quotas e host, diretórios PV, política de ingress. Executar somente o resultado de kubectl kustomize k8s/bootstrap/vps-m6-monitoring | python3 scripts/render-vps-m6-collectors.py. Manter 3 CPU/9 GiB agregados. Limites coletores 700m/1152Mi. Testar readiness, métrica self/remote_write, logs, negações RBAC e acesso, persistência após restart. Não usar dados reais. Grafana, alertas externos, backup externo e custódia independente seguem critérios separados e não foram aprovados.

Não executar delete -k; rollback apenas dos deployments criados, preservar PV/PVC e regras de isolamento. Não reduzir quotas abaixo do uso.

## Alertas locais do Prometheus
Regras de perda de coleta própria e métricas Alloy, com job explícito m6-alloy; promtool testa disparo, resolução e ausência de série. Queda total do Prometheus precisa monitor externo. Sem entrega externa comprovada; não encerra M6.
