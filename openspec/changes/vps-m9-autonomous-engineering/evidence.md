# Evidências VPS-M9, onda 1 (24/12/2026)

## O que está implantado

| Item | Valor |
|---|---|
| Código | agent-orchestrator `18654d8` (PR #47, squash) |
| CI | workflow `Imagem`, run 51621105961, tentativa 2: testes, fumaça, scan sem CRITICAL, SBOM e publicação |
| Manifesto amd64 na VPS | `sha256:bc859159d1efb66db10b6c38aba3a37016f7643b2dafa0d4b759d7890f39cc20` |
| SBOM | `ghcr.io/vinicius-ssantos/agent-orchestrator:18654d8…-sbom` |
| Namespace | `engineering`: `ao-coordinator` e `ao-worker`, 1 réplica cada, sem Service nem Ingress |
| Banco | `ao`, role `ao`; única base em que a role conecta |
| Rede | política `allow-agent-orchestrator` somada em `data` |

A primeira execução do CI falhou no artefato (cota do Actions) e a primeira tentativa no `main` teve `denied` do GHCR; a repetição publicou.

A imagem é privada e o cluster não tem secret de pull. O manifesto foi baixado no PC do operador, com login temporário removido em seguida, e importado no containerd do nó. Nenhuma credencial foi gravada na VPS.

## Ensaios (`scripts/vps-m9-acceptance.sh`, commit `b7babef`): PASS

| Item | Resultado |
|---|---|
| C1 | PostgreSQL e coordenador reiniciados com 1 de 5 tarefas concluídas; 5 concluídas, 5 evidências, 0 reservas, 5 unidades |
| C2 retomada | worker morto à força; segunda tentativa concluiu, 1 unidade |
| C2 fencing | outro worker concluiu após o lease; o atrasado recebeu `DENIED` |
| C3 delegação | sem grant, revogado e expirado: zero claim; revogação durante a execução: zero conclusão |
| C3 limites | orçamento de 1 para 2 tarefas: 1 claim, 1 conclusão; cancelamento: nada gasto |
| C4 | senha do banco e credencial ausentes das exportações e dos logs do worker |
| C5 | dump restaurado em pod PostgreSQL descartável, sem rede; contagens e hash das evidências iguais (9 objetivos, 14 tarefas, 115 eventos, 9 evidências) |

"Expirado" foi simulado alterando `expires` no banco, porque o comando aceita no mínimo 1 hora. "Ferramenta não admitida" só tem cobertura nos testes automatizados.

As exportações ficam na VPS em `/home/deploy/m9/evidencias/`:

```
ad1f605653607702648eba09535ac1534e7082284f617dfcd95ca37431a27ca0  c1-163450.json
abb8f169a0e381d21afc205c6841c1e677e65cc2df67bf9e411cf28278bfa73d  c2-163450.json
d31a62dd75f83448ae9314c067c57f0414f604803527f1ff9bf9a0d1712a5e71  c2f-163450.json
8d1ea212a8917d381429681cad30b5e122e66b47549df45a229a841faee7a93e  c3b-163450.json
84feb4dc3e61847101dc5d399c329e9a88c3348b94bb307c67677babab837f85  c3c-163450.json
d7fc12131635fd7aa40aaed67a497274173edc8d54835bcad6716b942f8d1f99  c3e-163450.json
98487e5f8bae112e2db7693c8f1c5dda700971c66d4ec36f975d27f3a9524452  c3r-163450.json
b552de935af2ccbf604f6b1e3f4e3673f7c180c3d7b83819825660a59396746a  c3v-163450.json
317ee38ed04c3c458212381840b106dc8778dc1d352a0446030bf6eccdac4fb3  g0-163450.json
075e91d6f11b51e13dbbca4efcace1745c177fabb2e4acf38de99e8fd6b19346  acceptance.log
```

Estado final: objetivos encerrados, grants de ensaio revogados, worker ocioso com credencial sem grant.

Backup antes da mudança: captura cifrada local `/var/lib/vps-m6/m9-pre/postgres-20261224T160845Z-*.tar.gpg`, sem cópia externa e sem restauração ensaiada.

## Não verificado

- Coleta das métricas: o Prometheus da VPS só descobre pods de `monitoring`.
- Rollback (escala zero, remoção de namespace e banco): não ensaiado.
- Uso além dos ensaios (sem período de observação).

## Pendências

- **Fora da M9, urgente:** o envio do backup M6 ao R2 falha com `AccessDenied` desde 23/12 ~09:04 UTC (PostgreSQL, K3s e Redis). Último ponto externo verificado: 22/12 21:01 UTC.
- O banco `ao` entra no backup M6 (todas as bases), com a mesma falha de envio.
- Cada delegação exige credencial nova no Secret `ao-grant` e reinício do worker; grant de até 7 dias.
- Objetivo com orçamento diferente do orçamento do grant consome tentativas sem executar.
- AO-11, AO-12 e AO-13 abertas; Knowledge Engine e Git Authority não integrados.

## Operar

```bash
k=(sudo k3s kubectl -n engineering)
"${k[@]}" exec deploy/ao-worker -- java -jar /app/agent-orchestrator.jar delegate <budget> <unidades> <horas>
"${k[@]}" exec deploy/ao-coordinator -- java -jar /app/agent-orchestrator.jar submit <objetivo> <budget> <minutos> a b:a
"${k[@]}" exec deploy/ao-coordinator -- java -jar /app/agent-orchestrator.jar status <objetivo>
```
