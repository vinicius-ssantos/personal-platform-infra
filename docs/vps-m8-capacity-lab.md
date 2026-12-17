# M8 — Ensaio de capacidade local (16/12/2026)

## Objetivo e limites

Medir um perfil inicial de CPU inferior aos 1500m originalmente declarados, sem alterar quotas, workloads ou rotas da VPS. Não constitui qualificação de produção. Utilizou-se o Docker local, um serviço por vez, manifesto linux/amd64 imutável, rede none, filesystem read-only, tmpfs de 64 MiB, cap-drop ALL, no-new-privileges, 512 MiB de memória, limite de 96 PIDs, credenciais sintéticas e HTTP real em loopback. Sem chamadas a upstreams reais, Redis de produção, escrita ou tráfego externo.

## Rajada inicial (300m em cada serviço)

| Serviço | 1 cliente, 30 chamadas p95 | 4 clientes, 100 chamadas p95 | Resultado |
|---|---:|---:|---|
| Gateway | 1,61 ms | HTTP 429 | Limitador atuou; fase concorrente interrompida |
| GitHub MCP | 100,65 ms | 399,79 ms | PASS; 84/84 períodos throttled na fase concorrente |
| Repo Research | 79,84 ms | 112,34 ms | PASS; 26/26 períodos throttled na fase concorrente |

Não desabilitar o rate limiter para aprovar teste. Rajadas não demonstram capacidade sustentada, e o limite de CPU foi atingido.

## Perfil candidato com chamadas espaçadas

Script versionado: scripts/vps-m8-capacity-probe.py, commit ac15fec96862014f41a814e3f1bd8ef3605d3164. Execução em clone temporário; três containers descartáveis, exit 0 agregado. Cada serviço: readiness, negação sem token, 2 chamadas warm-up, 10 listagens com um cliente (intervalo 0,3s) e 20 listagens com quatro clientes (intervalo 1s por cliente); initialize e notification por sessão. Sem elevar limites de frequência.

| Serviço | CPU | Inicialização | p95 1 cliente | p95 4 clientes | Pico memória cgroup | Throttling 4 clientes |
|---|---:|---:|---:|---:|---:|---:|
| Gateway v0.51.3 | 300m | 3,324s | 2,81ms | 6,87ms | 89042944 bytes | 1/20 períodos |
| GitHub MCP | 400m | 4,885s | 20,81ms | 173,39ms | 111357952 bytes | 9/26 períodos |
| Repo Research | 300m | 2,279s | 57,93ms | 97,48ms | 77692928 bytes | 5/19 períodos |

Manifestos: Gateway sha256:1543e5fd17838b02448ab7f5a41131c65493dea98cf5f8220896c4cf58d43354; GitHub sha256:aeb9598257e8ccc4e0aab951134f80809e9dcce5ac464f7c962c4ae564bb6d73; Research sha256:6ed17477f99976670bc7981e06bed13bbf8b887958dc004b70c399ddba893f4f. GitHub final publicado pós #492 também passou o smoke HTTP real de inicialização e catálogo com bearer, sem pip global.

## Orçamento candidato, NÃO aplicado

| Componente | Limite candidato |
|---|---:|
| Gateway | 300m |
| GitHub MCP | 400m |
| Repo Research | 300m |
| Total MCP | 1000m |
| Limites em uso dos namespaces ativos (readback anterior) | 1700m |
| Soma projetada | 2700m |
| Margem matemática no teto 3000m | 300m |

Redução de 500m (33,3%) frente aos limites originais. A margem de 300m não está livre na quota atual: exige reconciliação do conjunto de hard quotas e margem de cada serviço ativo. MCP hard atual 200m; ainda exige acréscimo de 800m. Não reduzir quotas abaixo do uso nem remover reservas necessárias. Preservar memória de 512 MiB por MCP para esta hipótese. Throttling observado impede afirmar desempenho pleno; não extrapolar para tráfego OAuth, chamadas reais, cache frio, logs persistentes, workers ou operações de escrita.

## Próximo gate

M6/M7 foram encerradas em 17/12. Para M8, repetir com tráfego representativo, upstreams controlados e Redis em ambiente autorizado; coletar p95/p99, erros, consumo simultâneo, throttling e headroom na VPS. Definir orçamento de latência a partir do baseline antes de qualificar. Não promover apenas porque o smoke passou: os achados Debian desta rodada foram resolvidos pelas imagens Alpine publicadas; permanecem gates de capacidade, assinatura independente, OAuth/integração real e rollback. Nenhuma mutação de workload/quota/rota foi aplicada na VPS.

