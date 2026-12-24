# Sentinela diária no Agent Orchestrator

Status: proposta, aguarda aprovação do operador. Nada implementado.

## Problema
A falha do backup em 23/12 passou mais de um dia sem aviso externo. Validades de credenciais só existem como lembretes soltos.

## O que existe
O AO só executa `fixture.hash` (fixo no contrato e em `CHECK` no banco), não tem agendador, o grant vale no máximo 7 dias e o namespace `engineering` não tem saída para a internet.

## Onda 1 — relatório de validades, disparado à mão
- Nova ferramenta somente leitura `report.expiry`: lê uma lista versionada de nomes e datas de validade (sem segredos) e grava o relatório como evidência da tarefa.
- Aceite: um objetivo na VPS termina com o relatório exportado; item a menos de 14 dias aparece como alerta; grant revogado não executa.
- Rollback: imagem anterior por digest. A migração apenas amplia o `CHECK`; backup antes de `migrate`.

## Onda 2 — diária, com aviso e idade do backup
- CronJob cria o objetivo diário; resultado enviado a um serviço de sinal de vida, que manda e-mail se falhar ou silenciar.
- Idade do último objeto no R2, com token somente leitura, próprio.
- Exige credenciais novas, egress do namespace e aprovação própria.
- Aceite: alerta forçado chega por e-mail; CronJob parado também gera e-mail.
- Rollback: suspender o CronJob e remover a política de egress.

## Gate desproporcional para um operador
O grant de 7 dias exige renovar a delegação toda semana. Alternativa: na onda 1, renovação manual (um comando e reinício do worker). Na onda 2, decidir entre manter manual ou emitir grant curto automaticamente, o que dá ao CronJob poder de delegar; esse risco precisa de aceite explícito.

## Fora do escopo
EK, AES, Git Authority, qualquer escrita em repositório ou serviço. O aviso externo do backup (ping direto do systemd) é independente e continua recomendado, porque a sentinela roda na VPS que vigia.
