# M6 — transporte de artefatos cifrados

A função `scripts/vps-m6-recovery-transfer.py` prepara transferência de bytes já cifrados, exige hash esperado, aplica orçamento e usa chave de objeto aleatória. O wrapper reutiliza o lock POSIX e o inventário do transporte sintético. Um GET posterior verifica hash e metadados; falha após PUT pode deixar um objeto cuja chave precisa ser reconciliada antes de nova tentativa. Não há exclusão automática.

O lock coordena somente escritores cooperantes no mesmo host e diretório privado. Não protege contra outros hosts ou credenciais. A função não verifica cifragem nem destinatário: antes de invocá-la, validar decifragem com a chave de recuperação em ambiente protegido e comparar o hash exato. Não há CLI, agendamento, provisionamento de credenciais, restore completo ou política de retenção implementados aqui. Não é prova de M6.

Testes locais usam cliente simulado; a integração POSIX cobre o lock local. Nenhum backup real foi enviado por esta mudança.
