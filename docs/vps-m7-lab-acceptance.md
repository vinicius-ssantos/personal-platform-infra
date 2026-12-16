# M7 — Evidência do ensaio de aceitação local (16/12/2026)

## Publicação GHCR

Execução GitHub Actions 49708059290, commit c7a83657f07698a1ef630a2fe1b173abbddf9cd2: todos os passos concluídos com sucesso. Scan fresco das três variantes: HIGH=0, CRITICAL=0, detecção gobinary. Metadados do registry confirmados: linux/amd64, UID/GID 10001:10001 e label de revisão correspondente ao commit. Labels não equivalem a assinatura/atestação criptográfica.

| Variante | Digest publicado (sha256) |
|---|---|
| A | fa31ebcc6c7f6555c8152cb9377b407f8af9dae242e6e6d6fbb8969e0e347594 |
| B | 0ecea189b7df8160b8824362c1375441366efb2def4310e082be4311cff87367 |
| BROKEN | 142655cc620d4fa699b7dc847d632731a5d3ccff46bcc53f6c429b0401686c7c |

Não se presumiu equivalência do build local: diff_ids do filesystem divergiram em três comparações. Foram baixados os artefatos publicados por digest, executado smoke de cada um e conferido o digest no containerd após importação. O ensaio final utilizou esses artefatos exatos com imagePullPolicy Never, sem autenticação de registry no nó.

## Cluster descartável

k3d-m7-qual-lab-20261216, K3s v1.31.5+k3s1, API loopback, 2 GiB de limite do servidor. Namespace m7-canary com PSA restricted, default deny, quota e webhook HTTPS com failurePolicy Fail, CA temporária e allowlist explícita. RBAC com impersonação por administrador do laboratório (não é autenticação de runner CI real).

- 12/12 verificações RBAC: 3 permitidas, 9 recusadas.
- 8/8 alterações indevidas recusadas pela API (dry-run): tag, digest desconhecido, réplicas, recursos, volumes, service account, comando e labels.
- Webhook indisponível: atualização recusada; recuperação do webhook e dry-run autorizado confirmados.
- Duas correções de provisionamento: digest truncado e serialização PowerShell que gerou objeto em vez de lista. Em ambos o webhook recusou inicializar; nenhum bypass de validação.
- Quota do ensaio inicial: 3 pods, requests 75m CPU/96Mi, limites 200m CPU/256Mi. Não é benchmark de Argo CD nem consumo medido da VPS.

## Aceitação final com os digests publicados

Script scripts/verify-vps-m7-lab.py, executado com kubeconfig explícito do laboratório e JSON com referências A/B/BROKEN. Exit 0 em aproximadamente 44 s. Patch CAS exige UID/resourceVersion/imagem atual; reaplicações desatualizadas recusadas.

| Etapa | Candidato | Estável |
|---|---|---|
| Baseline | A HTTP 200 | A HTTP 200 |
| Promoção | B HTTP 200 | A HTTP 200 |
| Falha intencional | BROKEN HTTP 503; rollout falhou | A HTTP 200 |
| Rollback no finally | A HTTP 200 | A HTTP 200 |

Marcador final: PASS_PUBLISHED_CANARY_FAILURE_ROLLBACK. O script restringe contexto a k3d de ensaio, API loopback e nó único com nome correspondente; não é ferramenta de deploy de produção. Observação HTTP usa port-forward administrativo local, não permissão de CI. Não se afirma continuidade ininterrupta fora das amostras verificadas.

## Pendências de qualificação formal

M6 permanece aberta. VPS usa K3s v1.36.1+k3s1; ainda é necessário homologar o controle de admissão e a política de rede nessa versão, validar orçamento, identidade curta de CI e publicação/pull autorizado na VPS, registrar canário/rollback real e reconciliação. Oito referências por tag do overlay amplo não foram promovidas. Nenhum Argo CD instalado; benchmark específico e decisão ainda pendentes. Sem alteração de produção, sem ampliação de permissões e sem encerramento formal M7.
