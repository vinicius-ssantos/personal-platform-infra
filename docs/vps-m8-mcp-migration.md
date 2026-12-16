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
