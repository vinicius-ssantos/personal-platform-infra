# VPS-M8 — Preparação independente da migração MCP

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
