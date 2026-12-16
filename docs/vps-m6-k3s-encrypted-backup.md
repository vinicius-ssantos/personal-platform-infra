# M6 — Captura K3s SQLite e transporte externo (preparação operacional)

## Evidência anterior, integrada

PR #370, squash 56d62d3209d83c27e080cd8b42d48c146f1b631f. Runs GitHub Actions 49830529429, 49831369994 e 49831842456: dois checks obrigatórios aprovados. Em runner descartável, digest K3s v1.36.1, 1,5 CPU/2 GiB por servidor, sequencial: origem Ready, ConfigMap e Secret sintéticos, ciphertext no Kine, arquivo GPG restaurado em volume novo, recuperação dos dois objetos, ciphertext no Kine restaurado, limpeza. Primeiro run corrigido registrou ~20s. Não é RTO da VPS, nem recuperação de volumes PostgreSQL/Redis, nem prova de custódia durável.

## Coletor proposto

`scripts/vps-m6-k3s-backup.py` é um CLI Linux explícito, root e hostname srv2278915, versão e nó único esperados, serviço ativo. Não executa restore, agendamento, alteração de K3s, rotação ou criação de credenciais. Captura SQLite pelo backup API somente leitura (limite 48 MiB, prazo de snapshot 90s) e valida integridade e Kine não vazio. Captura o token de servidor, config.yaml, registries.yaml, drop-ins YAML, unidade systemd, env e drop-ins da unidade, somente nos caminhos allowlisted. Exige unidade padrão; recusa flags de configuração/datastore não qualificadas, symlink que sai da raiz, mudança de token/config durante a captura, tamanho excedido e etcd. Não é um inventário universal: confirmar a unidade e configuração efetivas, arquivos externos referenciados, volumes e recursos adicionais antes de homologar. Nunca captura kubeconfig administrativo como arquivo.

Manifesto interno com SHA-256 e tamanho de cada membro, versão e instante UTC. O snapshot SQLite temporário permanece apenas no VPS em diretório privado 0700; a limpeza remove o temporário, não promete apagamento físico em SSD. O arquivo tar em claro é mantido em memória limitada (64 MiB) e cifrado para fingerprint GPG completo, sem chave privada no escritor. O processo GPG não recebe variáveis de credenciais R2. Nenhum token/config/conteúdo é impresso. O binário GPG deve ser o instalado e qualificado em /usr/bin/gpg. Chave de recuperação separada da conta R2 e do VPS; verificar fingerprint e testar recovery com a custódia independente antes de enviar dados reais. O CLI não pode comprovar a custódia por si.

Publicação local por arquivo exclusivo 0600, fsync e hardlink sem sobrescrita. Um diretório exclusivo do escritor, proprietário root, modo 0700, no filesystem Linux local; keyring público fora dele. Limite local 512 MiB, falha sem remover pontos existentes. Lock cooperativo POSIX da PR #363 mantém captura, inventário, PUT e GET em uma execução serializada. Não é distribuído. Sem scheduler ou limpeza automática; definir política local após qualificação, não remover arquivo sem verificar cópia externa e retenção.

Upload opcional somente para conta/bucket dedicados existentes, prefixo vps-m6/recovery/k3s/, nome único e PutObject If-None-Match: *, sem multipart ou delete. Verifica ContentLength, SHA-256 dos bytes baixados e metadata. Limite de inventário total 8 GB decimal e até 10 páginas, sem garantia de teto financeiro agregado. Captura local permanece cifrada se upload/readback falhar. Não repetir PUT cegamente; investigar objeto existente e hash. Dependências boto3/botocore devem ser fixadas e qualificadas com suporte ao cabeçalho condicional antes de instalar no VPS. Testes S3 nesta change usam fake, não comprovam comportamento real do novo CLI no R2.

## Sequência de homologação (não executada)

1. Recuperar SSH privado e verificar host, K3s, unidade e configuração efetivas; confirmar tamanho/folga, ausência de alteração concorrente e dependências externas.
2. Qualificar chave pública e custódia independente, provisionar credencial R2 restrita via meio seguro, sem valor em Git ou stdout. Usar um único escritor. Verificar lock, lifecycle e orçamento do bucket.
3. Executar captura local explícita, sem upload; recuperar o arquivo cifrado e restaurar em K3s isolado com token e configuração equivalentes. Nunca extrair ou restaurar diretamente sobre o host original; verificar manifesto, nomes e hashes antes de extrair. Não migrar dados de aplicações.
4. Exercitar upload condicional, falha, recuperação e leitura real do R2 com fixture sintética do mesmo contrato. Só depois promover a captura real cifrada, recuperar externamente e validar restore isolado. Não considerar digest de ciphertext como prova de recuperabilidade.
5. Implementar timer, retenção local, alerta externo de falha e ausência de backup; medir série temporal de RPO (24h) e RTO real (4h). PostgreSQL, Redis, configuração IaC e recuperação de nó completo têm critérios próprios. M6 permanece aberta.

Referências oficiais:
- https://docs.k3s.io/datastore/backup-restore — SQLite e token de servidor.
- https://docs.k3s.io/cli/token — token usado no bootstrap criptografado.
- https://developers.cloudflare.com/r2/api/s3/conditional-operations/ — PutObject condicional.
- https://developers.cloudflare.com/r2/buckets/bucket-locks/ — proteção de objetos.
