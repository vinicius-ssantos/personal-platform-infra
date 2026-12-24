# M8 — procedimento de failback com operador único

Em 22/12/2026, o procedimento segue **sem qualificação para execução**. O gate
continua aberto até que o caminho efetivo de troca seja implementado e ensaiado.
O workflow `m8-failback-guard.yml` é somente leitura: ele não troca a rota.

## Decisão de 24/12/2026: failback manual

Esta seção substitui, como critério da M8, o caminho de troca de rota guardado por atestação descrito abaixo, que fica como histórico.

O canário (`m8-gateway.vinissiuss.io`) e o Gateway legado (hostname ngrok, no PC do operador) têm endereços diferentes. Voltar ao legado não altera rota: o cliente passa a usar o conector legado, com autorização própria.

Procedimento:

1. Manter o PC ligado, com o Gateway legado e o wake proxy disponíveis.
2. No cliente, conectar ou reconectar o conector legado (novo login).
3. Validar `gateway.status` e uma leitura de repositório. Se a autorização falhar, continuar na M8 e não desligar o canário.
4. Para retornar, usar o conector M8.

Riscos aceitos pelo operador: failback manual, com novo login; nenhuma verificação automática; sem destino de retorno se o PC estiver desligado.

O workflow `m8-failback-guard.yml` não é requisito de aceite e não troca rotas.

### Ensaio de 24/12/2026

- O operador fez autorização nova no legado pelo cliente Claude (client ID `chatgpt`, login e consentimento).
- `gateway.status`: `central-mcp-gateway` local v0.55.0, `ready`, catálogo `ff741c2f83053bf9`; GitHub e Repo Research `available`.
- `repo.list_files` em `vinicius-ssantos/personal-platform-infra` retornou a árvore da `main`.
- O fixture do canário (`test-repo-delete-me`) foi negado no legado: as allowlists de repositórios são diferentes.
- `workspace` respondeu `unreachable`; está fora da M8.
- Logo depois, `gateway.status` no M8 seguiu `ready` (v0.54.0).

Atenção: o legado tem owner mode ativo, com ações destrutivas e publicação externa permitidas. Desconectar ou restringir o conector quando não estiver em uso.

## Autoridade e emergência

O proprietário pode operar e administrar Cloudflare. O acesso de
superadministrador é uma exceção de recuperação de emergência, não uma prova
de que o guard bloqueia todas as alterações. No procedimento normal, somente
uma troca submetida ao guard qualificado poderá mudar o destino. O proprietário
decidiu adotar a regra de operador único abaixo no lugar do segundo revisor.

## Regra de operador único

- O Environment `m8-failback` fica sem reviewer obrigatório e com **wait timer
  de 5 minutos**, restrito à `main`. A configuração é manual, nas settings do
  GitHub; este repositório não a aplica.
- O disparo exige `confirmation=FAILBACK` e um motivo de 10 a 200 caracteres.
  Ambos são conferidos antes de consumir o desafio.
- Depois da espera, o job confere que passaram ao menos 5 minutos desde o
  consumo do desafio (falha se o timer não estiver configurado) e revalida a
  prova.
- Continuam valendo assinatura Ed25519, desafio de uso único, validade de 15
  minutos, execução só na `main` e sem re-run. Dispare o guard até cerca de 9
  minutos depois de emitir o desafio e a prova, ou a espera os fará expirar.
- O resumo do run registra operador, horário e motivo. O repositório é público:
  não escreva dados sensíveis no motivo.

Risco aceito: não há segunda conferência. Quem controlar a conta do proprietário
passa pelo guard sozinho. Isso não qualifica o gate de failback: seguem
pendentes o ensaio real no Actions, a ferramenta de atestação no cliente e o
caminho efetivo de troca. M8 continua **NO-GO**.

Em emergência, o superadministrador pode restaurar serviço diretamente; registrar
horário UTC, motivo, operador, destino anterior e novo, referência da mudança e
resultado, sem credenciais. Fazer readback da rota e da saúde após a ação e
revisar o evento posteriormente. Esta exceção não aprova uma migração nem
substitui o ensaio OAuth; pode causar interrupção de sessões quando issuers ou
estados forem diferentes.

