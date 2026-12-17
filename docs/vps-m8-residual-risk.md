# M8 — Registro de risco residual e capacidade (16/12/2026)

> Registro histórico de 16/12/2026. As contagens Debian abaixo foram substituídas em 17/12 pelas imagens Alpine pinadas e publicadas; consulte [M8 escopo/preflight](vps-m8-approved-scope-and-preflight.md) para os digests/scan atuais.


## Evidência de integração privada

Laboratório Docker interno, sem publicação de portas, filesystem read-only, cap-drop ALL, no-new-privileges, limites de memória/CPU e credenciais sintéticas. Gateway v0.51.3 manifesto amd64 1543e5fd17838b02448ab7f5a41131c65493dea98cf5f8220896c4cf58d43354 e Research manifesto 6ed17477f99976670bc7981e06bed13bbf8b887958dc004b70c399ddba893f4f. O cliente upstream real do Gateway chamou o servidor HTTP real do Research; provedor REST GitHub simulado.

6/6 verificações PASS, exit 0: ausência de bearer, bearer inválido, leitura permitida, repositório fora da allowlist (permission_denied no payload MCP), credencial interna incorreta (UPSTREAM_AUTH_FAILED), exatamente uma chamada ao provedor simulado, somente para o repositório permitido. Limpeza de containers/rede/arquivos confirmada. Primeiras tentativas não qualificadas: escaping JSON de PowerShell impediu inicialização; teste assumiu incorretamente isError=true para erro de domínio estruturado. Corrigidos env-file e assert de permission_denied. Não comprova autorização do endpoint público completo, GitHub real, persistência da VPS, E2E com cliente OAuth real ou carga.

## Inventário de risco residual

DB Trivy atualizada 16/12/2026 01:11 UTC, válida até 17/12/2026 01:11 UTC. Gateway e Research: 49 HIGH, zero CRITICAL, zero fixáveis. GitHub antes da PR #492: 54 HIGH, zero CRITICAL, cinco fixáveis. PR #492 integrada 472c1e9, CI main 49822301173 e publicação 49822867539 SUCCESS. Novo manifesto linux/amd64 aeb9598257e8ccc4e0aab951134f80809e9dcce5ac464f7c962c4ae564bb6d73: scan por archive com DB vigente 49 HIGH, zero CRITICAL, zero fixáveis, relatório SHA256 fc5498b8166af3ce6dab25b3798a1a8d7e5963abbdb98d33687b5515dce348b9, exit 0. Não foram reportados os cinco findings corrigíveis anteriores; runtime smoke específico do manifesto novo ainda pendente. As 49 ocorrências comuns representam 13 identificadores CVE distintos, não 49 CVEs independentes. Inventário baseado nos relatórios locais; não equivale a análise independente de aplicabilidade.

| Família | Identificadores CVE reportados | Ocorrências por imagem | Hipótese de exposição e controle a comprovar |
|---|---|---:|---|
| util-linux | CVE-2026-76642, CVE-2026-78408, CVE-2026-78409, CVE-2026-78410 | 36 | Operações mount/nsenter privilegiadas: ausência de capabilities, privilégio, host namespaces/volumes; bloquear acesso a operações de host. |
| dpkg | CVE-2026-91094 | 1 | Processamento de pacote: runtime imutável, nenhum fluxo de instalação de pacotes a partir de requisição. |
| libacl | CVE-2026-54369 | 1 | Operações de ACL e links: sem volume de host, negar escrita fora do diretório temporário estritamente necessário; análise de chamadas pendente. |
| ncurses | CVE-2025-69720 | 4 | Processamento terminal: confirmar ausência de tty e de entradas terminfo/controladas pelo cliente; dependência instalada não basta para excluir exposição. |
| SQLite | CVE-2026-119373, CVE-2026-119374, CVE-2026-119379, CVE-2026-119586 | 4 | FTS5, índice corrompido, changesets e shell .recover: validar módulos utilizados, acesso a arquivos SQL, entradas e estado de auditoria; não aceitar automaticamente por ser biblioteca local. |
| systemd | CVE-2026-16742 | 2 | Confirmar ausência de daemon homed, ausência de mount de host e execução não privilegiada. |
| perl | CVE-2026-9538 | 1 | Archive-Tar; verificar inexistência de extração de tar controlado pelo usuário; status fix_deferred. |

Total: 49 ocorrências. As hipóteses não declaram não explorabilidade. Não criar ignore global, não falsificar SBOM, não desabilitar scanner. Antes de promover: conferir fontes upstream e versão corrigida quando houver, analisar caminhos reais de entrada por serviço, validar política de admissão e runtime, testar negações e limites, definir prazo de revisão e mecanismo de bloqueio/rebuild quando aparecer fix. Alternativa de runtime menor ou outra base deve ser avaliada em branch própria com testes e comparação de scan; não substituir base automaticamente.

## Capacidade — restrição matemática

Leitura SSH de 16/12: K3s Ready; BFF sem pods/Deployments/StatefulSets/DaemonSets/Jobs/CronJobs/HPAs. Controladores customizados e reconciliadores ainda não excluídos. MCP vazio: quota 100m requests, 200m limits, 1Gi/2Gi RAM. Limites declarados das três aplicações somam 1500m. Outras quotas totalizam 2800m e uso declarado dos quatro namespaces ativos soma 1700m (data 700m, edge 200m, edge-connector 100m, monitoring 700m). Sob teto agregado 3000m, mesmo redistribuindo todas as quotas não usadas, 1700m+1500m=3200m, déficit mínimo 200m sem qualquer margem. Não há redistribuição segura puramente aritmética com os limites atuais. Medir carga representativa, reduzir limites por serviço com evidência de throttling/latência/erro ou reavaliar orçamento agregado explicitamente. Não reduzir quota abaixo de uso, não aumentar orçamento sem decisão, não aplicar plano de canário M7 como plano permanente M8.

M6 e M7 continuam dependências abertas. Nenhuma alteração em VPS, quotas, dados ou tráfego. M8 não encerrada.
