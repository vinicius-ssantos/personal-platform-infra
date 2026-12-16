# M8 — Variantes Alpine adicionais (16/12/2026)

Builds locais isolados, sem publicação, sem alterações em VPS ou Dockerfiles de produção. As receitas deste diretório usam contextos de checkout dos respectivos repositórios e commits, não a raiz IaC.

| Serviço | Commit fonte | Manifesto local amd64 | Tamanho |
|---|---|---|---:|
| GitHub MCP | 472c1e904162ec71d590b6a44695acf5b538b0f6 | 126d073d4b7c2804c341bab3353cb7defb8fe25e7da90e0094d71c8e0b3943ba | 171446145 bytes |
| Research | a1ca7f28ad121354a577903073f21489f2220803 | 19d35c402713912dd90b35964924117f01a426cb94907612f41f5f95d79da384 | 140445264 bytes |

Índices locais GitHub 4b0f913e47e1af1fc165feddabdee44a33aed61c53be3dc154a27206e4052f0c; Research 2f9b75be26bd14ab798d1ea84b292e6dafd2425649f8cf1074b72110e7a5ec0a. Python 3.13/3.11 Alpine 3.25.1, uv congelado, sqlite-libs 3.54.1-r1 e libuuid 2.42.4-r3 confirmados em inventário APK, uid/gid10001, sem pip/ensurepip global. As variantes Debian medidas anteriormente têm 307542942 e 276883854 bytes; redução aproximada 44,3% e 49,3%. Gateway Alpine r1 anterior 195961818 vs 337530041 bytes Debian (41,9% redução).

Trivy DB 16/12 01:11 UTC, scanner pinado 0.77.0, ambos archives locais completos, exit 0. GitHub Alpine: 0 HIGH/CRITICAL, SHA256 relatório a0ef82a727fb3990f693a524568b361002e9e88f7602630880409d5c619703d3; Research Alpine: 0 HIGH/CRITICAL, relatório 6e146be8cd216a7b05b121f09666cc7e29ce012f815937f7df820daef2a46ffe. Ambos avisam versão Alpine 3.25 fora da lista EOL do scanner; GitHub também aviso SBOM terceiro. Inventário APK confirma versões corrigidas para SQLite e util-linux conforme Alpine SecDB consultado anteriormente, mas não comprova cobertura integral. Gateway r1 final ainda sem re-scan verificado (bloqueio remoto anterior preservado). Não afirmar ausência total de vulnerabilidades.

## Desempenho

Rede none, rootfs read-only, tmpfs 64Mi noexec/nosuid/nodev, 512Mi, caps zero, credenciais sintéticas, 30 listagens espaçadas por serviço + warm-up/init/negação sem bearer. GitHub 400m: 7,365s startup, p95 1 cliente 34,4ms; 4 clientes 216,58ms, pico 93609984 bytes, 12/32 períodos throttled, PASS. Research primeiro ensaio 400m (desvio do perfil): 3,333s startup, p95 10,62/111,52ms, 3/19 períodos throttled, PASS. Repetição Research 300m: 3,599s startup, p95 20,9/200,51ms, pico 72220672 bytes, 8/25 períodos throttled, PASS. Comparação com Debian em mesmo limite nominal: GitHub 173,39ms, Research 97,48ms, Gateway 6,87ms vs Alpine r1 103,72ms; amostras em momentos distintos, sem isolamento de carga do host, insuficientes para concluir causalidade ou equivalência. Não elevar quota ou reduzir controles.

## Proveniência readback

GitHub e Research publicados: metadados .Provenance.SLSA contêm commit esperado, repositório e builder id não vazio. Gateway v0.51.3: repositório e build type presentes, commit final esperado 5ca5bd0 ausente e builder id vazio. Inspeção inicial falhou por quoting PowerShell; repetição por script temporário com resultados agregados PASS. PR Gateway #466 corrige origem por contexto Git remoto no SHA final e adiciona gate de consistência antes de atualizar tags. Não é autenticação criptográfica do builder. Verificador privado Ed25519 nesta change é ensaio de política com chave descartável, ainda sem custódia de produção.

Próximos gates: testes comparativos pareados sob mesma carga, suíte completa sobre musl, integração real autorizada, OAuth/Redis, persistência, cobertura scanner, autoridade de assinatura, M6/M7, homologação na VPS e rollback. Sem promoção.
