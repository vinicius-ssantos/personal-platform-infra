# VPS-M9 — Engenharia autônoma, primeira onda

Issue coordenadora: https://github.com/vinicius-ssantos/platform-vps-operations/issues/9.

Estado: **onda 1 aprovada pelo operador em 24/12/2026**. Implantada, ensaiada e **aceita pelo operador em 24/12/2026**.

## Levantamento (24/12/2026)

| Componente | Estado encontrado |
|---|---|
| agent-orchestrator (AO) `98d0eb3` | biblioteca de laboratório: DAG, PostgreSQL, claim, lease, fencing, journal/outbox/inbox, reconciliação; sem serviço executável nem Dockerfile; AO-11, AO-12 e AO-13 abertos |
| engineering-knowledge-engine (EK) `1f5bff6` | aplicação com piloto local (pgvector e Ollama); sem autorização de produção |
| agentic-engineering-standard (AES) `5bfcd48` | padrão em DRAFT, não é runtime |
| git-authority-platform (GAP) `24d26f7` | GAP-M0, prontidão `NO_GO` |
| workers | nenhum worker privado qualificado para executar código |

VPS por leitura: 4 vCPU, 16 GB (cerca de 14 GB disponíveis), disco 4% usado, PostgreSQL em `data`. O namespace `mcp` está perto da quota (8/12 pods, limits de CPU 1100m/1200m); a M9 precisa de namespace próprio.

## Escopo da primeira onda

AO como serviço interno no namespace `engineering`: um coordenador e um worker, banco e role próprios no PostgreSQL da plataforma, executor determinístico. Sem ingresso público, sem modelo, sem SDK pago, sem shell, Git ou escrita em repositório.

## Adiado, não executado (depende de aprovação)

- Integração com EK, AES e Git Authority: **dispensado, não executado** (24/12/2026, aceite do operador). Motivo: EK só tem piloto local, AES é um padrão em DRAFT e Git Authority está em `NO_GO`; não há o que integrar com segurança nesta milestone.
- AO-12 e qualquer worker que execute código ou altere workspace.
- AES: usado só como referência para o formato das evidências.

A issue #9 pede a integração de AO, EK, AES, Git Authority e workers. Fechar a M9 com esta onda significa não cumprir a parte de EK e Git Authority.

## Restrições

Sem segredos no Git ou no chat. Mudanças na VPS, credenciais, firewall e merges exigem aprovação. Não alterar os workloads da M8.

## Aceite

Os critérios de `tasks.md`, demonstrados na VPS, com rollback ensaiado.
