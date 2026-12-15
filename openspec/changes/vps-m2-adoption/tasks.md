# Tarefas VPS-M2

- [x] Inspecionar Terraform legado, arquivos de backend e presença de state local sem ler credenciais.
- [x] Separar metadados externos da raiz Hetzner; preservar recursos/state legado.
- [x] Implementar plano não destrutivo e guard com testes.
- [x] Aplicar somente metadados locais e comprovar segundo plano sem alterações.
- [x] Parametrizar inventário externo e preservar chave/SSH/UFW da M1.
- [x] Implementar Ansible com alvo explícito, aplicação idempotente e rollback restrito.
- [x] Executar aplicação, repetição, rollback, repetição e reconvergência reais.
- [x] Verificar M1 antes/depois; corrigir LF dos arquivos de política.
- [x] Guardar evidências e adicionar testes ao CI; proteger bootstrap legado contra host M1.

Limites: nenhuma API Hostinger autenticada, nenhum import de VM, nenhum backend remoto inspecionado ou alterado; state local de metadados não é backup. K3s pertence à M3.
