# VPS-M10, onda 1: homologar o CertForge na VPS

Status: proposta. Nada implementado; nada mudado na VPS.

## Por que este app primeiro
Tem Dockerfile do backend e do web, compose de release, migrações Flyway, readiness em `/actuator/health/readiness` e ensaio de restore (`deploy/rehearse-restore.sh`) rodado no CI. Lido em `certforge@6d0f1a9`.

## Onda 1: homologação privada
1. CI do CertForge publica `app` e `web` no GHCR, por digest, só em `main`.
2. Namespace próprio, dois Deployments (1 réplica cada), requests/limits, NetworkPolicy. Acesso só pela Tailnet, sem DNS nem rota pública.
3. Banco `certforge` e role própria no `platform-postgres`, segredos criados na VPS sem exibir.
4. Labs do Vercel desligados (sem `VERCEL_*`).

## Bloqueio a resolver antes
O CertForge usa PostgreSQL 18.6; o `platform-postgres` é 17, e o backup da M6 recusa outra versão.
- **Preferido:** rodar a suíte do CertForge em PostgreSQL 17. Se passar, usar o banco da plataforma.
- **Se não passar:** instância própria de PostgreSQL 18, com backup e restore próprios (mais memória e mais operação).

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
