# M6 — captura cifrada do datastore K3s

O script `scripts/vps-m6-encrypted-k3s-snapshot.py` é uma preparação para captura pontual do SQLite via API online. Usa chaveiro GPG exclusivamente público e fingerprint completo, exige diretório privado em tmpfs, verifica integridade e recusa sobrescrever a saída. A cópia temporária sem cifra é removida em saídas normais e exceções; interrupção abrupta pode deixá-la no tmpfs. tmpfs pode ser enviado ao swap: verificar a política de swap do host antes da execução.

O teste automatizado usa dados sintéticos e verifica restauração, recusa de sobrescrita, chaveiro privado e permissões abertas. Um ensaio adicional recusou diretório em disco. Nenhuma captura da VPS foi executada por esta mudança.

Este arquivo cifrado contém somente o datastore. Não contém token de servidor, configuração, credenciais, dados PostgreSQL/Redis ou volumes; sozinho não é um ponto de recuperação integral. Não agenda, envia ao R2, verifica custódia independente nem comprova RPO/RTO. Antes de uso: provisionar e verificar fingerprint por canal independente, confirmar tmpfs e swap, prever limpeza após falha abrupta, proteger a chave de recuperação fora da VPS e do destino, e demonstrar restauração isolada com os demais materiais. M6, M7 e M8 permanecem abertas.
