# VPS-M1 — Segurança do host Hostinger

Estado desejado em 15/12/2026. A configuração é verificada por `ansible/playbooks/verify-vps-m1.yml`; os arquivos em `ansible/files/vps-m1/` são o estado desejado. O playbook é somente leitura, inclusive em check mode. A adoção/reconciliação integral por Terraform/Ansible é M2.

- Operador SSH dedicado `deploy`, chave ED25519 exclusiva, chave privada mantida na estação do operador e não versionada. Sem login direto root, sem senha SSH, sem encaminhamento de agente/X11.
- O operador é deliberadamente administrador de infraestrutura: sudo integral sem senha para automação; equivale a root, não deve ser reutilizado como identidade de aplicações/CI. Separar identidades de serviço e RBAC nas milestones próprias.
- Firewall UFW default deny incoming/routed, allow outgoing. Somente 22/tcp IPv4/IPv6 permitido. Firewall de provedor não configurado, SSH ainda exposto à internet; rede administrativa privada e política de exposição são M4. Docker/K3s podem alterar regras de encaminhamento; revalidar antes de qualquer publicação.
- Fail2ban SSH com backend systemd, 5 falhas/10 min e ban de 10 min; atualizações automáticas Ubuntu habilitadas.
- Não executar o bootstrap legado `bootstrap-vps.yml` neste host antes de M2/M3: instala K3s, abre portas HTTP/HTTPS e contém política SSH antiga.

## Verificação

```sh
ansible-playbook -i "$INVENTARIO_LOCAL" ansible/playbooks/verify-vps-m1.yml --check
```

Usar inventário local não versionado e chave privada fora do repo, com StrictHostKeyChecking ativo.

## Recuperação
Console independente do provedor foi validado antes da mudança. Cópias protegidas do SSH, UFW, sudoers e da chave pública antiga permanecem em `/root/vps-m1-20261215`. O rollback temporizado de SSH/UFW foi armado antes da alteração e cancelado somente após segunda sessão e rejeição de root/senha. A revogação da chave bootstrap foi posterior. O script não restaura automaticamente a chave bootstrap revogada; recuperação da autenticação anterior exigiria ação explícita pelo console e cópia protegida. Não reabrir autenticação insegura sem necessidade. A execução real de um rollback após sucesso não foi feita; as cópias locais não são backup integral/offsite. Restore integral permanece M6 antes de migração de dados.
