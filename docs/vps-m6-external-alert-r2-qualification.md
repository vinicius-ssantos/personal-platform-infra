# M6 — Qualificação externa incremental (16/12/2026)

## Monitoramento independente do túnel

Política de notificações Cloudflare `VPS M6 - Tunnel health`, tipo `tunnel_health_event`, habilitada, filtrada exclusivamente pelo túnel `personal-platform-vps`. Criada via API após leitura de elegibilidade e das políticas existentes. Reutiliza o destinatário já configurado na política financeira; endereço não versionado. Readback confirmado. Teste oficial da política retornou sucesso; histórico registra despacho por email em 16/12/2026 03:54:58 UTC, não silenciado. Nenhum túnel interrompido, DNS alterado ou endpoint administrativo exposto. Despacho não prova leitura na caixa postal e não cobre alertas internos Prometheus. Rollback: desabilitar exclusivamente esta política, não a financeira nem o túnel. Não reaplicar módulo Terraform legado para reconciliar esta configuração.

## Proteção financeira

A política financeira existente está habilitada com limiares US$0,01/0,02/0,05/0,10. Trata-se de notificação, não teto de cobrança. Inventário R2 antes da nova escrita: 400 bytes. Após: 656 bytes. Regras lock e lifecycle de 30 dias preservadas; prazo efetivo ainda não transcorrido. Nenhum serviço pago novo contratado.

## Credencial dedicada

Token de conta `platform-vps-backup-r2-m6`, validade até 15/01/2027, única permissão Workers R2 Storage Bucket Item Write, recurso específico do bucket `personal-platform-backups` (jurisdição default). Não concede administração de bucket ou token. Escopo e validade lidos novamente após criação. O token amplo de setup (vence em 23/12) não é usado como credencial de rotina.

Provisionamento: RSA-OAEP SHA256 com chave não exportável do Windows; teste de transporte antes da emissão; derivação SHA-256 do valor S3 dentro do ambiente Cloudflare; armazenamento protegido por DPAPI CurrentUser em diretório privado do perfil do operador fora do Git, round-trip local verificado. Nenhum valor secreto impresso. Referência oficial: https://developers.cloudflare.com/r2/api/tokens/. Custódia desta credencial não equivale à custódia independente da chave privada de recuperação. Ainda não há consumidor de backup recorrente na VPS. Rotacionar antes de 15/01 e testar substituição sem revogar prematuramente a credencial anterior.

## S3 — teste real de menor privilégio

- ListObjectsV2 do bucket dedicado: sucesso, 400 bytes preexistentes, inventário sem paginação.
- PUT e GET de fixture RSA cifrada (256 bytes), chave exclusiva; SHA-256 21b37e1aa72e703f4f9bec8375e4ded870e716e9dc27702e0acbbd265de30af6 confirmado após download.
- ListBuckets na raiz: HTTP 403, como esperado para escopo restrito.
- API administrativa confirmou os dois objetos sintéticos, 656 bytes ao todo. Nenhuma exclusão; retenção preservada.
- Este ensaio não substitui backup consistente real, teste de restore de K3s/PG/Redis, rotação automática, escritor único durável, ou recuperação fora do PC.

## Estado e limites

M6 permanece aberta: backup recorrente do estado de controle com custódia independente e restore integral, alertas internos com entrega externa, retenção efetiva e decisão de Grafana ainda pendentes. O laboratório anterior de boot descartável do K3s 1.36.1 falhou inicialmente por rede interna e argumentos PowerShell/multicall; recursos temporários removidos. Repetição corrigida submetida à revisão de segurança Desktop Commander; resultado não confirmado nesta evidência. Não promover M7 real antes da qualificação M6. A VPS mantém 9 pods saudáveis na última amostra, sem mudança de serviços. Argo CD permanece não instalado.
