# Tarefas VPS-M9, onda 1

Cada item tem critério verificável e rollback.

## A. Código (agent-orchestrator)
- [ ] A1 Serviço executável com papéis coordenador e worker, saúde e encerramento limpo. Aceite: CI sobe os dois contra PostgreSQL real. Rollback: reverter PR.
- [ ] A2 Delegação com grant (AO-11): token ausente, revogado ou expirado e ferramenta não admitida geram zero despacho. Rollback: reverter PR.
- [ ] A3 Limites (AO-13): corrida pelo último orçamento, revogação, cancelamento e excesso, sem estouro. Rollback: reverter PR.
- [ ] A4 Imagem com digest, scan sem CRITICAL e SBOM. Aceite: publicada pelo CI. Rollback: não promover o digest.

## B. Plataforma (personal-platform-infra)
- [ ] B1 Namespace `engineering` com quota, NetworkPolicy deny-by-default e manifestos. Aceite: server dry-run. Rollback: remover o namespace.
- [ ] B2 Banco e role próprios; migração explícita após backup. Aceite: role não lê outros bancos. Rollback: remover banco e role.
- [ ] B3 Deploy por digest com métricas. Aceite: pods Ready e sem ingresso. Rollback: escala zero.

## C. Aceite na VPS
- [ ] C1 Fila durável: reiniciar PostgreSQL e serviço sem perder objetivo nem duplicar efeito.
- [ ] C2 Retomada e leases: matar o worker no meio da tarefa; outro retoma após a expiração; o antigo é rejeitado por fencing.
- [ ] C3 Delegação e limites: repetir os negativos de A2 e A3 no serviço implantado.
- [ ] C4 Evidências: journal exportado, sem segredos, ligado ao digest e ao commit.
- [ ] C5 Backup e restauração do banco em destino isolado.
- [ ] C6 Aceite do operador; atualizar roadmap e README, fechar issue #9 e milestone.
