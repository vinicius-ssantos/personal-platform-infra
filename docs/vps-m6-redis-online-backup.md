# M6 — Captura online Redis AOF (preparação)

O coletor `scripts/vps-m6-redis-backup.py` verifica o StatefulSet, pod, digest,
argumentos e PVC/PV esperados no host designado. Captura os arquivos multipart
AOF enumerados no manifesto, com limite agregado de 48 MiB, sem parar Redis,
alterar configuração, executar BGSAVE, ler valores por cliente ou copiar ACL.
Exige uma base RDB e ao menos um incremental, arquivos regulares sem symlink,
sem rewrite/arquivos extras e identidade/tamanho/mtime/ctime estáveis antes,
durante e após leitura, recusando alterações ou substituições. O snapshot é
cifrado em memória com a chave pública existente e publicado localmente
sem sobrescrever outro ponto. A chave privada não deve estar na VPS.

Esta é uma captura otimista de AOF persistido, não snapshot transacional de
memória: operações ainda não persistidas podem faltar (appendfsync everysec),
carga concorrente/rewrite pode impedir a captura e o cabeçalho RDB não prova
validade integral. O limite é intencional e deve ser requalificado antes de dados
maiores. ACL pertence ao Secret K3s data/m5-redis-acl, não é exportada por este
coletor; recuperação combinada do estado K3s e dados Redis é necessária.
Nenhum segredo ou conteúdo dos arquivos é exibido.

Antes de integrar no ciclo recorrente: qualificar captura real em janela sem
migração, transporte R2 condicional, GET independente e restore isolado com
Redis por digest e ACL de laboratório; verificar contagens e isolamento.
Não usar este coletor para alegar RPO/RTO real sem série temporal e restore.
Não há mudança de workloads nem temporizadores nesta PR.
