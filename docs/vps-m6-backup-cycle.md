# M6 — Ciclo recorrente de captura e verificação (preparação)

O CLI `scripts/vps-m6-backup-cycle.py` reutiliza os coletores PostgreSQL/K3s/Redis e o transporte R2 já qualificado. Não realiza restauração, exclusão, rotação de credenciais ou instalação. A execução real exige a flag explícita, root no host designado, três diretórios privados distintos (escritor dedicado, journal e chaveiro somente público) e a credencial R2 dedicada provisionada pelo procedimento autorizado existente. Nunca colocar credenciais no Git, argumentos de linha de comando ou logs. Não reutilizar o diretório de capturas manuais: apenas este ciclo deve escrever nele; outros escritores devem usar o mesmo contrato de exclusão e não disputar orçamento durante o ciclo.

## Funcionamento e recuperação

- Janela planejada de captura/GET: 12h desde a publicação do ciphertext (a transferência tardia não renova a idade do ponto), com execução horária proposta, para reservar folga ao RPO alvo de 24h. Ainda não é RPO comprovado.
- Journal atômico e lock cooperativo em diretório separado; cada coletor/transferência também utiliza a trava do escritor. PostgreSQL, K3s e Redis AOF são executados sequencialmente no mesmo ciclo.
- A tentativa é contabilizada *antes* da captura; após interrupção, a presença de exatamente um arquivo novo em relação ao inventário do journal permite retomar o mesmo ponto. Ambiguidade, symlink e hash divergente são recusados. Falha de transporte mantém o ciphertext e a chave imutável para reconciliação.
- Máximo de 3 tentativas por ciclo/ativo; falha de um ativo não impede o outro. Após bloqueio, investigar e reconciliar o journal e o objeto exato antes de uma nova tentativa autorizada. Não apagar journal para forçar sucesso.
- O retorno é não zero se qualquer ativo falhar/bloquear; evidência JSON não contém dados de banco nem credenciais. Tempo limite de captura de 20 minutos por ativo e limites do SDK/coletores existentes. O serviço futuro precisa de timeout global e alerta de falha e ausência de confirmação.
- Nenhum ponto é excluído automaticamente. Limite local existente de 512 MiB e limite R2 de 8 GB são preservados. A política local de limpeza segura após GET externo verificado, retenção e rotação ainda precisa de qualificação; sem ela, o escritor pode bloquear em capacidade.
- O sucesso indica captura externa verificada, **não** restauração nem RTO. Outros ativos fora de PostgreSQL, K3s e Redis seguem procedimentos separados.

## Homologação antes de ativar o timer

1. Provisionar diretórios privados 0700, código fixado por commit e a versão qualificada do SDK. Validar fingerprint público e método autorizado de fornecer configuração R2 em processo. Manter chave privada fora da VPS. Não ativar com credencial provisória.
2. Ensaio controlado no host designado: invocar o CLI com `--execute-live-cycle --writer-state-dir <diretorio> --journal-dir <diretorio> --public-keyring <diretorio> --recipient <fingerprint>`. Não registrar valores secretos. Comparar GET independente, journal e hashes.
3. Demonstrar recuperação após falha de transporte e reinício, sem criar pontos duplicados; observar uso de CPU, RAM e disco. Validar que o monitoramento detecta falha e ausência de verificação por ativo.
4. Apenas após os controles acima qualificados, versionar e instalar serviço oneshot + timer systemd horário, com execução sequencial e timeout global. Medir a série temporal, retenção e RPO real; verificar restore isolado.
5. Rollback: desativar apenas o timer/serviço novo; conservar journal e ciphertext. Não alterar serviços de produção nem eliminar recovery points.

Testes locais: `python -m unittest discover -s tests -p test_vps_m6_backup_cycle.py -v`. Fixtures simuladas não demonstram operação VPS/R2. M6 e M7 permanecem abertas.

## Verificador de saúde independente

`python3 scripts/vps-m6-backup-health.py --journal-dir <diretorio-privado>` lê o journal
atômico sem alterar estado, executar captura, acessar R2 ou usar credenciais.
Emite JSON sanitizado por ativo e sai 0 somente se todos estiverem saudáveis;
ausência, pendência, falha, bloqueio, incoerência e idade excessiva retornam 1.
A idade usa o timestamp de publicação no nome do ciphertext, não o horário
do GET (uma transferência tardia não torna um backup antigo recente).
Alerta antecipado em 18h; estado stale em 23h, com margem para captura de até
20 minutos e RPO alvo de 24h. Isto não prova o instante transacional exato,
a persistência externa atual nem a restaurabilidade. O verificador deve
ser chamado por mecanismo periódico independente do escritor; a entrega em
canal externo ainda deve ser implantada e qualificada. Não ativa serviço
nem timer.