## Preparação do failback normal

1. Registrar o estado atual do túnel, destino, versão da configuração e catch-all;
   verificar a saúde do destino legado e preservar uma forma de restaurar o M8.
2. Confirmar os endpoints reais do cliente, issuer, callback e recurso. A sessão
   legada no hostname ngrok comprova acesso àquele issuer; ela não prova que o
   mesmo cliente funcionará no hostname M8 depois de trocar a rota.
3. Fazer nova autorização pelo cliente no destino efetivo e registrar, sem
   segredos, horário, identidade do serviço, resultado e referência verificável.
   Se não for possível demonstrar autorização para a topologia proposta, parar.
4. Validar uma ferramenta de leitura e o catálogo necessário no cliente real.
   Se houver `invalid_grant`, falha de autenticação, discrepância de issuer ou
   catálogo, parar. Readiness e discovery não substituem essas chamadas.
5. Executar o guard qualificado com a evidência recente. Confirmar que a rota
   atual continua igual à capturada; conflito ou evidência expirada bloqueia a
   troca. Nenhuma implementação de troca automática está qualificada ainda.
6. Após futura troca autorizada, confirmar destino, saúde, autenticação e leitura
   pelo cliente. Em falha, restaurar somente a configuração anteriormente
   capturada, após conferir alterações concorrentes, e repetir o readback.

## Evidência necessária para fechar o gate

- Caminho real de troca com controle de estado concorrente e bloqueio anterior à
  escrita quando a autorização não estiver disponível; ensaiar os ramos negativo
  e positivo em ambiente isolado ou janela operacional controlada.
- Confirmação de autorização do cliente para o issuer e a rota efetivos, sem
  expor tokens, e readback após troca e restauração.
- Registro do procedimento de operador único e da exceção de emergência, com
  evidência de que os controles de revisão aplicáveis continuam respeitados.

O run `50867737352` só prova que uma entrada `not-verified` impede o job de
preflight protegido; não prova bloqueio de uma operação real de troca.

## Readback dos conectores no cliente — 21/12/2026 20:25 UTC

Foram feitas chamadas `gateway.status` somente leitura pelos dois vínculos do
conector `Gateway MCP — OAuth v2` e pelo conector separado `Gateway MCP M8 -
leitura`. Os dois vínculos OAuth v2 responderam com o mesmo serviço
`central-mcp-gateway`, versão `0.46.3`, ambiente `local`, status `ready`, revisão
de catálogo `f494202ca4657124` e 69 ferramentas. O conector M8 respondeu com
`m8-gateway-canary`, versão `0.54.0`, ambiente `production`, status `ready`,
revisão `9677a2b9a532a8bc` e 73 ferramentas internas.

Isto confirma que as chamadas desta sessão alcançaram dois serviços distintos e
que ambos responderam nesse instante. O resultado do conector M8 não identifica
o issuer/grant armazenado pelo outro cliente; os dois vínculos do OAuth v2
continuam apontando ao serviço legado. Não houve chamada de ferramenta privada,
reautorização, alteração de configuração ou troca de rota. Portanto, este
readback não prova que o grant do cliente permanecerá válido depois de uma
mudança de destino e não fecha o gate de failback. O PR #446 integrou apenas
testes do modelo isolado; a CI pós-merge passou no run #50891175543.

Na mesma sessão, uma busca read-only por `confirm_failback_readiness` retornou
zero resultados tanto no vínculo OAuth v2 legado quanto no conector M8. A
atestação Ed25519 proposta ainda não está disponível em nenhum runtime; nenhum
proof foi emitido. O guard atual continua aceitando apenas o enum e timestamp
informados manualmente, sem verificar assinatura de uma sessão OAuth. Assim, a
prova criptográfica não pode ser conectada ao workflow nesta versão e nenhuma
troca real deve ser autorizada com base nela.

## Revalidação do runtime e origem do App — 21/12/2026 21:16 UTC

