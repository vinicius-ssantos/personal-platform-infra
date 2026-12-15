# M6 — Qualificação de imagens de observabilidade (15/12/2026)

## Decisão de segurança
Não implantar o piloto preparado em #340 com as imagens antigas. Docker Scout exigiu autenticação; Trivy 0.77.0 inicialmente falhou ao baixar a base via mirror.gcr.io. Nova tentativa via ghcr.io/aquasecurity/trivy-db:2 completou a análise dos quatro artefatos públicos linux/amd64, filtro HIGH/CRITICAL, sem acesso a repositórios privados ou ao socket Docker.

| Componente | Versão anterior | HIGH | CRITICAL | Com correção indicada |
|---|---|---:|---:|---:|
| Prometheus | 3.2.1 | 110 | 4 | 110 |
| Loki | 3.4.2 | 58 | 2 | 60 |
| Alloy | 1.7.4 | 87 | 2 | 85 |
| Grafana | 11.5.2 | 144 | 9 | 152 |

São ocorrências do scanner, não CVEs únicas, nem prova de exploração na topologia. Os resultados justificam bloquear a promoção. Nenhum dos quatro serviços está implantado na VPS.

## Candidatos
Tags obtidas na API oficial GitHub releases/latest e digests OCI confirmados no registro:
- Prometheus v3.17.0, sha256:a6f2ddb4d32d78318cb4b13444db5bc15121785be19b74599ae1067a9a20761c
- Loki 3.7.11, sha256:4c86f2ad5003304c8da84d29da2279b04eb999d716f8089c88e4fa4a44b0781e
- Alloy v1.23.0, sha256:b209f37fad4426ba7ce4bc9911a5b4db3d369502543558845c7d3699fd48fb74
- Grafana 13.4.0, sha256:0dcf4655bb133fe9f477dadc16c89b28d3da234b4598221ea693c391ac0d68b2

Candidatos ainda NÃO qualificados. Antes de alterar as imagens do piloto: concluir scan por digest, avaliar cada ocorrência crítica/alta, aplicar correções ou registrar análise de risco explícita, confirmar compatibilidade das configurações (incluindo mudanças de versão principal do Grafana), executar testes isolados, confirmar orçamento e critérios M4. Não promover apenas por serem versões recentes. Manter configurações antigas exclusivamente como histórico de preparação, sem aplicar. Não alterar workloads M5.

## Reprodutibilidade
Scanner aquasec/trivy@sha256:2549d88efbca87517ad102cbd43e741624b5ecd04cb86fa17798774f5a80844c, base oficial via GHCR. Uma imagem por vez, 0,75 CPU/1024 MiB, cache temporário dedicado, sem montagem do socket Docker. Para resultados comparáveis, registrar data da base, digest, arquitetura e severidade. Conservar relatório detalhado sem segredos antes de classificar risco; os totais não são evidência suficiente de mitigação.
