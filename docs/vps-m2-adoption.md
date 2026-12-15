# VPS-M2 — Adoção de host existente

A Hostinger é proprietária do ciclo de vida da VM contratada. A raiz Terraform
`terraform/vps-existing` mantém somente metadados locais (`terraform_data`),
sem provider de nuvem, chamadas de API ou provisioners. Não equivale a importar
ou gerenciar o servidor pela API da Hostinger. O módulo Hetzner legado
`terraform/vps` e seu state/backend permanecem separados e não são migrados.

## Terraform
- Preencher terraform.tfvars local não versionado; não incluir credenciais.
- Executar init, validate e plan com plano salvo. Inspecionar apenas a saída
  sanitizada do guard; state, plano e inventário contêm endereço de infraestrutura.
- Aplicar somente o plano salvo aprovado por `scripts/verify-vps-existing-plan.py`.
- Segundo plan deve ser no-op. Não usar destroy, state rm, import ou migrar backend
  legado. O state de metadados local não representa backup da VPS.

## Ansible
Usar inventário local e chave existente de deploy, StrictHostKeyChecking ativo.
Executar `verify-vps-m1.yml --check` antes/depois.
`adopt-existing-vps.yml` exige hostname esperado explícito e usuário deploy;
cria somente /opt/personal-platform e diretórios data/backups/logs protegidos.
Se houver diretórios preexistentes não reconhecidos ou drift, interrompe sem
sobrescrever. Não instala K3s, não abre portas nem altera SSH.
Modo --check é somente leitura. A segunda aplicação deve reportar changed=0.

Rollback (somente antes de qualquer workload): executar o mesmo playbook com
m2_action=rollback e m2_rollback_confirm=true. Recusa diretórios não vazios,
sem marcador de propriedade ou inesperados; remove somente diretórios vazios
criados pela M2. Revalidar M1 depois. Recuperação integral permanece M6.
