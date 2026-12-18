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

O helper `scripts/sign-vps-m8-release.ps1` exige thumbprint, fingerprint confiável e SHA256 exato do statement confirmado pelo operador antes de assinar. A execução pelo agente foi bloqueada pela revisão automática. O operador executou `scripts/sign-vps-m8-prepared-releases.ps1` localmente; as três assinaturas ECDSA P-256 foram verificadas novamente contra a chave pública pinada e os bytes OCI. Os arquivos de assinatura permanecem somente no diretório local de evidências, fora do Git.

## Statements assinados e verificados (17/12/2026)

O helper `scripts/prepare-vps-m8-release-statements.py` coleta os bytes OCI pelo Docker CLI autenticado, sem ler credenciais diretamente. Ele confere SHA256 do índice, manifesto `linux/amd64`, manifesto de attestation, SBOM SPDX e proveniência SLSA contra os descritores do registry; em seguida monta um statement in-toto vinculado ao repositório, commit de origem e workflow de publicação. A execução concluiu para os três artefatos. Os bundles foram gravados fora do Git em `%LOCALAPPDATA%\PlatformVpsOperations\m8-signing\evidence\<artefato>\` e incluem `SIGNING-INSTRUCTIONS.txt` com o comando específico de assinatura e o hash para conferência visual.

| Artefato | Commit | Workflow | SHA256 exato de `statement.json` |
|---|---|---|---|
| Gateway | `bbb73af9be60e3ccb82953aae1de325fbe0a51d3` | `.github/workflows/release.yml` | `66ebd3204785c4e47e104b19ca7c877b2d11e655ef608875d8abd09aa95aadd8` |
| GitHub MCP | `72dbc348c57efeaa56117cbd4f2dca5817c915e3` | `.github/workflows/release.yml` | `e99fd1638bf48af76533e6ac42177f2e84d57357e25c9023e2490b456cc8b52e` |
| Repo Research | `1747f54d3b455788af596c9a02f425af37f12c38` | `.github/workflows/publish-ghcr.yml` | `777f144edb262fdd0c3e8cd2639641d360eaaa4c3c08215fbd9bd7a3644c9e18` |

## Refresh do Gateway canário — 18/12/2026

O fix OAuth foi integrado em `central-mcp-gateway` pelo PR [#471](https://github.com/vinicius-ssantos/central-mcp-gateway/pull/471), commit `d438885724a301ca2741568fd9e28f894044eb85`. O primeiro release `v0.53.1` não foi promovido: Trivy 0.77.0 identificou três ocorrências HIGH de CVE-2026-124747 no BusyBox base. O PR [#472](https://github.com/vinicius-ssantos/central-mcp-gateway/pull/472) fixou `busybox=1.38.0-r13`; o release `v0.53.2` foi publicado pelo workflow oficial após CI e scan de segredos passarem.

| Campo | Valor |
|---|---|
| Commit-fonte do release | `ed8eaac07935ea024b1235729c3c8539568192ec` |
| Imagem | `ghcr.io/vinicius-ssantos/central-mcp-gateway:v0.53.2` |
| Índice OCI | `sha256:3bfa76131527951c1a7505f414d8a6e374e22412c65517e1613a5387138dc29b` |
| Manifest `linux/amd64` | `sha256:7ecd98f7cd6e92b26482a90338443e2e57cf919077baab92a40cb54577c2a3e1` |
| Statement in-toto | `84f529c802fb25be859c986b85ff1cd2fb81b69683a464f24dde6513db0de165` |
| Trivy 0.77.0, HIGH / CRITICAL | `0 / 0` |

O workflow validou a proveniência BuildKit/SLSA antes de avançar tags; a coleta OCI confirmou índice, manifesto, attestation, SBOM SPDX e proveniência. O statement foi preparado fora do repositório em `%LOCALAPPDATA%\PlatformVpsOperations\m8-signing\evidence\gateway-v0.53.2\`, mas **a assinatura ECDSA offline está pendente de revisão e execução pelo operador**. O helper aceita `--artifact gateway-v0.53.2` para não sobrescrever a evidência assinada de `gateway` v0.51.5. A imagem não deve ser promovida ao canário até o statement ser assinado e verificado.

Os três statements foram conferidos pelo operador e assinados localmente. Os hashes permanecem registrados na tabela; os bytes assinados e as assinaturas foram validados pelo verificador. A chave privada não foi exportada e os bundles não foram commitados. A assinatura aprova os artefatos e coordenadas declarados; não comprova de forma independente a honestidade do workflow/build nem a semântica completa do conteúdo SPDX/SLSA.

Para repetir a assinatura e verificação no Windows, execute `pwsh -NoProfile -File "C:\Users\vinicius\Documents\workspace\personal-platform-infra-m8-execution-20261217\scripts\sign-vps-m8-prepared-releases.ps1"` numa sessão PowerShell do mesmo usuário Windows que contém o certificado. O script revalida os três hashes, pede a confirmação digitada `SIGN M8 RELEASES`, assina pelo Certificate Store sem exportar a chave e verifica cada assinatura contra os bytes OCI coletados.

## Condições antes de ativação

- [x] Qualificar o fluxo Windows CNG → assinatura com três statements de release reais e validar cada um pelo verificador ECDSA P-256/OpenSSL.
- [ ] Definir processo de rotação/revogação e recuperação do signer antes de primeiro uso de produção.
- Qualificar a identidade e isolamento do builder e o vínculo entre run aprovado, commit, workflow, índice e evidências; a autoridade não deve assinar apenas porque recebeu uma declaração do publisher.
- Preferir assinatura OCI/attestation padronizada Cosign com chave protegida por autoridade existente, se disponível e compatível com a privacidade/orçamento. Validar chave, rotação, revogação e ausência de vazamento para log público. Não afirmar que assinatura de aprovação equivale a assinatura do builder.
- Exigir verificação em cada promoção, incluindo rejeição de manifesto não autorizado e rollback apenas a digest ainda qualificado; ausência de material confiável deve bloquear promoção.
- Verificar artefatos reais, SBOM e proveniência em bytes originais, sem publicar informações de projetos privados.

M8 continua aberta. Não houve alteração de custos, secrets, quotas, tráfego ou workloads VPS.
