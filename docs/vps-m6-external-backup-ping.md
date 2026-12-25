# M6 — Aviso externo de falha de backup

Estado: **instalado em 25/12/2026** (UTC) com aprovação do operador. Bloco A do recorte da M11.

A checagem horária `vps-m6-backup-health` avisa um monitor externo quando passa; a unit de falha avisa `/fail`. Sem aviso dentro da janela (falha, VPS fora do ar ou sem rede), o monitor manda e-mail.

## Operador
1. Criar o check no monitor (ex.: healthchecks.io): período 1 h, tolerância 1 h, e-mail confirmado.
2. Gravar a URL em `/etc/vps-m6/healthcheck.url` (`root:root`, 0600), sem passar por chat ou Git.

## Instalação (exige aprovação)
| Arquivo em `ansible/files/vps-m6/` | Destino |
|---|---|
| `vps-m6-ping.sh` (0755) | `/etc/vps-m6/scripts/` |
| `vps-m6-backup-health-ping.conf` | `/etc/systemd/system/vps-m6-backup-health.service.d/ping.conf` |
| `vps-m6-backup-failure-ping.conf` | `/etc/systemd/system/vps-m6-backup-failure.service.d/ping.conf` |

Depois: `systemctl daemon-reload` e `systemctl start vps-m6-backup-health.service`.

## Aceite
O monitor fica verde; `vps-m6-ping.sh fail` gera e-mail; a checagem seguinte volta a verde. A ausência de aviso é provada deixando o timer parado além da janela, religando em seguida.

## Rollback
Remover os dois `ping.conf` e executar `systemctl daemon-reload`.

## Evidência, 25/12/2026
- Units verificadas; checagem `success` antes e depois; nenhum erro de aviso no journal.
- Falha de teste disparada na VPS: e-mail DOWN às 00:49:42 UTC e e-mail UP às 00:51:13 UTC na caixa do operador.
- Pendente: o check ainda está com período de 1 dia (deve ser 1 h com 1 h de tolerância), então a ausência de aviso só seria percebida depois de mais de um dia. A ausência de aviso não foi ensaiada.
