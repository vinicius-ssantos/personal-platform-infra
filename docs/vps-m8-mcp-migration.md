# VPS-M8 — Preparação independente da migração MCP

> Atualização 17/12/2026: o escopo de três repositórios e a ordem de ondas foram aprovados. M6/M7 estão encerradas. Consulte [`vps-m8-approved-scope-and-preflight.md`](vps-m8-approved-scope-and-preflight.md) para o readback e blockers atuais; os estados M6/M7 e digests descritos abaixo são histórico de preparação de 16/12.

Data: 16/12/2026 (consulta UTC). Estado: preparação, sem deploy.

## Evidência observada
Gateway MCP consultado: ambiente local, v0.46.3, ready, OAuth habilitado, Redis configurado, catálogo com 69 ferramentas, revisão f494202ca4657124, fingerprint 78e60c2b. GitHub e Repo Research obrigatórios; workspace e sandbox opcionais habilitados; deploy, social, VOS e Higgsfield desabilitados. O status do circuito não comprova execução real de ferramentas. A chamada workspace.list da sessão anterior falhou; repo.list_files do personal-platform-infra funcionou. Não assumir equivalência entre catálogo do cliente e catálogo upstream.

Fontes versionadas: docs/runtime-contracts.md, docs/service-integration-matrix.md, docs/gateway-bluegreen-preflight.md, docs/vps-m7-deploy-gitops.md, k8s/overlays/vps/kustomization.yaml, ingress-vps.yaml e runtime-env-vps.yaml. Referência de baseline: platform-vps-operations/evidence/M0-benchmark-vps-20261215.md (containers isolados, sem OAuth/E2E).

## Inventário e ondas propostas

| Serviço | Papel ativo | Onda | Contrato declarado | Estado |
|---|---|---|---|---|
| github-unified-mcp | obrigatório | 1 | 8765 /healthz, bearer, allowlist, read-only | digest legado no overlay; revisão atual pendente |
| repo-research-sidecar | obrigatório | 1 | 8081, /readyz conforme matriz, bearer interno | digest legado; revisão atual pendente |
| central-mcp-gateway | entrada OAuth | 2 | 8080 /healthz /readyz, OAuth/bearer, Redis | local v0.46.3; digest VPS não conciliado |
| mcp-dev-workspace | opcional habilitado | 3 | contrato e topologia a reconciliar | sem app base na árvore consultada; erro de listagem |
| mcp-code-sandbox | opcional habilitado | 3 | host local 8766 /mcp conforme matriz | sem app base; manter isolamento, sem socket no cluster |
| deploy-orchestrator-mcp | desabilitado | 4 condicional | 8000 /healthz, API key | não habilitar por migração |
| mcp-social | desabilitado | 4 condicional | 8080 /health, SQLite | dados exigem M6/restore e inventário |
| vos-studio-mcp | desabilitado | 4 condicional | 8000 /health | não habilitar por migração |
| higgsfield-safety-mcp | desabilitado | 4 condicional | reconciliar com higgsfield-facade | sem ativação ou chamada paga |

BFFs, workflow-engine e demais aplicações não compõem a primeira onda; reconciliar com M10 ou dependência comprovada. Ondas são proposta técnica, não autorização de deploy.

## Divergências bloqueantes
- O overlay VPS fixa digests documentados em junho de 2026; não há prova de correspondência com a release ativa atual. Image ID local não é digest do manifesto OCI. Não reutilizar tags móveis nem promover digest sem revisão, arquitetura linux/amd64, proveniência, scan e CI.
- O overlay inclui toda a base e ingressos para GitHub, deploy, social, workflow e BFFs; selecionar apenas recursos necessários, sem ativação de novos ingressos. A instrução legada de VPS_KUBECONFIG administrativo conflita com M7: não seguir.
- Gateway VPS declara issuer/public base URL mcp-gateway.__VPS_DOMAIN__; conferir o issuer, audiência, metadados e redirect URI efetivamente usados pelos clientes antes de mudar. Não presumir que sessão, refresh token ou chaves são portáveis.
- A topologia atual do workspace e sandbox depende de recursos do PC. Não transportar acesso de host ou Docker socket para VPS. O destino deve usar worker privado com escopo, ou permanecer no PC até solução qualificada.
- M6/M7 não qualificadas. Nenhuma promoção real nesta preparação.

