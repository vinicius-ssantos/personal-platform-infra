# M6 — transporte de artefatos cifrados

A função `scripts/vps-m6-recovery-transfer.py` prepara transferência de bytes já cifrados, exige hash esperado, aplica orçamento e usa chave de objeto aleatória. O wrapper reutiliza o lock POSIX e o inventário do transporte sintético. Um GET posterior verifica hash e metadados; falha após PUT pode deixar um objeto cuja chave precisa ser reconciliada antes de nova tentativa. Não há exclusão automática.

O lock coordena somente escritores cooperantes no mesmo host e diretório privado. Não protege contra outros hosts ou credenciais. A função não verifica cifragem nem destinatário: antes de invocá-la, validar decifragem com a chave de recuperação em ambiente protegido e comparar o hash exato. Não há CLI, agendamento, provisionamento de credenciais, restore completo ou política de retenção implementados aqui. Não é prova de M6.

Testes locais usam cliente simulado; a integração POSIX cobre o lock local. Nenhum backup real foi enviado por esta mudança.

## Reconciliação de caminhos M6 — 16/12/2026

O transporte canônico é `put_verified` em `vps-m6-r2-transport.py`; os wrappers sintético (#363), genérico (#372) e K3s (#373) compartilham PUT condicional If-None-Match: *, orçamento, validação de chave e hash esperado, GET limitado, ContentLength, SHA-256 e escopo de metadata. Após resposta incerta, faz GET da mesma chave e aceita somente bytes e metadata idênticos; não repete PUT nem exclui objetos. Em conflito ou erro de verificação, registra a chave para reconciliação, sem imprimir corpo de erro do provedor. Lock POSIX continua obrigatório no chamador. A função é transporte, não prova de cifragem nem de custódia; não coordena outros hosts.

O snapshot isolado #369 permanece ferramenta de ensaio parcial; a captura real canônica é #373 (SQLite, token e configuração). Não agendar ambos. A mudança mantém interfaces dos wrappers para compatibilidade. Antes de promover o escritor único, reconciliar inventário externo com os demais agentes. O orçamento 8 GB é operacional, não limite financeiro imposto pelo provedor.

Evidência real anterior: arquivo k3s-20261216T154535Z-9ba84c1087b643d599c61409dccb2aee.tar.gpg, 3922559 bytes, SHA-256 3f96e9f33429525f3f18629351b278ef7ad70efe6c4306d15c6e36eac8d5f3df; captura 0,32s, descriptografia e integridade fora da VPS 4,04s, quatro membros, SQLite 3907584 bytes, 1511 linhas Kine e nove linhas com prefixo cifrado. Revalidação em VPS e estação confirmou hash idêntico. Esta evidência não confirma upload, boot do cluster real ou RTO integral.
