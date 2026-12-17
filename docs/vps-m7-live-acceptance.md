# M7 — Qualificação real da VPS (17/12/2026)

## Resultado

M7 passou na fixture sintética da VPS. A dependência M6 está encerrada (issue [VPS-M6 #7](https://github.com/vinicius-ssantos/platform-vps-operations/issues/7)); o health check posterior confirmou K3s, PostgreSQL e Redis saudáveis. A execução usou K3s `v1.36.1+k3s1`, pacote GHCR `platform-vps-canary` e somente os três digests já publicados e examinados:

| Variante | Digest |
| --- | --- |
| A | `sha256:fa31ebcc6c7f6555c8152cb9377b407f8af9dae242e6e6d6fbb8969e0e347594` |
| B | `sha256:0ecea189b7df8160b8824362c1375441366efb2def4310e082be4311cff87367` |
| BROKEN (ensaio de falha) | `sha256:142655cc620d4fa699b7dc847d632731a5d3ccff46bcc53f6c429b0401686c7c` |

O nó fez pull dos três digests pelo GHCR sem credencial de registry. As variantes são sintéticas e não recebem tráfego de produção.

## Aceites executados

- M6 health: `healthy=true`; K3s, PostgreSQL e Redis saudáveis.
- Preflight de quota: 7 quotas conhecidas, BFF vazio (sem pods/controladores convencionais, HPAs ou APIs de scaler/rollout), sem `m7-canary`; teto agregado antes, durante e depois: `3000m CPU / 9216Mi` de limits.
- A quota BFF foi reduzida por patch CAS com testes de UID, `resourceVersion` e `spec.hard`; a fixture recebeu `200m CPU / 256Mi`, `75m / 96Mi` requests, 3 pods e zero PVC/armazenamento/serviços públicos. A quota original do BFF foi restaurada por novo CAS depois que o namespace foi removido.
- PSA `restricted`, default deny e admissão HTTPS `failurePolicy: Fail`, limitada ao namespace `m7-canary` e ao ServiceAccount `m7-release`.
- Token real do ServiceAccount, duração solicitada de 10 minutos, usado diretamente contra a API. A kubeconfig/token temporários ficaram em `/dev/shm`, modo restrito, e foram removidos pelo harness ao terminar. Nenhum token ou kubeconfig foi persistido no GitHub ou no repositório.
- RBAC: acesso permitido a `get`/`patch` somente aos Deployments `platform-vps-canary-candidate` e `platform-vps-canary-stable`; negados leitura de Secrets, listagem de Pods, criação de Deployments e patch de outro Deployment.
- Admissão: outage do webhook negou a operação (fail-closed); mudança de campo diferente da imagem, digest não aprovado e patch CAS obsoleto foram negados.
- Canário: baseline A candidato/stable `HTTP 200`; promoção A→B por digest `HTTP 200`; B→BROKEN falhou readiness e rollout, candidato `HTTP 503`, stable permaneceu A/`HTTP 200`; rollback BROKEN→A retornou candidato e stable a `HTTP 200`.
- Harness reproduzível: [`scripts/vps-m7-live-qualification.py`](../scripts/vps-m7-live-qualification.py). Os manifests limitados ao namespace ficam em [`k8s/bootstrap/vps-m7-canary`](../k8s/bootstrap/vps-m7-canary).

## Custo e decisão de Argo CD

O canário consumiu, na amostra `kubectl top`, aproximadamente `4m CPU / 9Mi` somando seus três pods; o limite reservado foi `200m / 256Mi`. Na mesma amostra, o nó registrou `135m CPU / 1101Mi` (3% CPU, 6% memória). Sem a fixture, registrou `131m / 1075Mi` na amostra final; essas leituras são snapshots e não atribuem toda a variação ao canário.

O namespace `monitoring` já usa `700m / 1 CPU` de limits e `1152Mi / 1536Mi` de memória, deixando `300m CPU / 384Mi` de headroom de limits no orçamento atual. O manifesto oficial upstream Argo CD `v3.6.7` define sete workloads no install padrão e não define blocos de requests/limits para os containers. Portanto, a instalação padrão não oferece uma reserva previsível para caber nesse headroom. **Decisão: não instalar Argo CD na VPS nesta milestone.** Reabrir a decisão somente com requests/limits explícitos e medição de carga no laboratório; não inferir custo real a partir de manifestos sem sizing. Referências: [guia oficial de instalação](https://github.com/argoproj/argo-cd/blob/v3.6.7/docs/getting_started.md) e [manifesto oficial v3.6.7](https://raw.githubusercontent.com/argoproj/argo-cd/v3.6.7/manifests/install.yaml).

## Estado final e limite operacional

O namespace, webhook, TLS efêmero, pods e quota de canário foram removidos; a quota BFF voltou ao valor anterior. A VPS terminou com 9/9 pods originais saudáveis e as quotas originais. Argo CD não foi instalado. O certificado/chave TLS temporários foram removidos de tmpfs.

Não há runner GitHub Actions registrado para este repositório (`total_count=0`), portanto o token curto foi exercitado pelo operador no próprio VPS; nenhuma credencial administrativa foi entregue à CI. O Role/ServiceAccount e o fluxo para obter token curto são entregues em código. Para automatizar a chamada desde GitHub-hosted CI será necessário um canal de identidade operacional efêmero, sem kubeconfig administrativo ou token de longa duração.
