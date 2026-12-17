# M8 — Confiança privada de artefatos (16/12/2026)

## Decisão

Os três repositórios são privados (readback gh repo view). O endpoint GitHub attestation retornou 404 anteriormente; a API user não informou o plano. Conforme https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations, GitHub Free/Pro/Team disponibilizam attestations apenas em repositórios públicos; privados exigem Enterprise Cloud. Não atribuir definitivamente o erro ao plano: os publishers atuais geram SBOM/provenance BuildKit, não GitHub artifact attestations.

Sigstore público usa log de transparência publicamente consultável (https://docs.sigstore.dev/about/threat-model/); não divulgar nomes/identidades de projetos privados sem autorização. Cosign com chave autogerenciada é alternativa padrão (https://docs.sigstore.dev/cosign/key_management/signing_with_self-managed_keys/); exige custódia, rotação e distribuição independente de confiança. Não contratar plano, tornar repositórios públicos, exportar material privado para o workspace ou desabilitar verificação de transparência em fluxo keyless.

## Gate implementado

scripts/verify-vps-m8-artifact-trust.py verifica declaração in-toto v1 de release privada com assinatura destacada Ed25519 ou ECDSA P-256 usando OpenSSL. O algoritmo, chave pública e coordenadas esperadas são política externa; nunca derivá-los do bundle candidato. É aprovação de release por signatário confiável, não assinatura nativa Cosign nem prova automática da identidade do builder ou do nível SLSA.

A política externa fornece algoritmo do signer, repositório, commit exato, workflow, digest do índice e fingerprint SHA256 do SPKI DER da chave pública. Esses valores não podem vir do bundle candidato. O statement assinado vincula índice, manifesto linux/amd64, attestation manifest, SBOM SPDX e proveniência SLSA v1. Os bytes OCI originais devem ser preservados; não reformatar JSON para verificar digest. O gate confirma assinatura, hashes, relações de descritores, plataforma, sujeitos e tipos de predicates. Não aceita duplicatas JSON, chave não confiável, manifesto/tipo/sujeito divergente. Não valida automaticamente a semântica completa do conteúdo SPDX/SLSA ou a identidade real do processo que gerou os dados.

Exemplo de invocação, com caminhos e política explicitamente fornecidos pelo operador:
```sh
python3 scripts/verify-vps-m8-artifact-trust.py \
  --repository OWNER/REPO --source-sha EXPECTED_COMMIT_40_HEX \
  --workflow .github/workflows/release.yml \
  --signer-algorithm ecdsa-p256 \
  --index-sha EXPECTED_INDEX_64_HEX --signer-sha256 TRUSTED_SPKI_64_HEX \
  --statement release.json --signature release.sig --public-key trusted.pub \
  --index index.json --manifest manifest.json --attestation attestation.json \
  --sbom sbom.json --provenance provenance.json
```

17 testes com chaves descartáveis Ed25519/ECDSA P-256 passaram localmente, sem usar a chave de produção. A chave operacional M8 foi criada no certificado `CurrentUser\My` do Windows como ECDSA P-256 não exportável. Thumbprint: `514a83a173cedc89eb88c05ee969e1f69f646590`; fingerprint SPKI SHA256: `72b7fab0af2252c88f1719640e088014aa58a554e8c69df20d882a4671005f0e`; expiração: `2028-12-17`. A chave pública versionada está em `security/m8-offline-signer.pem`. O arquivo local `%LOCALAPPDATA%\PlatformVpsOperations\m8-signing\.env` contém somente store, thumbprint, algoritmo e fingerprint; chave privada não exportada nem guardada em `.env`/Git.

O helper `scripts/sign-vps-m8-release.ps1` exige thumbprint, fingerprint confiável e SHA256 exato do statement confirmado pelo operador antes de assinar. A revisão automática desta sessão bloqueou a execução do helper com a chave privada, então a ligação Windows CNG → assinatura ainda não foi qualificada nesta sessão. Nenhum statement real foi assinado; não tratar o signer como aprovado para promoção até essa prova passar.

## Pacotes unsigned preparados (17/12/2026)

O helper `scripts/prepare-vps-m8-release-statements.py` coleta os bytes OCI pelo Docker CLI autenticado, sem ler credenciais diretamente. Ele confere SHA256 do índice, manifesto `linux/amd64`, manifesto de attestation, SBOM SPDX e proveniência SLSA contra os descritores do registry; em seguida monta um statement in-toto vinculado ao repositório, commit de origem e workflow de publicação. A execução concluiu para os três artefatos. Os bundles foram gravados fora do Git em `%LOCALAPPDATA%\PlatformVpsOperations\m8-signing\evidence\<artefato>\` e incluem `SIGNING-INSTRUCTIONS.txt` com o comando específico de assinatura e o hash para conferência visual.

| Artefato | Commit | Workflow | SHA256 exato de `statement.json` |
|---|---|---|---|
| Gateway | `bbb73af9be60e3ccb82953aae1de325fbe0a51d3` | `.github/workflows/release.yml` | `66ebd3204785c4e47e104b19ca7c877b2d11e655ef608875d8abd09aa95aadd8` |
| GitHub MCP | `72dbc348c57efeaa56117cbd4f2dca5817c915e3` | `.github/workflows/release.yml` | `e99fd1638bf48af76533e6ac42177f2e84d57357e25c9023e2490b456cc8b52e` |
| Repo Research | `1747f54d3b455788af596c9a02f425af37f12c38` | `.github/workflows/publish-ghcr.yml` | `777f144edb262fdd0c3e8cd2639641d360eaaa4c3c08215fbd9bd7a3644c9e18` |

Os três statements estão **unsigned**. A chave privada não foi usada, os bundles não foram commitados e os hashes precisam ser conferidos antes de o operador executar cada comando. Depois, o verificador `scripts/verify-vps-m8-artifact-trust.py` deve validar cada assinatura contra o bundle e o fingerprint público pinado; até isso acontecer, confiança de artefato continua bloqueando promoção.

Para assinar e verificar os três de uma vez, depois de revisar os arquivos e hashes, execute `pwsh -NoProfile -File "C:\Users\vinicius\Documents\workspace\personal-platform-infra-m8-execution-20261217\scripts\sign-vps-m8-prepared-releases.ps1"` numa sessão PowerShell do mesmo usuário Windows que contém o certificado. O script revalida os três hashes, pede a confirmação digitada `SIGN M8 RELEASES`, assina pelo Certificate Store sem exportar a chave e verifica cada assinatura contra os bytes OCI coletados. O comando foi preparado, mas ainda não executado nesta sessão.

## Condições antes de ativação

- Testar o helper com a chave do certificado local em declaração sintética e verificar a assinatura via OpenSSL; definir processo de rotação/revogação e recuperação antes do primeiro uso de produção.
- Qualificar a identidade e isolamento do builder e o vínculo entre run aprovado, commit, workflow, índice e evidências; a autoridade não deve assinar apenas porque recebeu uma declaração do publisher.
- Preferir assinatura OCI/attestation padronizada Cosign com chave protegida por autoridade existente, se disponível e compatível com a privacidade/orçamento. Validar chave, rotação, revogação e ausência de vazamento para log público. Não afirmar que assinatura de aprovação equivale a assinatura do builder.
- Exigir verificação em cada promoção, incluindo rejeição de manifesto não autorizado e rollback apenas a digest ainda qualificado; ausência de material confiável deve bloquear promoção.
- Verificar artefatos reais, SBOM e proveniência em bytes originais, sem publicar informações de projetos privados.

M8 continua aberta. Não houve alteração de custos, secrets, quotas, tráfego ou workloads VPS.
