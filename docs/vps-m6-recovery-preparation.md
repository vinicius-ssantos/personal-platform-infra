# VPS-M6 — Preparação de observabilidade e recuperação

## Dependências
M5 encerrada; M4 ainda aberta. Não promover o overlay completo nem migrar dados reais antes de M4 e M6 qualificadas. A zona vinissiuss.io está ativa e os NS publicados. Prova HTTPS sintética por resolução explícita ao IP retornado pelo DNS autoritativo: conteúdo esperado e TLS verificado; resolução normal do subdomínio ainda não qualificada. Rotas/fixtures temporários removidos.

## Inventário e critérios
- PostgreSQL/pgvector M5: dump lógico por banco e roles, restauração em instância isolada, checks de extensões, permissões, contagem/hash e consultas. Redis M5: AOF e snapshot consistentes; ensaio de recuperação isolada com ACL e chaves. Dados de teste apenas.
- mcp-social: SQLite ainda não implantado. Backup diário atual no manifesto R2 pressupõe bucket/credenciais e precisa revisão de consistência, criptografia client-side antes do upload e teste de restauração antes de dados reais.
- Kubernetes: datastore, configuração, tokens de recuperação, estado Git/IaC e segredos conforme disaster-recovery.md; não exportar em claro nem publicar. Recuperação de nó inteiro permanece obrigatória antes de promoção.
- Logs Loki: janela operacional 7 dias, não backup por padrão; PVC local Retain e alerta de disco. Métricas Prometheus: 7 dias conforme baseline, inicialmente efêmeras; decidir persistência após medição. Grafana: provisionamento por Git, credenciais individuais, sem acesso anônimo nem exposição pública. Alloy: usar API de logs do Kubernetes e RBAC mínimo, sem hostPath privilegiado; verificar fluxo de métricas. Alertas: testar regra, disparo, recuperação e entrega em canal real autorizado.
- Owners: operador da plataforma responsável por infraestrutura; proprietários/retention de dados reais por aplicação não qualificados. Proposta inicial: backups diários por 30 dias, RPO 24h e RTO medido em restore; revisão necessária antes de produção. Logs 7 dias, sem arquivo de longo prazo.
- Orçamento vigente: 3 vCPU/9 GiB total. Monitoring: 250m CPU e 1536Mi limite. Os quatro containers existentes somam 2 CPU/2 GiB nos limites; não aplicar diretamente. Definir execução por etapas e ajustar quotas preservando total, reservar 3 GiB disponíveis no host. Não tratar ociosidade instantânea como capacidade de produção.
- R2 e alertas: variáveis R2_ENDPOINT, R2_BUCKET, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, HEALTHCHECKS_BACKUP_URL ausentes no .env local consultado; isso não prova ausência em outras fontes. Não criar serviços pagos, tokens amplos, nem enviar dados para destinos não verificados.
- Backup final: destino externo com acesso restrito, criptografia autenticada antes do upload, chave de recuperação separada do destino e do VPS, rotina de retenção com proteção contra exclusão indevida, verificação de integridade e teste de restore. Snapshot Hostinger não substitui este controle.

## Ensaio independente
scripts/vps-m6-postgres-drill.py exporta somente public.m5_probe (dados M5 sintéticos) através de SSH verificado. GPG AES256 no WSL, cópia e chave em diretórios privados distintos no PC, sem valores em Git/terminal. Verifica hash e rejeita truncamento. Restauração em container pgvector por digest sem rede, sem portas, com limites CPU/RAM, descartável. O modo trust é exclusivamente para laboratório sem rede; não é configuração de produção. Arquivo e chave de laboratório permanecem na mesma estação; isso não qualifica backup de produção ou custódia de chave independente. Não executa retenção automática, não inclui roles/secrets/Redis/dados reais e não substitui restore integral.

## Pendências
M4 qualificada; definir e validar destino externo, chave e retenção; concluir inventário por aplicação; testar Redis/SQLite quando aplicável e recuperação integral; implementar stack de observabilidade dentro do orçamento; qualificar alertas reais; CI, evidência e reconciliação da M6.

## Evidências 15/12/2026
Ensaio exit 0 em 48,32 s (inclui preparo e container): 6 PASS — dump sintético, arquivo externo criptografado (759 bytes), hash após descriptografia, rejeição de truncamento, restore da tabela com distância vetorial 0, remoção do container. A execução inicial removeu o container sem -v; eventual volume anônimo não identificado não será removido por heurística. Script ajustado para remover volumes anônimos nas próximas execuções. Sem dados reais.

## Ensaio Redis — 15/12/2026
6 PASS, exit 0, 8,72 s de execução (inclui preparação). AOF sintético consistente após parada controlada, fonte reiniciada e Ready, arquivo GPG AES256 externo de 496 bytes, hash conferido e truncamento rejeitado, ambas as chaves restauradas, ACL cruzada negada e container/volumes descartáveis removidos. ACL local recriada com credenciais temporárias, sem exportar segredos de origem. PostgreSQL e Redis 1/1, PVCs Bound; nenhum container de restore remanescente. Chave e cópia no mesmo PC; não prova recuperação integral nem custódia independente. Nenhum dado real.
