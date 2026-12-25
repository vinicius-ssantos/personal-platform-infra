# VPS-M9, onda 2: o orquestrador abre um PR

Status: fatia 1 implementada no código (agent-orchestrator, branch `claude/admiring-johnson-0md5ct`), 52 testes; mergeada e implantada em 24/12 (`80b6803`), worker de PR ligado e verificado no GitHub real. A onda 1 continua encerrada, com a dispensa de EK, AES e Git Authority registrada.

## Caso de uso que define "pronto"
O operador pede uma correção de documentação e o orquestrador abre um PR para ele revisar. Nunca faz merge.

## Quem consome
Agentes nas contas do operador (Claude Agent SDK e Codex SDK) redigem o texto e chamam `pr`. O orquestrador não guarda chave de modelo. Adaptadores para os SDKs são fatia posterior.

## Fatias, na ordem
1. **Ação real.** Ferramenta `github.pr`: recebe arquivo e conteúdo novo (até 4096 bytes), cria branch com nome derivado de objetivo e tarefa, um commit e um PR.
2. **Regras (AES).** Checagens antes de abrir: repositório e prefixo de caminho permitidos, tamanho, sem segredos.
3. **Conhecimento (KE).** Consumir o contrato v1 do Knowledge Engine. O motor é desenvolvido por outro agente; aqui não se mexe no repositório dele.
4. **Git Authority.** Ainda é especificação (`NO_GO`). Até existir, um token restrito faz o papel, registrado como substituto, não como integração.

## O que a fatia 1 muda
- **Núcleo de execução:** hoje o resultado tem de ser o hash da entrada. Ferramenta com efeito precisa de resultado próprio, gravado com o fence da tentativa. `fixture.hash` mantém a regra atual.
- **Repetição segura:** antes de criar, procurar a branch e o PR pelo nome. Resultado incerto se resolve por consulta, nunca criando de novo às cegas.
- **Token:** fine-grained, um repositório, conteúdo e pull requests. Esse escopo também permite push direto, então a branch principal precisa de ruleset que o bloqueie.
- **Saída de rede:** só para `api.github.com`, por proxy com lista de destinos.

## Limite importante
O orquestrador não tem modelo de linguagem: **o texto da correção vem de quem pede**. Para ele redigir sozinho é preciso um provedor de modelo (chave, custo e limites), decisão que não está nesta proposta.

## Aceite da fatia 1
- Testes com GitHub simulado: PR criado uma vez, mesmo com queda do worker no meio; grant revogado não chama a API; caminho fora da lista é recusado.
- Na VPS: um PR real em repositório de teste.
- Rollback: imagem anterior por digest; revogar o token.

## Falta na fatia 1
- Verificação contra o GitHub real (só foi usado um simulado).
- Texto idêntico ao atual não gera commit; a tarefa esgota as tentativas e falha.

## Portões (pedem aprovação)
Merge; criar o token (o operador cria, nunca pelo chat); proxy de saída, migração e implantação na VPS.

## Evidência da implantação (24/12/2026)
- Captura local cifrada antes: `postgres-20261224T191446Z-f16903349601447aa3fc4ff75882385d.tar.gpg`, SHA-256 `186195e3ef33dd2d0f0d80d7784e57b69023ff39ee717e8daaa2f765aacc81f1` (restauração não ensaiada).
- Migração V5 aplicada; coordenador, worker e proxy Running.
- Proxy: `api.github.com` 200; `example.com` e `github.com` 403. O proxy foi morto por memória com 128 Mi e passou a 256 Mi.
- Não verificado: rollback.

## Primeiro PR real (24/12/2026)
- Token fine-grained criado pelo operador e gravado em `engineering/ao-github`; validade escolhida pelo operador, não conferida.
- Grant `54380ff8-6fd1-4844-b3e6-4a8784b85fb0` (167 h, budget `pr-20261224`, 10 unidades), só para `vinicius-ssantos/ao-pr-teste`.
- Objetivo `pr-teste-1` concluído: https://github.com/vinicius-ssantos/ao-pr-teste/pull/1, aberto, não mesclado, um arquivo (`docs/teste.md`), saída pelo proxy.
- `main` do repositório de teste sem ruleset (plano gratuito não aplica em repositório privado).
- Não ensaiado: repetição após falha, revogação em produção e rollback.

