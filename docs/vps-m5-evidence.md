# Evidências VPS-M5 — 15/12/2026

Nó srv2278915, K3s v1.36.1+k3s1. Implantação exclusivamente sintética, sem migração.
- PostgreSQL 17 + pgvector e Redis 7.4 Alpine fixados por digest OCI.
- PVs locais estáticos m5-postgres (10 GiB) e m5-redis (2 GiB), RWO, Retain, PVC Bound. Capacidade declarada, não quota de filesystem.
- StatefulSets 1/1; serviços headless internos, sem NodePort/LoadBalancer, sem listeners nas portas 5432/6379 do host.
- Secrets gerados no host, SCRAM PostgreSQL e Redis ACL com usuário default desativado. Namespace data restricted, default-deny ingress/egress. Sem credenciais no Git.
- Dry-run server-side de quotas, storage e workloads aprovado. Orçamento total 3000m CPU e 9 GiB de limites preservado; data 1000m/2Gi, mcp 500m/2Gi, bff 500m/1Gi, vos 250m/1Gi, monitoring 250m/1536Mi, edge 350m/1Gi, edge-connector 150m/512Mi.
- 24 testes PASS: PGVECTOR_A, PGVECTOR_B, VECTOR_DISTANCE, POSTGRES_B, A_CROSS_DB_DENIED, B_CROSS_DB_DENIED, WRONG_PASSWORD_DENIED, POSTGRES_LEAST_PRIVILEGE, REDIS_A_WRITE, REDIS_B_WRITE, REDIS_A_READ, REDIS_B_READ, REDIS_A_CROSS_KEY_DENIED, REDIS_B_CROSS_KEY_DENIED, REDIS_ADMIN_DENIED, REDIS_UNAUTHENTICATED_DENIED, RBAC_CROSS_NAMESPACE_DENIED, NETWORK_DENY_PORT_5432, NETWORK_DENY_PORT_6379, BOTH_PODS_RECREATED, POSTGRES_A_PERSISTENCE, POSTGRES_B_PERSISTENCE, REDIS_A_PERSISTENCE, REDIS_B_PERSISTENCE.
- Após recriação: dois StatefulSets Ready, PVCs Bound; RAM disponível 14771 MiB, raiz 3,2G usados/190G disponíveis. Sem benchmark de carga.
- Testes são de persistência após recriação de Pods, não desastre de disco/nó ou restauração externa. M6 obrigatória antes de dados reais. Sem HA; tráfego interno de teste sem TLS; nomes de aplicações e usuários são sintéticos. Nenhuma aplicação real autorizada.
- Rollback não destrutivo documentado; preservar volumes e segredos; redução de quotas anterior a qualquer ampliação. Não executar limpeza destrutiva.
