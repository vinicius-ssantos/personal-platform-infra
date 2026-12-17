# VPS-M6 — Homologação real (17/12/2026)

## Resultado

Captura externa criptografada e leitura de confirmação foram executadas no host `srv2278915` para K3s SQLite, PostgreSQL lógico e Redis AOF. Os três ciphertexts foram baixados diretamente do R2, tiveram SHA-256 conferido e foram restaurados em ambientes isolados sem rede. A nova versão do ciclo inclui os três ativos; o commit instalado é `d98ac8fc7e634476ac35ffbc8e6d52800ded8efa`.

## Evidências da captura e do transporte

| Ativo | Resultado do ciclo | Bytes | SHA-256 verificado no R2 | Resultado do restore |
| --- | --- | ---: | --- | --- |
| K3s SQLite | verified | 3.922.862 | `decd172988de41cbd7324dfb0b463adf2f706f70c2c0411d9b6650adb142d1cd` | `PRAGMA integrity_check=ok`; tabela `kine` não vazia |
| PostgreSQL lógico | verified | 61.910 | `4f368361d37da0dd31054f588986a48be46aba72264e03ad0cbedd5da56c11bb` | 3 bancos restaurados no PostgreSQL isolado |
| Redis AOF | verified | 10.705 | `b11c53e38bfe36c7c18020159dc8c0e5b6b63a1053e0b3cd57eefbbe26d46bbc` | AOF carregado; verificadas as duas chaves sintéticas `m5-probe` |

O probe de saúde leu o journal e retornou `healthy` para K3s, PostgreSQL e Redis. A restauração executou em containers Docker com `--network none`, limites de CPU/memória e remoção confirmada ao final. Nenhum restore foi aplicado à VPS de produção. O ensaio prova leitura e recuperação dos objetos publicados em 17/12; não recupera ciphertexts históricos cifrados pela chave anterior.

## Agendamento, retenção e alertas

- Serviço `vps-m6-backup-cycle.service` executa o ciclo por timer horário, com atraso aleatório de até 5 minutos. O ciclo faz upload somente quando o ponto atinge 12 horas de idade; execução manual do serviço retornou `not_due` para os três ativos, sem novos uploads.
- Serviço `vps-m6-backup-health.service` verifica o journal a cada hora no minuto 30. Qualquer ativo ausente, falho, bloqueado, inválido ou fora da janela faz o serviço falhar. Ambos os serviços usam `OnFailure` para emitir evento `daemon.crit` no journal do sistema. O caminho local de falha foi exercitado.
- Prometheus, Loki e Alloy permanecem prontos no namespace `monitoring`. A política Cloudflare de saúde do túnel já teve despacho de email confirmado em 16/12/2026. Esse email alerta sobre túnel; falhas do ciclo M6 geram evento local no journal e ainda não têm destinatário externo próprio.
- Bucket R2 `personal-platform-backups`: proteção e lifecycle de 30 dias confirmados por leitura de configuração. Como a regra foi instalada recentemente, o vencimento real ainda não transcorreu.
- O writer local conserva ciphertexts e falha de modo fechado ao atingir o limite existente de 512 MiB; nenhuma limpeza automática ou exclusão no R2 foi adicionada. Uso após a captura desta homologação: aproximadamente 3,9 MiB.

Os arquivos systemd homologados estão em `ansible/files/vps-m6/`. As unidades instaladas passaram `systemd-analyze verify`; ambos os timers estão enabled e active. Credenciais R2 ficam fora do Git em `/etc/vps-m6/r2.env` (`root:root`, `0600`). A chave privada de recuperação fica fora da VPS no cofre local do operador; somente a chave pública está instalada em `/etc/vps-m6/keyring/`.

**Localizar a chave para recuperação:** `%LOCALAPPDATA%\VPS-M6\recovery\.env`, variável `VPS_M6_GPG_RECOVERY_PRIVATE_KEY_B64`. O guia local `RECOVERY.md` no mesmo diretório contém verificação/importação temporária em WSL e instruções de restore. Fingerprint esperado: `8B7504783D49E6F8B8779A2A35B469F7EAE3226D`. O arquivo `.env` e o conteúdo da chave nunca devem ser commitados; este repositório registra apenas caminho, variável e fingerprint.

## Limites e operação

- Esta qualificação mede um ciclo inicial e uma restauração; a série temporal ainda precisa acumular para comprovar RPO/RTO operacionais sob falhas e crescimento real.
- O token R2 dedicado expira em 15/01/2027 e precisa ser rotacionado antes dessa data. A chave privada recém-gerada tem fingerprint `8B7504783D49E6F8B8779A2A35B469F7EAE3226D`; sua custódia local deve ser copiada pelo proprietário para outro meio independente.
- Rollback: `systemctl disable --now vps-m6-backup-cycle.timer vps-m6-backup-health.timer`. Preserve o journal, os ciphertexts e a chave de recuperação. Os serviços de produção e os objetos R2 não precisam ser alterados.

## Validação de código

- `test_vps_m6_backup_cycle.py`: 11 testes aprovados.
- `test_vps_m6_backup_health.py`: 7 testes aprovados.
- PR #384 mesclada após CI verde: https://github.com/vinicius-ssantos/personal-platform-infra/pull/384.
