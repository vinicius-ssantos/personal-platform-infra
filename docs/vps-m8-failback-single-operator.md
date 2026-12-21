# M8 — procedimento de failback com operador único

Estado em 21/12/2026: **preparado, não qualificado para execução**. O gate
continua aberto até que o caminho efetivo de troca seja implementado e ensaiado.
O workflow `m8-failback-guard.yml` é somente leitura: ele não troca a rota.

## Autoridade e emergência

O proprietário pode operar e administrar Cloudflare. O acesso de
superadministrador é uma exceção de recuperação de emergência, não uma prova
de que o guard bloqueia todas as alterações. No procedimento normal, somente
uma troca submetida ao guard qualificado poderá mudar o destino. O controle
atual exige um reviewer GitHub e proíbe autoaprovação; esta configuração não
foi alterada para contornar o controle existente. Antes de operar com uma só
pessoa, é necessário definir e configurar uma proteção compatível com operador
único, preservando auditoria e sem ignorar regras de revisão existentes.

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