## Sequência operacional
0. Capturar inventário sanitizado do cluster e origem ativa, rotas, digests, versões, owners, dependências, política de egress e dados. Verificar acesso de recuperação, M6/M7, limite agregado inicial 3 vCPU/9 GiB e reserva de host conforme roadmap. Registrar rollback antes de qualquer mutação.
1. Subir GitHub e Repo Research em candidato privado com identidades distintas, allowlists mínimas e leitura apenas para homologação. Validar DNS interno, TLS quando previsto, readiness, initialize, tools/list e tools/call de leitura autorizada em repo de teste. Testar bearer ausente/inválido, repo fora da allowlist, escrita negada e egress indevido.
2. Gateway candidato isolado, imagem da mesma release funcional se disponível e qualificada, Redis/segredos de teste separados. Testar upstreams, JSON-RPC/SSE, initialize e catálogo (nomes, schemas, política e erros), OAuth discovery, PKCE, token expiração, audiência/emissor inválidos, refresh e revogação, callback e fluxo de cliente real autorizado. Não duplicar processamento de escritas por shadow traffic. Comparar revisão e fingerprint quando aplicável e justificar diferenças.
3. Workspace e sandbox: testar alcance privado, identidade, escopo por workspace, negação de path traversal, tarefas não autorizadas, limites de CPU/memória/tempo, timeout e limpeza. Manter no PC se a equivalência não estiver comprovada; não reduzir controles.
4. Upstreams desabilitados seguem desabilitados por padrão. Ativação exige justificativa, dados, custo e política própria. Social requer backup consistente, restore isolado e integridade.
5. Troca de tráfego somente após M7, gates de todas as dependências obrigatórias, compatibilidade de cliente e rollback testado. Manter origem saudável, evitar duas autoridades de escrita, drenar sessões e preservar rota anterior. Verificar por janela de estabilidade definida antes da troca.

## Critérios e rollback
Por onda registrar versão, digest, commit, scan, teste positivo/negativo, p95/erros, consumo e evidência de isolamento. Limiares de latência e janela de estabilidade devem ser definidos a partir da linha de base representativa antes da promoção, não inventados após o teste. Bloquear avanço se houver falha de auth, alteração não prevista de catálogo, vazamento, falha de integridade, saturação ou perda de recuperação.

Rollback individual: restaurar digest/configuração/rota previamente qualificados usando controle M7 e leitura de estado atual; não reverter mudanças concorrentes cegamente. Para OAuth, restaurar origem/issuer conforme compatibilidade, validar discovery e sessão autorizada; se incompatível, bloquear troca em vez de prometer continuidade. Para dados, restaurar em destino isolado e reconciliar antes de nova escrita. Não sobrescrever volume real nem apagar origem como parte do ensaio. Registrar resultado de rollback, não apenas instrução.

## Estado desta entrega
Inventário preliminar e plano documentados. Não executados: scan, manifestos seletivos, testes de protocolo, promoção, backup real ou rollback. Nenhum segredo, deploy, alteração de DNS ou credencial nesta etapa.

## Evidência incremental — primeira onda (16/12/2026)

Consulta somente leitura ao Docker local e GHCR (docker ps, docker inspect, docker image inspect, docker buildx imagetools inspect). Os três containers em execução correspondem aos RepoDigests retornados, com arquitetura local linux/amd64. Os índices Gateway/GitHub também declaram linux/amd64; Repo Research retorna manifesto único, arquitetura local verificada. Não interpretar attestations anexadas como verificação de assinatura/proveniência.

| Componente | Referência observada | Digest de registry |
|---|---|---|
| Gateway blue | v0.46.3 | sha256:4d0813e0a4acc143188a29485dc28b7eeb68d20a2152d84d5ff93dfbc85a16e3 |
| GitHub | main | sha256:9985e9ad2bc5a7a4252d5e405dcd612fc33e00df6bfb5440f8996bd9fc152d5b |
| Repo Research | main | sha256:cc33e7d5a909555a21c3647c1c1e7f8d76cee70160104bd1bc95e321f4904110 |

Esses digests substituem os pins históricos exclusivamente na prévia seletiva, não no overlay de produção. Revisões OCI, assinatura, scan e CI upstream ainda pendentes. O baseline M3 versionado atribui limite de 500m CPU ao namespace mcp; as duas aplicações declaram juntas 1000m, logo reconciliar quotas reais, concorrência e margem antes de ativar; não reduzir quotas abaixo do uso.

### Prévia inerte, não aplicável como promoção

`kubectl kustomize k8s/overlays/m8-wave1-preview | python3 scripts/verify-vps-m8-preview.py`

