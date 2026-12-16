# Tarefas VPS-M8

- [x] Identificar dependências do Gateway ativo e contratos declarados de infraestrutura.
- [x] Identificar conflito entre overlay legado e baseline de segurança/entrega M4/M7.
- [x] Definir sequência provisória de ondas, critérios de aceite e rollback.
- [x] Reconciliar digests do Gateway, GitHub e Repo Research em execução com GHCR e arquitetura local.
- [ ] Reconciliar revisões OCI, proveniência, scans, CI upstream e demais ondas.
- [x] Construir prévia inerte seletiva e executar 12 controles offline positivos/negativos.
- [ ] Qualificar overlay executável seletivo, egress, UID, quota, identidades e políticas negativas de runtime.
- [x] Implementar harness de contratos MCP/OAuth com fixtures, 15/15 testes locais, sem tokens reais nos artefatos.
- [x] Registrar triagem de segurança e delegar bloqueios upstream (#463, #489, #13).
- [ ] Qualificar metadados e fluxo OAuth real, incluindo cliente público, PKCE, refresh e revogação; provar leitura autorizada GitHub sem ampliar allowlist.
- [ ] Confirmar estratégia de continuidade de sessões, emissor, chaves e clientes OAuth; validar compatibilidade de estado em ambiente isolado.
- [ ] Qualificar M6/M7, orçamento e canal de acesso de recuperação antes de promover workloads.
- [ ] Homologar GitHub e Repo Research privados; testar chamadas autorizadas e negações.
- [ ] Homologar Gateway candidato com upstreams reais autorizados, sem alterar a rota atual.
- [ ] Homologar workspace/sandbox por canal privado, sem Docker socket ou acesso indiscriminado ao host.
- [ ] Ensaiar troca e retorno de rota, verificar clientes OAuth e catálogo, registrar evidência sanitizada.
- [ ] Reconciliar upstreams desabilitados, excluir ou qualificar separadamente; fechar M8 somente após aceite integral.