## Revalidação dos digests Alpine publicados (17/12/2026)

Probe sintético versionado, rede externa `none`, read-only, 512Mi, 96 PIDs, cap-drop ALL, no-new-privileges, tmpfs 64Mi; tokens sintéticos, sem Redis, sem upstream externo e sem OAuth real. Digests publicados usados: Gateway v0.51.5 `sha256:5fa796a78e5ddd06733718f3cdb883f5c685ca34a181686e776a575075e8d593`, GitHub MCP `sha256:271adae742b45c126e0033dba6616b88873f0202ec8113b119cd615dcaf8fadc`, Research `sha256:440e65b9885e3855dee1403f03fad9fcb0915ac9a19b27c247faf126540c5793`.

| Perfil simultâneo | Serviço | Startup | p95 1 cliente | p95 4 clientes | Throttled períodos 4 clientes | Pico memória |
|---|---|---:|---:|---:|---:|---:|
| 300/400/300m (1 CPU) | Gateway | 6,37s | 3,55ms | 99,64ms | 3/14 | 88.637.440 B |
|  | GitHub MCP | 7,69s | 25,46ms | 297,88ms | 12/33 | 94.995.704 B |
|  | Repo Research | 4,07s | 9,84ms | 181,38ms | 5/23 | 71.819.264 B |
| 500/600/500m (1,6 CPU) | Gateway | 3,03s | 3,07ms | 8,42ms | 0/18 | 86.450.176 B |
|  | GitHub MCP | 5,02s | 37,94ms | 138,40ms | 6/27 | 96.423.936 B |
|  | Repo Research | 2,26s | 9,80ms | 107,19ms | 4/22 | 73.506.816 B |

As fases concorrentes passaram funcionalmente, mas os resultados registraram throttling. O perfil de 1,6 CPU excede em 300m o teto agregado atual de 3.000m quando somado aos 1.700m de limites ativos lidos no VPS; não reduzir limites de workloads ativos para forçar essa faixa. Não há orçamento de latência representativo definido, e esta rajada não é carga sustentada. Mantém-se `NO-GO` para capacidade e ativação até medir demanda autorizada e estabelecer margem com o proprietário dos serviços ativos.

## Baseline agregado do VPS via Hostinger API (17/12/2026)

Read-only do VPS 2278915 retornou 48 amostras horárias (15/12 15:00 UTC a 17/12 14:00 UTC): CPU host média 3,67%, p95 4,65%, máximo 4,77%, throttling do host 0; memória média 1,23 GiB, p95 1,40 GiB, máximo 1,43 GiB de 16 GiB; disco médio 4,03 GiB. A janela observada tem cerca de 47 horas. Os candidatos M8 não estavam ativos nessas amostras, e esses dados agregados não substituem carga sustentada por serviço nem leitura de quota Kubernetes atual.

O readback K3s foi concluído com a chave explícita `hostinger_platform_deploy` e host key pinada. No snapshot às 17:37 UTC: nó em `Ready`, consumo pontual 117m CPU/1081Mi; quota MCP vazia em 100m/1Gi requests e 200m/2Gi limits; quotas agregadas 3000m CPU/9216Mi. A onda 1 tem 700m CPU limits (400m GitHub + 300m Research), acima do hard atual de 200m; o perfil final com Gateway soma 1000m. Memória M8 (1536Mi de limits e 288Mi de requests nos três serviços) cabe nos hard atuais do `mcp` (2Gi limits, 1Gi requests). Planner atual gerou seis patches CAS e todos passaram em server dry-run, sem persistência (`applied=false`, `promotion_allowed=false`). Plano final transfere 300m de bff/vos vazios e reduz 500m de limites ativos: data 200m, edge 100m e monitoring 200m. Preserva pelo menos 100m livres em data/monitoring, 50m em edge e 50m em edge-connector. Essas reservas ainda não foram qualificadas com carga sustentada. Nenhuma quota foi aplicada.

No `mcp`, as políticas atuais restringem somente ingresso; não existe egress policy. O único pod em `edge-connector` é o túnel Cloudflare de entrada, sem proxy egress pronto; esse namespace tem um pod slot e 25m de CPU requests livres, portanto não suporta proxy adicional sem capacidade/quota qualificada. A prévia `preview-deny-all` bloqueia egress e precisa de um desenho explícito de saída limitada à GitHub API antes da homologação. O PVC de `data` está no teto de 12Gi, mas M8 não requisita PVC.