Uma nova consulta read-only pelo vínculo `Primary` identificou
`central-mcp-gateway` v0.46.3, ambiente `local`, status `ready`, revisão
`f494202ca4657124`, com GitHub, Repo Research e Sandbox disponíveis. O status
não inclui a ferramenta de atestação adicionada na release v0.55.0. A chamada
de capabilities para o mesmo vínculo terminou em erro interno MCP, portanto
nenhum resultado de capability foi inferido dessa chamada. O segundo vínculo
`Gateway MCP — OAuth v2` falhou internamente ao consultar status e
capabilities; a conexão visual não foi tratada como prova de grant funcional.

O conector separado `Gateway MCP M8 - leitura` respondeu
`m8-gateway-canary` v0.54.0, ambiente `production`, `ready`, com 73 ferramentas
internas e GitHub/Repo Research disponíveis. Uma busca autenticada do nome
`confirm_failback_readiness` retornou zero resultados no canário. A ferramenta
foi implementada e publicada no código/imagem v0.55.0 do Gateway, mas não está
presente em nenhum dos dois runtimes consultados e nenhum proof foi emitido.

Inspecionei em modo somente leitura o pacote Plugin Creator do App
`Gateway MCP M8`. Ele contém somente `.app.json` com o vínculo ao App hospedado
e metadados de apresentação. Não contém fonte ou definição de ferramentas MCP.
Editar/publicar esse pacote não atualizaria os schemas entregues pelo App;
nenhuma alteração foi feita nele. A ação técnica necessária para avançar é
implantar/configurar a release v0.55.0 no issuer que se pretende comprovar,
provisionar sua chave privada pelo mecanismo local seguro sem expô-la e
atualizar a lista de ferramentas do App hospedado. Para autorizar um failback
ao legado, a prova deverá ser emitida pelo issuer legado efetivo, com recurso,
cliente e chave pública pinada correspondentes; uma prova emitida pela M8 não
serve como prova de grant no issuer legado.

Sem esses passos, a implementação v0.55.0 é apenas evidência de código e não
fecha o gate operacional. Nenhuma rota, quota, workload, segredo ou configuração
de túnel foi alterada nesta revalidação. M8 permanece `NO-GO`.

## Candidato local v0.55.0 e rollback — 21/12/2026 22:25 UTC

Foi preparado no slot local verde o digest publicado v0.55.0
`sha256:c15726809bf01ac49a135b57efe7bb548531fe18816281b4665929a8c6cdd436`.
A allowlist verde preservou as entradas lidas do slot azul e adicionou somente
`gateway.confirm_failback_readiness`. A chave Ed25519 do candidato foi criada
localmente, protegida com DPAPI em repouso e injetada no contêiner verde pelo
Compose; nenhum valor privado foi registrado ou exibido. O healthcheck do
candidato retornou saudável. Uma primeira tentativa de configuração falhou
porque a allowlist continha `social.cancel_post`; o erro sanitizado identificou
o nome desconhecido, a allowlist foi corrigida e o candidato então iniciou.

Com o candidato pronto, o slot local foi selecionado para verde. As chamadas
`gateway.status` e `gateway.upstream_capabilities` pelo link OAuth legado
retornaram erro interno MCP. O slot foi revertido pelo procedimento
blue/green para azul; readback subsequente confirmou
`central-mcp-gateway` v0.46.3, ambiente `local`, `ready`, revisão
`f494202ca4657124`. Os dois slots ficaram saudáveis após o rollback. Não houve
alteração de hostname, DNS, túnel Cloudflare, rota VPS, quota ou workload M8.

Este ensaio prova que a imagem e a chave podem iniciar no slot verde e que o
rollback local para o Gateway anterior funciona. Ele **não** prova que o App
ChatGPT carregou o schema novo, que o cliente executou a ferramenta ou que
recebeu/validou uma atestação. O erro interno durante a promoção deixa a
compatibilidade do cliente sem qualificação. O slot azul permanece ativo; o
slot verde está preservado como candidato. O gate de failback e a M8 continuam
`NO-GO`.

