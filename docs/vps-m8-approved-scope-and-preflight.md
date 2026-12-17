# M8 — Escopo aprovado e preflight (17/12/2026)

O proprietário aprovou a seleção e a ordem propostas para M8. Isso autoriza avançar a execução depois dos gates técnicos; não aprova ignorar falhas de proveniência, capacidade, autenticação ou rollback.

## Repositórios candidatos

| Onda | Repositório | Motivo e limite |
|---|---|---|
| 1 | [`github-unified-mcp`](https://github.com/vinicius-ssantos/github-unified-mcp) | Upstream MCP obrigatório; manter bearer, allowlist mínima e read-only. Somente candidato interno, sem novo ingresso público. |
| 1 | [`repo-research-mcp`](https://github.com/vinicius-ssantos/repo-research-mcp) | Upstream MCP obrigatório atrás do Gateway; sidecar interno com bearer independente e allowlist explícita. A correção de autenticação foi integrada, mas o artefato publicado ainda requer qualificação final. |
| 2 | [`central-mcp-gateway`](https://github.com/vinicius-ssantos/central-mcp-gateway) | Entrada OAuth/MCP atual. Só depois dos dois upstreams; preservar Gateway local como origem e não combinar migração com upgrade funcional ou troca de estado/issuer. |

## Fora do escopo de migração M8

- `mcp-code-sandbox`: requer Docker daemon; manter local ou desenhar worker separado, sem montar socket Docker no K3s.
- `mcp-dev-workspace`: depende do host de desenvolvimento; manter local até existir worker privado com escopo, recursos, egress e limpeza qualificados.
- `deploy-orchestrator-mcp`: desabilitado e capaz de executar ações de deploy; qualificar autorização e confirmação em fase própria.
- `mcp-social`: desabilitado e stateful (SQLite/PVC); requer backup, restore e integridade de dados demonstrados.
- `vos-studio-mcp`: desabilitado e atualmente sem autenticação no contrato MCP.
- `higgsfield-safety-mcp`: desabilitado; reconciliar dependência/custo separadamente e não ativar chamadas pagas nesta migração.
- BFFs, frontends e `WorkflowEngine`: não são os três upstreams MCP requeridos. O frontend GitHub permanece em Cloudflare Pages; `WorkflowEngine` e aplicações/dados ficam para escopo M10 ou dependência aprovada separadamente.

## Readback de 17/12

- M6 (#7) e M7 (#8) estão encerradas. Readback atual do nó: `srv2278915`, K3s `v1.36.1+k3s1`, `Ready`. O VPS responde pelo Tailscale `100.70.103.115` como `deploy`; o SSH confirmou a host key já fixada para `187.127.1.80` (`HostKeyAlias`), sem aceitar chave nova. O SSH direto pelo IP público segue expirando nesta origem.
- Quotas voltaram ao baseline após M7: total `3000m CPU / 9216Mi` limits. `mcp` tem `200m/2Gi` e está vazio; `bff` e `vos` também estão vazios. Uso atual de CPU limits: `data 700m`, `edge 200m`, `edge-connector 100m`, `monitoring 700m` (total 1700m); requests CPU somam 550m. Não houve alteração de workload/rota.
- Perfil local previamente medido para a onda de três serviços: Gateway `300m/512Mi`, GitHub `400m/512Mi`, Research `300m/512Mi`; total `1000m CPU / 1536Mi`. Soma teórica com 1700m de limits de namespaces ativos é 2700m, margem matemática de 300m no agregado. Essa margem não está distribuída nas quotas certas: a quota `mcp` precisa crescer 800m, e os ensaios locais viram throttling. Não aplicar redistribuição nem reduzir limites antes de inventário fresco por namespace, carga representativa e margem explícita.
- Inventário atual de `mcp`, `bff` e `vos`: zero pods e zero Deployments/StatefulSets/DaemonSets/ReplicaSets/Jobs/CronJobs/HPAs. As quatro CRDs são as nativas do K3s; há 11 objetos AddOn apenas em `kube-system`, sem HelmChart/HelmChartConfig/EtcdSnapshotFile.
- Sobre snapshot fresco, o planejador gerou 6 patches CAS e os seis passaram em `kubectl patch --dry-run=server`: `applied=false`, `promotion_allowed=false`. Plano hipotético reserva 1000m CPU/1536Mi ao MCP, preserva o agregado 3000m/9216Mi e corta 300m das quotas vazias e 500m de reservas ativas. Nenhum patch foi persistido; carga representativa e decisão de margem ainda faltam.

### Métricas atuais do provedor e acesso ao cluster

Consulta somente leitura ao Hostinger VPS 2278915 em 17/12/2026 às 17:18 UTC retornou 48 amostras horárias entre 15/12 15:00 UTC e 17/12 14:00 UTC: CPU host média 3,67%, p95 4,65%, máximo 4,77%; throttling reportado 0 em todas; memória média 1,23 GiB, p95 1,40 GiB, máximo 1,43 GiB de 16 GiB; disco médio usado 4,03 GiB. A janela cobre aproximadamente 47 h, não uma semana completa. São métricas agregadas do host sem os candidatos MCP ativos; não demonstram capacidade por namespace, p95 de serviço nem headroom sob carga M8.

Na mesma sessão, Tailscale ping alcançou `srv2278915` (`100.70.103.115`, 17 ms), mas conexões TCP/22 via SSH normal e `tailscale ssh` foram recusadas pelo Windows (`connectex: socket access forbidden`). O conector Hostinger não oferece operação read-only para executar `kubectl`; portanto não houve readback atual de ResourceQuota/pods Kubernetes. Usar as quotas listadas acima somente como snapshot anterior, e não alterar limites com base nas métricas do host.

## Digests reconciliados

`docker buildx imagetools inspect` em 17/12 confirmou que as tags GHCR `main` ainda apontam para os mesmos filhos `linux/amd64` avaliados em 16/12; os índices acima deles mudaram, portanto continuar usando o digest do manifesto da plataforma, nunca a tag nem o índice sem revisão.

| Repositório | Índice `main` | Filho `linux/amd64` |
|---|---|---|
| Gateway | `sha256:5fa796a78e5ddd06733718f3cdb883f5c685ca34a181686e776a575075e8d593` | `sha256:a12ced5d74cdb9e5090d83dce06e850decdd3e61a79f3f8e4404d4e4112c607c` |
| GitHub MCP | `sha256:271adae742b45c126e0033dba6616b88873f0202ec8113b119cd615dcaf8fadc` | `sha256:646a36ce3922de5ea10d97e26f9aee12076f160b39ebdde6aa4ef91661b6a3fb` |
| Repo Research | `sha256:440e65b9885e3855dee1403f03fad9fcb0915ac9a19b27c247faf126540c5793` | `sha256:1cd0841f1b67d38efa1fa61e7a4679d2e6fe035fca3bf88e79d05c61e14f22fc` |

Esses digests `main` confirmam disponibilidade/plataforma, não assinatura independente. Scan inicial com Trivy 0.77.0 e DB `2026-12-17T13:12:33Z`: 51 HIGH/0 CRITICAL por imagem no Debian 13, com 13 CVEs distintas; apenas dois registros para `CVE-2026-150246` tinham versão Debian corrigida disponível. As outras 49 ocorrências não tinham `FixedVersion` no feed Debian usado. Para remover a superfície residual sem ignorar findings, os três Dockerfiles migraram para Python Alpine pinado por digest: Python 3.12 Alpine no Gateway, 3.13 no GitHub MCP e 3.11 no Repo Research; `sqlite-libs=3.54.1-r1` permanece pinado. Builds de produção locais passaram; o mesmo Trivy/DB encontrou 0 HIGH, 0 CRITICAL e 0 HIGH corrigíveis em cada artefato. Repo Research foi publicado em GHCR no merge `1747f54d3b455788af596c9a02f425af37f12c38`, índice `sha256:440e65b9885e3855dee1403f03fad9fcb0915ac9a19b27c247faf126540c5793`; revarredura do digest publicado em 17/12: Alpine 3.25.1, 0 HIGH/0 CRITICAL. GitHub MCP foi publicado no merge `72dbc348c57efeaa56117cbd4f2dca5817c915e3`, índice `sha256:271adae742b45c126e0033dba6616b88873f0202ec8113b119cd615dcaf8fadc`; revarredura do digest publicado em 17/12: Alpine 3.25.1, 0 HIGH/0 CRITICAL. Ambos incluem manifesto OCI `unknown/unknown` de attestation; GHCR não confirmou assinatura independente. Gateway foi publicado em v0.51.5 no merge `bbb73af9be60e3ccb82953aae1de325fbe0a51d3`, índice `sha256:5fa796a78e5ddd06733718f3cdb883f5c685ca34a181686e776a575075e8d593`, filho linux/amd64 `sha256:a12ced5d74cdb9e5090d83dce06e850decdd3e61a79f3f8e4404d4e4112c607c`; revarredura do digest publicado em 17/12: Alpine 3.25.1, 0 HIGH/0 CRITICAL.

## Revalidação Alpine dos findings HIGH (17/12/2026)

Os PRs [Gateway #467](https://github.com/vinicius-ssantos/central-mcp-gateway/pull/467), [GitHub MCP #493](https://github.com/vinicius-ssantos/github-unified-mcp/pull/493) e [Repo Research #17](https://github.com/vinicius-ssantos/repo-research-mcp/pull/17) foram mesclados com checks obrigatórios verdes. CI main e publicação GHCR passaram para os três. Suítes Alpine nos commits dos PRs: Gateway 2.711 passed/4 xfailed; GitHub MCP 3.179 passed/20 skipped/16 deselected; Repo Research 100 passed/10 deselected. Revarreduras dos três digests GHCR publicados com Trivy 0.77.0 e a DB válida atualizada em `2026-12-17T13:12:33Z`: Alpine 3.25.1, 0 HIGH/0 CRITICAL/0 HIGH corrigíveis em cada imagem.

## Gates ainda fechados

- As issues de qualificação upstream [Gateway #463](https://github.com/vinicius-ssantos/central-mcp-gateway/issues/463), [GitHub MCP #489](https://github.com/vinicius-ssantos/github-unified-mcp/issues/489) e [Repo Research #13](https://github.com/vinicius-ssantos/repo-research-mcp/issues/13) continuam abertas. PRs de correção e publicação foram integradas, mas E2E autenticado autorizado, proveniência confiável e riscos residuais ainda não foram reconciliados por artefato.
- PRs de preparação estão integradas: Repo Research #15 (bearer no sidecar), GitHub MCP #492 (isolar ferramentas de build do runtime) e Gateway #466 (vincular provenance à fonte final). Isso não fecha as três issues de qualificação.
- `gh attestation verify` em 17/12 não encontrou attestations assinadas nos três manifests do OCI. A consulta da API de attestations do GitHub para o Gateway retornou HTTP 404; os três repositórios são privados. O BuildKit publica metadados de provenance anexados, mas isso não é uma assinatura independente.
- `git-authority-platform` declara GAP-M0 `NO_GO`, sem consumidor ou signer de produção; não é o signer M8.
- Por autorização do proprietário, foi provisionado um signer offline de operador em Windows `CurrentUser\My`: ECDSA P-256, chave privada não exportável, expiração `2028-12-17`. O fingerprint SPKI SHA256 é `72b7fab0af2252c88f1719640e088014aa58a554e8c69df20d882a4671005f0e`; a chave pública está em [`security/m8-offline-signer.pem`](../security/m8-offline-signer.pem). O `.env` local em `%LOCALAPPDATA%\PlatformVpsOperations\m8-signing\.env` contém somente store, thumbprint e fingerprint; não contém chave privada. O utilitário de assinatura exige digest de statement confirmado explicitamente.
- A validação criptográfica Ed25519/ECDSA com chaves descartáveis passou (17 testes). A revisão automática bloqueou o uso da chave pelo agente; o operador então executou o helper localmente. As três assinaturas ECDSA P-256 foram verificadas com o fingerprint pinado, commits e workflows esperados.
- Os manifests OCI exatos de índice, runtime `linux/amd64`, attestation, SBOM e SLSA foram coletados via Docker CLI e seus digests/descritores conferidos. Os statements foram assinados e verificados nos bundles locais `%LOCALAPPDATA%\PlatformVpsOperations\m8-signing\evidence\`; hashes e coordenadas estão em [`vps-m8-private-artifact-trust.md`](vps-m8-private-artifact-trust.md). Assinaturas e bundles não foram commitados.
- O helper `scripts/sign-vps-m8-prepared-releases.ps1` permite repetir o processo localmente: revalida hashes, exige confirmação digitada, assina e verifica as três evidências.
- GitHub Actions não tem runner registrado para o repositório de infraestrutura. Não existe canal de deploy com token Kubernetes; não adicionar kubeconfig administrativo nem token duradouro.
- A prévia `m8-wave1-preview` usa os novos filhos GHCR pinados e continua inerte: zero réplicas, sem namespace criado, Secrets ou rota. Verificador e 22 testes offline passaram. `kubectl apply --dry-run=server --validate=strict` passou contra a API VPS com namespace `mcp` apenas no fluxo de validação; não persistiu recursos. Isto não substitui E2E autenticado nem egress qualificado.
- PRs de correção upstream [Gateway #467](https://github.com/vinicius-ssantos/central-mcp-gateway/pull/467), [GitHub MCP #493](https://github.com/vinicius-ssantos/github-unified-mcp/pull/493) e [Repo Research #17](https://github.com/vinicius-ssantos/repo-research-mcp/pull/17) foram mesclados com checks obrigatórios verdes. CI main e publicação GHCR passaram nos três; todos os novos digests foram reescaneados.
- Validações Alpine nos commits dos PRs: Gateway 2.711 passed/4 xfailed; GitHub MCP 3.179 passed/20 skipped/16 deselected; Repo Research 100 passed/10 deselected. CI de PR e main passou nos três. Os testes de arquitetura/supply-chain foram atualizados para aceitar somente as tags Alpine pinadas por digest.
- O merge do GitHub MCP acionou o workflow já configurado `Deploy Cloudflare Worker to production`, concluído com sucesso em `50099697317`. O PR alterou apenas Dockerfile/teste; nenhum arquivo de código/configuração do Worker mudou. Registra-se o redeploy automático como efeito do workflow existente; M8 ainda não migrou workloads para o VPS.
- Docker Scout exige login Docker e não foi usado. Trivy local gerou scans novos sem enviar token à VPS. Nenhuma alteração de quota, workload, rota ou tráfego foi aplicada.
- O compose local observado não representa o candidato M8: Gateway executa `v0.43.0` (a imagem candidata publicada é v0.51.5), `/readyz` mostra owner mode local com operações dinâmicas habilitadas, e o sidecar Repo Research local está em restart loop (`RuntimeError`). Não usar esse compose como evidência de OAuth ou homologação; nenhuma variável/valor secreto foi exibido e nenhum serviço foi alterado nesta inspeção.
- Tentativas read-only de `gateway.status` e `gateway.upstream_capabilities` pelo conector ChatGPT Gateway MCP OAuth v2 retornaram MCP `-32603 Internal error` nos dois vínculos disponíveis. Essa integração não forneceu readback de estado/catálogo nem evidência adicional do fluxo OAuth M8.

**Decisão operacional:** as três correções CVE foram mescladas/publicadas e os digests passaram Trivy com 0 HIGH/0 CRITICAL; statements detached dos três artefatos foram assinados e verificados. M8 continua em `NO-GO`: capacidade real sustentada não foi demonstrada, OAuth/upstreams reais não foram homologados, egress controlado e rollback/continuidade não foram ensaiados. Nenhum workload ou rota foi ativado no VPS; o Gateway atual permanece origem ativa.
