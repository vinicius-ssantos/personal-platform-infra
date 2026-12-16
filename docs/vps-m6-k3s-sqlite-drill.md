# VPS-M6 — ensaio de cópia consistente do SQLite do K3s

Data: 16/12/2026 (BRT). K3s v1.36.1+k3s1, nó único.

- SSH privado autenticado e cluster Ready.
- Datastore SQLite confirmado; script `scripts/vps-m6-k3s-sqlite-drill.py` executado no host via stdin com sudo, sem alterar o serviço.
- API online backup SQLite, fonte aberta em modo somente leitura; cópia temporária com umask 077 e segunda cópia isolada.
- PRAGMA integrity_check aprovado nas duas cópias; 1.524 linhas na tabela kine em ambas, 3.907.584 bytes. Nenhum conteúdo de linhas, token ou segredo emitido. Temporários removidos ao sair.
- Testes de unidade: 3/3 (cópia, fonte preservada, base vazia e fonte ausente). Python via WSL após falhas de resolução do executável Windows e do caminho; execução final OK.
- 9/9 pods Ready na amostra; 14.600 MiB disponíveis; PVCs Prometheus e Loki Bound. Prometheus configurado para 7 dias e 512 MB. Janela efetiva de 7 dias ainda não demonstrada.
- API R2 confirmou bucket privado, lock/lifecycle 30 dias e um objeto sintético criptografado do ensaio anterior.

Limites: integridade de SQLite não equivale a iniciar K3s restaurado, recuperar token/material criptográfico, exportar snapshot cifrado ou reconstruir a VPS. O backup temporário não é um ponto de recuperação durável. Não foi feita migração de dados, reinício, alteração de quota ou deploy. M6 permanece aberta; M7 não é liberada para promoção real. Rollback não aplicável à leitura; temporários de ensaio são removidos. As alterações de código podem ser revertidas sem afetar o cluster.