O overlay contém apenas 7 recursos: dois Deployments parados, dois Services internos, ConfigMap read-only, SA sem token e NetworkPolicy deny-all. Namespace não criado; nenhum Secret ou ingress; refs de secrets intencionalmente não provisionados. Não executar kubectl apply nesta prévia. O UID de execução, comando/allowlist de hosts do sidecar em namespace diferente, formato da allowlist GitHub, egress mínimo, identidades e quota necessitam qualificação futura. O validador é controle de regressão estrutural, não fronteira de autorização ou prova de isolamento runtime.

Teste em clone temporário do commit 9ec61b683eea1a638663046650df0a36c4bbecbb, no Windows, com `py -3 -m unittest discover -s tests -p test_vps_m8_preview.py -v`: 12/12 PASS, incluindo render Kustomize e negações de replica, ingress, egress, NodePort, tag móvel, namespace, secret compartilhado, escrita, host network, recurso extra/duplicado e ausente. Tentativas anteriores com python.exe e WSL falharam por caminho de Python e kubectl ausente, respectivamente; somente o resultado via py -3 comprova a execução. CI foi configurado, resultado do novo head ainda não verificado. Nenhum deploy, mudança de DNS, segredo real, pull de camadas ou alteração de workload.

## Evidência incremental — contratos e segurança (16/12/2026)

Commit 1bd97d927e497a890f3d151238e0b4ec21733a96: execução local `py -3 -m unittest discover -s tests -p test_vps_m8_contract_probe.py -v`, 15/15 PASS (fixture HTTP em loopback). O probe rejeita redirects, proxies, origens externas, issuer divergente, PKCE sem S256, catálogo incompleto/duplicado/extra, JSON-RPC inválido e auth ausente/inválida não negada. Compara fingerprint SHA256 de catálogo; não executa tools/call nem emite tokens. Teste sintético não comprova autorização, troca de código PKCE, refresh, revogação ou compatibilidade real. CI integrado.

Consulta sem credencial real ao Gateway blue local porta 8041: discovery HTTP 200, S256 presente, método público none não anunciado, validação estrutural bloqueada; tools/list sem bearer e com bearer sintético inválido retornaram ambos 401. Não foi conferido issuer contra origem independente. Repo Research list_files autorizado em personal-platform-infra retornou resultado; GitHub search_issues no mesmo repo retornou POLICY_BLOCKED (allowlist distinta, não modificar para contornar). Fluxo OAuth real/E2E pendente, reconciliar com issues Gateway #439–#442 e política vigente. Não declarar incompatibilidade geral de OAuth apenas por essa prova.

### Triagem preliminar de vulnerabilidades
Trivy 0.77.0 pinado conforme M6, sem socket Docker. Download da DB atual foi interrompido por baixa vazão; cópia somente leitura da DB local de CI, UpdatedAt 11/12/2026 01:20 UTC, NextUpdate 12/12/2026 01:20 UTC, usada em cache dedicado com network none e processamento de uma imagem por vez. DB expirada: resultados abaixo são triagem, não qualificação.

| Imagem | HIGH | CRITICAL | Com correção indicada | SHA256 relatório |
|---|---:|---:|---:|---|
| Gateway v0.46.3 | 63 | 0 | 16 | cc2f6c13f6cb8108c96deea604a605a17316714e5ebc6b700b7377224f8db7b1 |
| GitHub MCP main | 78 | 4 | 35 | 377b9fafec051ea517ca71e28a84466d9fd4a0173e686e2c1bdf35e0472f4735 |
| Repo Research main | não medido | não medido | não medido | export inconsistente |

GitHub: críticos reportados em PyJWT, certifi, anyio e uv; confirmar DB atual e aplicabilidade. Contagens de ocorrências, não CVEs únicas. Scanner alertou sobre SBOM de terceiros. Hashes calculados via Python após Get-FileHash indisponível. Export Repo Research por digest falhou por blob ausente e retry por tag/--platform linux/amd64 falhou apesar de inspeção local amd64. Não substituir o container ativo nem declarar a imagem íntegra. Labels: GitHub revisão 7f3bbb4b843f8f491fe6e6ee8348c5beb6cc57e6; Gateway sem revisão; Repo Research sem labels. Não há validação de assinatura.

