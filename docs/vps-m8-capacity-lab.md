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

Repetir com tráfego representativo, upstreams controlados e Redis em ambiente autorizado, coletar p95/p99, erros, consumo simultâneo, throttling e headroom na VPS. Definir orçamento de latência a partir de baseline real antes de qualificar. Executar M6/M7 e verificar recuperação. Não promover artefatos apenas porque o smoke passou; permanecem risco residual Debian, proveniência e autorização real. Nenhuma mutação na VPS nesta execução.
