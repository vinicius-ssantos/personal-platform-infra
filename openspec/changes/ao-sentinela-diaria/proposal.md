# Sentinela diária no Agent Orchestrator

Status: onda 1 implantada na VPS em 24/12/2026 (agent-orchestrator#48, `b334e24`). Onda 2 não aprovada.

## Problema
A falha do backup em 23/12 passou mais de um dia sem aviso externo. Validades de credenciais só existem como lembretes soltos.

## O que existe
O AO só executa `fixture.hash` (fixo no contrato e em `CHECK` no banco), não tem agendador, o grant vale no máximo 7 dias e o namespace `engineering` não tem saída para a internet.

## Onda 1 — relatório de validades, disparado à mão (aprovada em 24/12; código pronto, não implantada)
- Comando `report`: monta o relatório de uma lista de nomes e datas (sem segredos), guarda em `ao_report` (V4) e o usa como entrada da tarefa, selada sob grant e orçamento. Lista em `platform-vps-operations/ops/validades.txt`.
- **Desvio da proposta original:** não há ferramenta `report.expiry` nova. O motor exige que o resultado seja o hash da entrada, no núcleo de autorização e reconciliação; montar o texto no envio evita mexer ali.
- Aceite: um objetivo na VPS termina com o relatório exportado; item a menos de 14 dias aparece como alerta; grant revogado não executa. Verificado na VPS: relatório `validades-20261224` concluído e selado, com alerta para os tokens GitHub. Grant revogado só foi verificado em teste automatizado.
- Rollback: imagem anterior por digest. A migração só cria uma tabela; backup antes de `migrate`.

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

## Evidência da onda 1 (24/12/2026)
- Captura local cifrada antes da mudança: `postgres-20261224T182505Z-5f51d8e0dd3e461facb161fb724aadca.tar.gpg`, SHA-256 `ec12295e1b73afd7be1062ec5394a35c57e228292188ff4399128f89f9c7e489` (restauração não ensaiada).
- Migração V4 aplicada; coordenador e worker Ready, sem reinícios.
- Grant `8e3a49d6-9757-42a0-b176-fd0bfdd07f52`, 7 dias, orçamento `val-20261224` 1 de 5 usado.
- Export em `/home/deploy/m9/evidencias/validades-20261224.json`, SHA-256 `c67edb2e46ce38c25ede00675f1d78ac41a25c608c5e9cccbf57160208ad9e92`.
- Não verificado: rollback para a imagem anterior.