## Verificação criptográfica conectada ao preflight — 21/12/2026

O workflow `m8-failback-guard.yml` agora exige um challenge e a atestação
Ed25519 retornada por `gateway.confirm_failback_readiness`. Antes de acessar o
Environment protegido, o job verifica assinatura, challenge, issuer, recurso
MCP, client ID, nome/versão do serviço, canonicalização do payload e validade
de 15 minutos. O verificador usa somente `node:crypto`; não recebe nem consulta
tokens OAuth. A chave pública pinada fica em
`config/m8-legacy-failback-attestation-public-key.b64`.

Cinco testes locais passaram: prova válida, assinatura/challenge adulterados,
claims de identidade divergentes, timestamps expirados/futuros e entradas
malformadas. O mesmo teste foi adicionado ao CI. Isso substitui o campo manual
de status/horário por uma prova criptográfica, mas ainda não demonstra o caminho
positivo no GitHub Actions: a ferramenta não estava exposta na sessão do
cliente e o schema novo não foi carregado pelo App. O run negativo
[#50924737588](https://github.com/vinicius-ssantos/personal-platform-infra/actions/runs/50924737588)
rejeitou uma prova malformada antes do Environment protegido; o job de
readback Cloudflare foi ignorado. A prova também não faz
introspecção do grant nem protege alterações Cloudflare feitas fora do
workflow. O challenge é fornecido pelo chamador e seu uso não é armazenado nem
invalidado; uma prova válida pode ser reapresentada durante a janela de 15
minutos. Por isso este preflight não funciona como autorização de uso único e
não deve ser ligado a mutação de rota sem acrescentar consumo anti-replay.
Nenhuma rota foi alterada. O gate de failback e a M8 permanecem
`NO-GO` até haver emissão pelo cliente real, validação positiva/negativa no
workflow e controle qualificado sobre o caminho de mudança da rota.

## Challenge de uso único — implementação em branch — 22/12/2026

Para fechar a limitação de replay, o branch
`feat/m8-single-use-failback-challenge-20261222` adiciona um workflow que gera
challenge aleatório de 24 bytes e o guarda em artefato identificado pelo run,
com retenção de um dia. O guard exige o ID desse run, valida pela API do GitHub
que o run veio do workflow de challenge em `main`, terminou com sucesso e tem
menos de 15 minutos, baixa o artefato e compara o valor. O grupo de concorrência
por challenge serializa tentativas iguais. Depois da assinatura Ed25519 passar,
o job apaga o artefato por API; se já tiver sido consumido, a repetição falha
antes do Environment protegido. A permissão `actions:write` fica limitada ao
job de validação e serve somente para consumir o artefato. O job Cloudflare
continua read-only.

Seis testes locais cobrem consumo válido, replay, challenge divergente,
challenge expirado, run de origem não confiável e falha da API ao apagar o
artefato; onze testes combinados com o verificador Ed25519 passaram, e os três
workflows passaram na validação YAML. O PR #455 integrou a implementação no
commit `bb31a6eaa2cc78935299c0ccd7262567c410f8d5`; o CI pós-merge #50935885096
passou. O workflow emissor completou em `main` no run
[#50935928473](https://github.com/vinicius-ssantos/personal-platform-infra/actions/runs/50935928473).
A revisão automática bloqueou uma tentativa de disparo negativo com proof
inválido antes de criar run; não tentei contornar nem repetir a ação. Portanto
emissão está observada, mas consumo pelo guard, rejeição real, caminho positivo
e replay real seguem sem evidência Actions. Também faltam ferramenta acessível
pelo cliente, segundo reviewer e decisão de governança para o bypass Cloudflare
do administrador. Nenhuma rota foi alterada; o gate de failback e M8 permanecem
`NO-GO`.

## Contrato REST do emissor em 22/12/2026

O [run 50935928473](https://github.com/vinicius-ssantos/personal-platform-infra/actions/runs/50935928473)
devolveu `path=.github/workflows/m8-failback-challenge.yml`, `workflow_id=463207836`,
`head_branch=main`, `event=workflow_dispatch` e `run_attempt=1`.
O repositório do run e o de origem são `vinicius-ssantos/personal-platform-infra`.
O [endpoint do run](https://docs.github.com/en/rest/actions/workflow-runs#get-a-workflow-run)
separa o caminho da referência. Em `98ee3e7` o consumidor esperava o sufixo
`@refs/heads/main`. Um teste com o caminho observado reproduziu
`UNTRUSTED_CHALLENGE_RUN` antes da consulta de artefatos.

O consumidor confere os campos separadamente e exige a primeira tentativa.
Se o emissor for recriado com outro ID, revisar a identidade antes de atualizar
o valor fixado. Para novo challenge, emitir um novo run em vez de reexecutar o antigo.
Com Node 24.15.0, `node --test scripts/tests/consume-m8-failback-challenge.test.mjs`
passou em 18/18 casos. Uma reprodução local com os metadados REST desse run e
do artefato, nonce sintético e transporte simulado aceitou idade de 60 s e
rejeitou 901 s. Nenhum artefato real foi consumido. Continuam pendentes a
atestação do cliente, o consumo e a recusa de replay no Actions e o controle
da troca efetiva. Estado da M8 **NO-GO**.

## Diagnóstico do candidato local em 22/12/2026

No Compose da instalação local, o mapa `environment` do verde continha apenas
os dois overrides da atestação. Ao sobrescrever o mapa herdado perderam-se
as demais entradas do serviço base. O candidato v0.55.0 em `127.0.0.1:8042`
devolvia HTTP 200 em `/readyz` com OAuth desativado e estado em memória.
Discovery do servidor de autorização e do recurso protegido na raiz e em
`/mcp` devolvia 404. O azul v0.46.3 usava OAuth e Redis. Isso identifica
uma incompatibilidade concreta. Não há correlação suficiente para atribuir
o erro `-32603` da tentativa anterior a uma causa única.

A correção local mesclou explicitamente o mapa de ambiente do serviço base
no verde e preservou os dois overrides. O Compose versionado em `main` já
herda a configuração base. Nenhuma personalização local foi copiada para ele.
Após recriar apenas o verde com o digest anterior, às 03:41 UTC, OAuth estava
ativo e Redis saudável. Os três documentos responderam 200. Emissor,
recurso, PKCE, autenticação do cliente e refresh passaram na verificação
de loopback. O [procedimento local](gateway-bluegreen-preflight.md#reusing-a-reviewed-running-oauth-candidate)
passa a validar esses pré-requisitos antes de selecionar o slot. O teste
`python -m unittest discover -s tests -p 'test_gateway_bluegreen_promotion.py' -v`
cobre 24 cenários isolados, incluindo troca da imagem durante a verificação.

O [catálogo do App no cliente](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt)
precisa ser conferido separadamente após a seleção. O healthcheck local
não demonstra que o cliente recebeu o schema, usou o vínculo correto ou
conseguiu emitir uma atestação. M8 permanece **NO-GO**.

## Revisão e validade do preflight em 22/12/2026

Às 04:14 UTC a API de Environments informou para `m8-failback` um reviewer
(o proprietário), `prevent_self_review=true` e `can_admins_bypass=true`.
A listagem de colaboradores devolveu somente o proprietário. O
[controle do GitHub](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)
impede que o iniciador aprove o próprio job. O
[privilégio administrativo](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/review-deployments)
exige tratamento como exceção. Não foi usado, e nenhuma proteção foi alterada.

O primeiro job confere a prova e o run emissor antes do download, baixa o
artefato esperado, verifica novamente a assinatura e compara o nonce. Depois
do DELETE com HTTP 204, a mesma validação de admissão é reaplicada por GET
ao run e à listagem de artefatos. Só a listagem válida, completa e vazia
satisfaz o teste de rejeição. Erro de API, resposta ambígua, expiração ou
artefato ainda presente impedem o avanço. O resumo distingue consumo de
rejeição na admissão. Esse readback interno não constitui um segundo disparo
independente. Para evidência de ponta a ponta registrar o run positivo e a
recusa de uma segunda submissão da mesma prova válida e ainda recente.

Apenas o horário de criação do challenge verificado passa do primeiro job
ao segundo. Após a espera no Environment, o segundo job consulta o
[histórico de revisão do próprio run](https://docs.github.com/en/rest/actions/workflow-runs#get-the-review-history-for-a-workflow-run)
com permissão `actions:read`. Exige aprovação humana identificável para o
Environment `m8-failback` de ID `31533637389`, independente do iniciador.
Rejeita reexecução, ausência de registro, bypass explícito, bot, divergência
de identidade ou ambiguidade. Confere a idade do challenge e verifica de novo
a prova assinada antes do passo que recebe a credencial Cloudflare. Expiração
requer novo challenge e nova prova. A ação continua somente de leitura na
Cloudflare. Essa verificação não substitui nem modifica as regras da plataforma.

O [run anterior 50823061157](https://github.com/vinicius-ssantos/personal-platform-infra/actions/runs/50823061157)
teve revisão e disparo pelo mesmo usuário. A reprodução local com os campos
de identidade pseudonimizados e a igualdade preservada recusou essa combinação
com `INDEPENDENT_REVIEW_REQUIRED`. Isso preserva o valor histórico daquele
preflight de leitura e explicita por que ele não autoriza uma troca.

Não há segundo operador disponível para o procedimento normal observado.
A solução requer um revisor independente elegível e designado conforme a
governança aplicável. Testes isolados e o ajuste do workflow não constituem
essa aprovação. M8 continua **NO-GO**.

## Estado da rota e do cliente em 22/12/2026

Após o operador informar novo login no App legado, às 04:19 UTC os vínculos
`Primary` e `Gateway MCP — OAuth v2` retornaram `central-mcp-gateway`
local v0.55.0, `ready` e catálogo `ff741c2f83053bf9`. Nos dois vínculos,
`gateway.explain_authorization` devolveu `allowed=true`, `catalog.allowed`,
escopo `gateway:read` e nenhuma confirmação de execução para
`gateway.confirm_failback_readiness`. O inventário desta sessão continuou
com 34 ferramentas do App e sem a de atestação. Ainda não foi possível
vincular um grant novo à rota efetiva nem obter uma prova. O servidor
assina `iss` da configuração e `aud` recebido na chamada. A mera indicação
de outro recurso pelo chamador não demonstra que aquele host foi usado.

As leituras das 04:23:32 e 04:24:19 UTC pelo conector Cloudflare com acesso
granular confirmaram a mesma identidade, gestão remota, túnel saudável e
configuração de versão 14. A projeção dos campos de cada leitura passou em
`scripts/assert-m8-cloudflare-route.ps1`. As regras são, nesta ordem,

1. `m8-gateway.vinissiuss.io` para `http://m8-gateway-canary.mcp.svc.cluster.local:8080`, sem condição de caminho.
2. Regra incondicional `http_status:404`.

O modo `-RouteOnly` do guard confere duas vezes identidade por SHA-256 do
UUID, origem da configuração, saúde, versão, WARP desativado, estrutura e
destinos exatos. Não solicita o token de execução do túnel. Os testes
`pwsh -NoProfile -File scripts/tests/assert-m8-cloudflare-route.test.ps1`
aceitaram o caso de referência e rejeitaram 26 divergências, entre elas
outra identidade com o mesmo nome, outra versão com o mesmo serviço,
regras extras, alterações de origem e filtros de caminho. Revisar em PR
qualquer alteração legítima do estado de referência antes de nova tentativa.

O [contrato de atualização da Cloudflare](https://developers.cloudflare.com/api/tunnels/config/methods/update/)
observado expõe conta, túnel e `config`. Não foi identificada uma
precondição de versão ou `If-Match` documentada para essa operação. Uma
nova leitura não elimina a corrida entre a leitura e a escrita. O guard
ainda não controla uma troca de destino e não impede edição externa pelo
superadministrador. Esses dois readbacks não ocorreram após failback.
Não houve alteração da rota, do Environment ou da VPS. M8 **NO-GO**.
