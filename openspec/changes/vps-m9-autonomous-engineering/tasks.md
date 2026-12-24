# Tarefas VPS-M9, onda 1

Cada item tem critério verificável e rollback.

## A. Código (agent-orchestrator)
- [x] A1 Serviço executável com papéis coordenador e worker, saúde e encerramento limpo. Aceite: CI sobe os dois contra PostgreSQL real. Rollback: reverter PR.
- [x] A2 Delegação com grant (AO-11): token ausente, revogado ou expirado e ferramenta não admitida geram zero despacho. Rollback: reverter PR.
- [x] A3 Limites (AO-13): corrida pelo último orçamento, revogação, cancelamento e excesso, sem estouro. Rollback: reverter PR.
- [x] A4 Imagem com digest, scan sem CRITICAL e SBOM. Aceite: publicada pelo CI. Rollback: não promover o digest.

## B. Plataforma (personal-platform-infra)
- [x] B1 Namespace `engineering` com quota, NetworkPolicy deny-by-default e manifestos. Aceite: server dry-run. Rollback: remover o namespace.
- [x] B2 Banco e role próprios; migração explícita após backup. Aceite: role não lê outros bancos. Rollback: remover banco e role.
- [x] B3 Deploy por digest com métricas. Aceite: pods Ready e sem ingresso. Rollback: escala zero.

## C. Aceite na VPS
- [x] C1 Fila durável: reiniciar PostgreSQL e serviço sem perder objetivo nem duplicar efeito.
- [x] C2 Retomada e leases: matar o worker no meio da tarefa; outro retoma após a expiração; o antigo é rejeitado por fencing.
- [x] C3 Delegação e limites: repetir os negativos de A2 e A3 no serviço implantado.
- [x] C4 Evidências: journal exportado, sem segredos, ligado ao digest e ao commit.
- [x] C5 Backup e restauração do banco em destino isolado.
- [x] C6 Aceite do operador; atualizar roadmap e README, fechar issue #9 e milestone.

## Andamento (24/12/2026)

A1 a C5 executadas; detalhes, ressalvas e o que não foi verificado em `evidence.md`. B3 expõe métricas, mas elas não são coletadas. C6: operador aceitou em 24/12/2026.
