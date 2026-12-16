# M6 — Captura criptografada Redis real (preparação)

O Redis M5 usa AOF multipart com fsync a cada segundo e ACL montada. O novo
`scripts/vps-m6-redis-backup.py` lê a instância real sem escalar, pausar,
reescrever AOF, executar SAVE/BGSAVE ou alterar as ACLs. Requer o host
designado, identidade do pod/contêiner e digest qualificado, diretório
privado do escritor e chaveiro **somente público** separado.

A captura inclui manifesto ativo, segmentos AOF listados (incluindo base
RDB quando existente) e arquivo ACL, exclusivamente dentro do ciphertext.
Não captura arquivos órfãos nem `dump.rdb` independente, pois AOF é o
estado autoritativo da configuração atual. Faz segunda leitura byte a byte,
revalida manifesto e identidade do contêiner. Rejeita rotações/mudanças
observadas, formatos inesperados, caminhos arbitrários e tamanhos excessivos.
Não pretende produzir snapshot consistente sob carga concorrente; se o
ativo não ficar estável, a captura falha e exige estratégia própria
de persistência/snapshot sem interrupção. Não garante flush de dados em memória.

A execução exige `--execute-live-redis-capture --writer-state-dir DIRETORIO
--public-keyring DIRETORIO --recipient FINGERPRINT`. Usa os limites e lock
canônicos do escritor e não imprime conteúdo, ACL nem credenciais. O
arquivo gerado não é enviado automaticamente. Antes de promover:
validar captura real, transportar via R2 com GET independente, restaurar
em container por digest isolado, comparar inventário/ACL e testar
autenticação positiva e negativa, medir RPO/RTO, então incluir no ciclo
recorrente após qualificação. Nenhum teste de fixture constitui essa prova.

Teste: `python3 -m unittest discover -s tests -p test_vps_m6_redis_backup.py -v`.
