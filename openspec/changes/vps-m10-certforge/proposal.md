# VPS-M10, onda 1: homologar o CertForge na VPS

Status: proposta, **em espera** (24/12): a prioridade do operador é a M9. Nada implementado; nada mudado na VPS.

## Por que este app primeiro
Tem Dockerfile do backend e do web, compose de release, migrações Flyway, readiness em `/actuator/health/readiness` e ensaio de restore (`deploy/rehearse-restore.sh`) rodado no CI. Lido em `certforge@6d0f1a9`.

## Onda 1: homologação privada
1. CI do CertForge publica `app` e `web` no GHCR, por digest, só em `main`.
2. Namespace próprio, dois Deployments (1 réplica cada), requests/limits, NetworkPolicy. Acesso só pela Tailnet, sem DNS nem rota pública.
3. Banco `certforge` e role própria no `platform-postgres`, segredos criados na VPS sem exibir.
4. Labs do Vercel desligados (sem `VERCEL_*`).

## PostgreSQL 17: testado em 24/12
A plataforma usa o 17 (o backup da M6 recusa outra versão) e o CertForge declara o 18.6. Suíte de `certforge@6d0f1a9` contra `postgres:17.10-alpine`: 307 testes unitários sem falha; 277 de integração com 1 falha, `LabsContainerSessionIT`, que falha igual no 18.6. Usar o `platform-postgres`.
Não verificado no 17: a stack de release, o ensaio de restore e os testes de navegador.

## A medir na homologação
- Memória e CPU dos dois pods (não medidos).
- Conexões do pool: o banco aceita 30 no total, somando os outros serviços.

## Aceite
- Login e uma sessão de estudo completa pela Tailnet.
- Backup da M6 inclui o banco `certforge`, enviado ao R2; restore isolado com contagem por tabela.
- Rollback ensaiado: imagem anterior por digest. Migração Flyway não volta; o caminho é restaurar o backup feito antes.

## Portões (pedem aprovação)
Merge; criar banco, role, namespace e Secrets na VPS; implantar. Exposição pública fica fora desta onda.

## Em aberto
- Há dados reais de estudo hoje, em algum lugar, que precisem ser migrados?
- Alguém além do operador vai usar? Se sim, acesso só pela Tailnet não basta.
