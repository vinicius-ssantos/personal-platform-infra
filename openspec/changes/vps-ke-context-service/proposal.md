# Serviço de contexto do Knowledge Engine na VPS

## Motivo
O operador pediu para implantar o KE na VPS e medir o uso real antes de qualquer integração ao Gateway.

## Mudança
Namespace `knowledge` com um pod (serviço de contexto e Ollama em loopback), banco `ke` no `platform-postgres` e ingestão sob demanda por `git bundle`.

## Limites
Sem Ingress, Service ou acesso público; uso por `port-forward`. Sem egresso além de PostgreSQL e DNS. Somente repositórios autorizados e públicos. O Gateway não é alterado. A adoção do KE continua ADIAR.

## Rollback
`kubectl delete namespace knowledge`, `kubectl delete pv ke-models`, `kubectl -n data delete netpol allow-knowledge-engine`, `DROP DATABASE ke` e `DROP ROLE ke_writer, ke_reader`.
