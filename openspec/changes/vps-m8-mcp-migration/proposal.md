# VPS-M8 — Migração Gateway e MCPs em ondas

Issue coordenadora: https://github.com/vinicius-ssantos/platform-vps-operations/issues/10.

## Escopo
Preparar inventário, contratos, reconciliação de imagens, ordem de dependências, testes positivos/negativos, orçamento e rollback por serviço. Preservar o Gateway local como origem estável até qualificação do candidato VPS. Não combinar migração de infraestrutura com upgrade funcional.

## Restrições
A preparação offline pode avançar independentemente. Aplicação de workloads, credenciais reais, promoção e troca de tráfego dependem de M6 e M7 qualificadas, autorização técnica vigente, disponibilidade de recuperação e evidências verificáveis. Não aplicar o overlay VPS integral: ele contém ingressos e serviços fora do escopo da primeira onda. Não publicar novos endpoints, remover restrições de OAuth ou copiar segredos para Git. Não usar kubeconfig administrativo em CI.

## Aceite
Digests e revisão OCI conciliados por serviço, testes MCP/OAuth/E2E com isolamento e autorização negativa, orçamento agregado respeitado, migração de estado quando aplicável e rollback comprovado individualmente. Nenhum sucesso de readiness isolada equivale à homologação. Ver docs/vps-m8-mcp-migration.md.