## Fatia 2: regras locais (24/12/2026)
- `pr-regras-v1` (agent-orchestrator `b72f95c`): recusa segredo aparente e os arquivos `AGENTS.md`, `CLAUDE.md`, `SECURITY.md`. O AES está em rascunho, sem regras executáveis: isto é substituto, não integração.
- Na VPS: recusa de um valor fabricado com formato de token; PR legítimo https://github.com/vinicius-ssantos/ao-pr-teste/pull/2 aberto, não mesclado.
- Sem migração de banco. Rollback: digest anterior (`90ffba8e…`), não ensaiado.
- Limite: a detecção por padrão não pega todo segredo.

## Fatia 3: referências do Knowledge Engine (24/12/2026)
- Código mergeado no agent-orchestrator (PR 52): consome o contrato v1 e anexa ao PR só `caminho:linhas`; falha do KE não impede o PR.
- **Não implantada nem ligada.** O KE só escuta em `127.0.0.1`, não tem imagem e não está na VPS. Testada apenas contra servidor simulado.
- Para ligar: empacotar e implantar o KE (repositório de outro agente), ingerir o repositório-alvo, emitir concessão e definir `AO_KE_*` no worker de PR, com NetworkPolicy entre os dois.

## Executor Claude pela assinatura: implantado em 24/12/2026
Aprovado pelo operador antes de aplicar (PR 481). Imagens do commit `25dee20` do agent-orchestrator.
- Captura local do banco antes: `postgres-20261224T223047Z-114b59c77fef4c7c846b28b04eaf20f7.tar.gpg` (restore não ensaiado). Esquema na versão 6.
- Secrets fora do Git: `ao-claude-oauth` (criado pelo operador) e `ao-claude-grant`. Concessão `f08c39a7-c799-46e4-b894-eaafa5f3397c`, budget `claude-20261224` de 5 perguntas, 168 h.
- Verificado: do executor, `api.anthropic.com` conecta; `api.github.com` e `example.com` recebem 403; saída direta bloqueada; o worker de PR não alcança a porta 3129. Pergunta `claude-teste-1` COMPLETED, 450 tokens de entrada e 97 de saída.
- Achado: `workloads.yaml` declarava 0 réplicas para coordinator e worker, que estavam ligados à mão; um apply os desligaria. Corrigido na cópia aplicada e agora no manifesto.
- Não verificado: retomada de sessão, franquia esgotada, MCP, rollback e a cobrança na conta (conferir em claude.ai/settings/usage).
- Rollback: escalar `ao-claude-worker` para 0 e revogar a concessão.

## Correção do orçamento no worker (aplicada em 25/12/2026)

- Origem: `agent-orchestrator` PR #55, commit `64466b2`; CI `Imagem` com sucesso nesse SHA. O worker deixa de reivindicar objetivo de orçamento diferente do do grant.
- Mudança: só o digest de `agent-orchestrator` (coordinator, worker, PR worker e o contêiner AO do worker Claude). Sem migração de banco, sem mudança em Secret ou rede.
- Aplicação: importar o manifesto amd64 `sha256:803f29a40a5a3ac847ae559fd6b5e7d125310aefe8e5a39accdd010737a98895` no containerd do nó, depois `kubectl apply -k k8s/bootstrap/vps-m9`, sem objetivo em execução.
- Verificação: quatro deployments prontos com o digest novo, `/healthz` sem reinícios e um objetivo de orçamento alheio permanece com zero tentativas.
- Rollback: voltar ao digest `sha256:09c04b25a39959e3152444357c1171714a7c42149ec14e83c4a50ecff10ae1a4`, em execução na VPS em 25/12/2026 antes desta mudança. Não ensaiado.

### Resultado na VPS

- `kubectl diff` antes do apply: só a imagem nos quatro deployments. Nenhum objetivo em execução.
- Quatro deployments prontos com `803f29a4…`, sem reinícios.
- `verif-orcamento-alheio-55` (orçamento inexistente): 0 tentativas em 30 s; cancelado em seguida.
- `verif-orcamento-certo-55` (`val-20261224`): `COMPLETED` em 1 tentativa; gastou 1 unidade.
- Imagem baixada do registro pela API, com o token só em memória e hashes conferidos; nenhuma credencial na VPS.
- Rollback não ensaiado.
