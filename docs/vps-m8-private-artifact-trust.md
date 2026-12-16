# M8 — Confiança privada de artefatos (16/12/2026)

## Decisão

Os três repositórios são privados (readback gh repo view). O endpoint GitHub attestation retornou 404 anteriormente; a API user não informou o plano. Conforme https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations, GitHub Free/Pro/Team disponibilizam attestations apenas em repositórios públicos; privados exigem Enterprise Cloud. Não atribuir definitivamente o erro ao plano: os publishers atuais geram SBOM/provenance BuildKit, não GitHub artifact attestations.

Sigstore público usa log de transparência publicamente consultável (https://docs.sigstore.dev/about/threat-model/); não divulgar nomes/identidades de projetos privados sem autorização. Cosign com chave autogerenciada é alternativa padrão (https://docs.sigstore.dev/cosign/key_management/signing_with_self-managed_keys/); exige custódia, rotação e distribuição independente de confiança. Não contratar plano, tornar repositórios públicos, criar chaves permanentes no workspace ou desabilitar verificação de transparência em fluxo keyless.

## Gate implementado

scripts/verify-vps-m8-artifact-trust.py verifica declaração in-toto v1 de release privada com assinatura Ed25519 destacada usando OpenSSL. É um gate de aprovação por signatário confiável, não uma assinatura nativa Cosign, nem prova automática de identidade do builder ou de nível SLSA.

A política externa fornece repositório, commit exato, workflow, digest do índice e fingerprint SHA256 do SPKI DER de chave pública Ed25519. Esses valores não podem vir do bundle candidato. O statement assinado vincula índice, manifesto linux/amd64, attestation manifest, SBOM SPDX e proveniência SLSA v1. Os bytes OCI originais devem ser preservados; não reformatar JSON para verificar digest. O gate confirma assinatura, hashes, relações de descritores, plataforma, sujeitos e tipos de predicates. Não aceita duplicatas JSON, chave não confiável, manifesto/tipo/sujeito divergente. Não valida automaticamente a semântica completa do conteúdo SPDX/SLSA ou a identidade real do processo que gerou os dados.

Exemplo de invocação, com caminhos e política explicitamente fornecidos pelo operador:
```sh
python3 scripts/verify-vps-m8-artifact-trust.py \
  --repository OWNER/REPO --source-sha EXPECTED_COMMIT_40_HEX \
  --workflow .github/workflows/release.yml \
  --index-sha EXPECTED_INDEX_64_HEX --signer-sha256 TRUSTED_SPKI_64_HEX \
  --statement release.json --signature release.sig --public-key trusted.pub \
  --index index.json --manifest manifest.json --attestation attestation.json \
  --sbom sbom.json --provenance provenance.json
```

15 testes com chaves descartáveis Ed25519 passaram no ambiente Linux local, sem segredos reais. Adicionados aos dois caminhos de CI scaffold. Não existe chave de produção gerada, assinatura de artefatos reais ou integração automática de promoção. O gate ainda não substitui o gate atual de migração.

## Condições antes de ativação

- Designar autoridade de assinatura independente do publisher e material de confiança controlado fora do bundle, com custódia e recuperação verificáveis; nunca usar chave do teste em produção.
- Qualificar a identidade e isolamento do builder e o vínculo entre run aprovado, commit, workflow, índice e evidências; a autoridade não deve assinar apenas porque recebeu uma declaração do publisher.
- Preferir assinatura OCI/attestation padronizada Cosign com chave protegida por autoridade existente, se disponível e compatível com a privacidade/orçamento. Validar chave, rotação, revogação e ausência de vazamento para log público. Não afirmar que assinatura de aprovação equivale a assinatura do builder.
- Exigir verificação em cada promoção, incluindo rejeição de manifesto não autorizado e rollback apenas a digest ainda qualificado; ausência de material confiável deve bloquear promoção.
- Verificar artefatos reais, SBOM e proveniência em bytes originais, sem publicar informações de projetos privados.

M8 continua aberta. Não houve alteração de custos, secrets, quotas, tráfego ou workloads VPS.
