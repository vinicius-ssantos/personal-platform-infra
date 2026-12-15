# VPS-M3 — Fundação Kubernetes K3s

K3s v1.36.1+k3s1 (linux/amd64), binário de release verificado pelo SHA-256
fixado no script. Nó único; não há alta disponibilidade. SQLite padrão,
secrets criptografados no datastore, kubeconfig root-only. Traefik,
ServiceLB e local-storage desabilitados até M4/M5. Não criar NodePort,
LoadBalancer ou Ingress nesta etapa. O UFW da M1 mantém o ingresso SSH
e nega o restante; confirmar a API inacessível externamente e não exportar
kubeconfig. O Kubernetes pode inserir regras iptables; antes de publicar
qualquer serviço, reavaliar exposição, inclusive encaminhamento.

## Instalação
Usar bundle com config.yaml e k3s.service e executar scripts/vps-m3-install.sh
como root via sudo no host explicitamente verificado. O script recusa
instalação prévia e usa checksum de release; não reinicia a VPS. Verificar
systemctl, node Ready, pods de sistema, readyz e secrets-encrypt status.

## Rollback
Se a instalação falhar, preservar logs sanitizados, parar/desabilitar k3s
e revalidar SSH/UFW. Não apagar datastore, chaves ou configuração
automaticamente. A remoção integral exige decisão explícita, preservação
de dados e validação das regras CNI/iptables. Sem aplicações reais nesta fase.
O backup integral permanece M6.

## Fundação aplicada
Namespaces mcp, bff, vos, monitoring; Pod Security baseline v1.36 (warn restricted).
As políticas existentes permitem fluxos de ingresso selecionados entre namespaces; egress continua aberto conforme arquitetura existente. Default service account sem token automático; platform-reader tem somente get/list/watch em pods, services e configmaps do próprio namespace. platform-puller preservado sem token automático. Nenhum kubeconfig administrativo exportado.
Quotas agregadas: limites 2500m CPU / 7,5 GiB RAM (mcp 1000m/3Gi, bff 500m/1Gi, vos 500m/1536Mi, monitoring 500m/2Gi); requests 1250m/3840Mi. Limites não incluem kube-system; reserva do orçamento de M0 para o sistema. Cada namespace tem até 12 pods, zero NodePorts e zero LoadBalancers. Limites iniciais conservadores; M6/M8 devem ajustar quotas e workloads existentes antes de promoção. Em particular, Alloy pode exigir hostPath incompatível com baseline; não afrouxar toda a namespace, tratar exceção ou substituir coleta em M6.
Aplicar os arquivos de namespaces, serviceaccounts, networkpolicies e controls.yaml separadamente, sem o overlay completo. O overlay VPS inclui os controles para futura reconciliação, não inclui fixtures. Script verify usa pods BusyBox 1.37.0 descartáveis e secret sintético; testa rede, RBAC, limites, quota, Pod Security, NodePort e criptografia no SQLite sem exibir dados. Limpeza explícita dos nomes de teste.
M3 não comprova isolamento completo de todos os fluxos nem segurança externa IPv6; não há benchmark de carga. M4 valida rotas e borda. A API 6443 e kubelet 10250 estão bloqueados a partir da estação no teste IPv4, mas os sockets do K3s escutam em todas as interfaces; UFW é a barreira externa. A estação reportou TCP 80/443 alcançáveis sem resposta HTTP; host não possui listeners, ingress, NodePorts ou LoadBalancers nessas portas. Investigar caminho de rede em M4 antes de qualquer publicação.
