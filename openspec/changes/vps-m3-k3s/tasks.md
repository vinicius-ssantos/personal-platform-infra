# Tarefas VPS-M3

- [x] Verificar pré-requisitos M1/M2 e host vazio.
- [x] Fixar versão/checksum oficial e instalar K3s com configuração protegida.
- [x] Validar nó Ready, CoreDNS, Metrics Server e API.
- [x] Aplicar namespaces, RBAC, quotas, LimitRange, Pod Security e network policies.
- [x] Testar tráfego permitido/negado, RBAC, limites, quota, PSA e NodePort.
- [x] Comprovar criptografia do secret sintético no SQLite.
- [x] Confirmar limpeza, reinício controlado e revalidação M1 (10/10).
- [x] Validar sintaxe e renderização do overlay VPS.
- [ ] Integrar após CI.

Sem migração, benchmark, exposição pública de aplicações ou restore integral. M4 investiga borda e M5 storage.