Registro histórico de 16/12: issues [Gateway #463](https://github.com/vinicius-ssantos/central-mcp-gateway/issues/463), [GitHub #489](https://github.com/vinicius-ssantos/github-unified-mcp/issues/489) e [Repo Research #13](https://github.com/vinicius-ssantos/repo-research-mcp/issues/13), além do PR #357 que não passou pela regra vigente. Estado atualizado em 17/12: M6/M7 encerradas; as três issues continuam abertas e os PRs de correção #467/#493/#17 ainda precisam concluir CI e publicação. Nenhuma mutação de produção.

## Evidência de qualificação incremental dos artefatos (16/12/2026)

PRs upstream integradas: GitHub #490 (0c4234e), Repo Research #14 (9f47164), Gateway #464 (50182a9). Release Gateway v0.51.2: run 49712679645 SUCCESS. Repo Research publish 49712037766 SUCCESS, GitHub publish 49712376012 SUCCESS. Trivy 0.77.0, DB v2 UpdatedAt 16/12/2026 01:11 UTC, NextUpdate 17/12; manifestos linux/amd64 baixados e exportados integralmente, scan por archive offline com base fresca. Contagens são ocorrências e não CVEs únicas.

| Serviço | Manifesto SHA256 | HIGH | CRITICAL | Com fix |
|---|---|---:|---:|---:|
| Gateway v0.51.2 | 8fc5aa2a32411ba9f65626dad78add75c07a8f98a87c87028f6a96c6d1d61958 | 58 | 0 | 9 |
| GitHub MCP | 36c6fe7927d58cf1fc8ff8015eb8d52f1ad280144152183162dfce3a52b9e867 | 63 | 0 | 14 |
| Repo Research | fa3c66dc0c22b27a4004b2eea4ebd4b23e6e56da3853ac3967700f8497bf8954 | 60 | 0 | 11 |

Hashes dos relatórios: Gateway 9334cc6140a7651e8b1459eb0eb8e399866d4245f5fe23537dcc3a8a7b8f5dcb; GitHub c9bb009b754e490db5232d7cba6b62a48e162d4110c4d88bcb424971c8a8dbcd; Research aa6c86161d52a28f876e26fa35468bff2c3b76c55de0260a47e0cfad0efe0f59. Attestations BuildKit presentes nos índices; assinatura e vínculo criptográfico ainda não qualificados. A triagem anterior de Research não tinha scan; novo artefato exportou corretamente. Não declarar eliminação de HIGH: base Debian e dependências requerem tratamento ou aceite explícito fundamentado. Não mascarar findings.

Gateway manifesto publicado: Docker sem rede, filesystem read-only, cap-drop ALL, no-new-privileges, 512Mi/0.5 CPU, credenciais descartáveis, TestClient da aplicação real em memória. 15/15 verificações PASS, incluindo discovery/issuer/PKCE S256, ausência/invalidade do token, redirect negado, login, consentimento, state, troca de código, initialize/notificação/listagem, escopo do catálogo, revogação e nova negação. Metadados anunciam client_secret_post, não none. Não é falha de cliente confidencial; cliente público, Redis refresh e continuidade de estado permanecem não comprovados. Sem upstream real. Logs sintéticos brutos não publicados.

Registro histórico de 16/12: o manifesto Repo Research então testado aceitava initialize sem bearer. PR upstream #15 corrigiu a origem HTTP e preservou stdio; aquele artefato histórico não continha a correção. Em 17/12, o digest assinado `sha256:1cd0841f1b67d38efa1fa61e7a4679d2e6fe035fca3bf88e79d05c61e14f22fc` foi revalidado em runtime Docker isolado: sem bearer/inválido 401, bearer sintético válido inicializa e lista quatro ferramentas. Evidência e limites em [vps-m8-approved-scope-and-preflight.md](vps-m8-approved-scope-and-preflight.md). Continua pendente uma chamada real autorizada ao upstream GitHub e a homologação no cluster; não utilizar overlay amplo para deploy.

Os três manifestos anteriores executaram id como UID 100/GID 101. Prévia fixa esses valores (Kubernetes não deve depender de USER nominal com runAsNonRoot), corrige allowlist GitHub vazia no formato CSV real, preserva deny-all e credenciais inexistentes. 30/30 testes offline PASS, incluindo três novos controles de entrypoint, host wildcard e identidade ausente.

Leitura VPS de 16/12: mcp quota 200m CPU/2Gi, sem pods; limites então declarados dos três workloads somavam 1500m/1536Mi. Essa leitura é histórica. O readback de 17/12, seis simulações de quota e gates pendentes estão em [vps-m8-approved-scope-and-preflight.md](vps-m8-approved-scope-and-preflight.md). M8 permanece bloqueada para ativação, E2E real e troca de rota; nenhuma mutação VPS nesta etapa.
