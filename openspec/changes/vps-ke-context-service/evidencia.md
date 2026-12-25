# Evidência da implantação (25/12/2026)

- KE: commit `b745991`, imagem amd64 `sha256:a03b93e904d751dec58e3b9edcf7acba6bf9198c6177f7c5c6a1124a5ee27133` (scan sem CRITICAL corrigível no CI).
- Ollama 0.30.10; modelo com o digest exigido `ac6da0df…`. O 0.40.x reescreve o manifesto e foi descartado.
- Corpus: o próprio KE, 71 arquivos, 361 trechos. `docs/estrategia/ROADMAP-IMPLEMENTACAO.md` ficou fora (linha acima de 1400 caracteres).
- Geração `7517c5503385ad3600665ad1c70a171759a1684103593aa582cd5685f0b0df4d`; credencial expira em 24/01/2027.

| Controle | Resultado |
|---|---|
| Consulta lexical, vetorial e híbrida (mediana de 6, sequencial) | ~152, ~184 e ~209 ms; máximos 851, 2199 e 254 ms |
| Sem credencial, credencial falsa, outro commit | 403 |
| Saída para `1.1.1.1:443` e para a API do cluster | bloqueada |
| Service e Ingress no namespace | nenhum |
| Reinício do pod | volta pronto e responde |
| Memória do pod em repouso | 164 MiB (modelo descarregado) |

NOT_TESTED: carga, concorrência, restauração do banco `ke`, métricas no Prometheus, revogação em produção, uso por agente. A adoção do KE continua ADIAR.

## Uso
No PowerShell:

    $OutputEncoding=[Text.Encoding]::UTF8; "pergunta" | ssh -i "$HOME\.ssh\hostinger_platform_deploy" deploy@187.127.1.80 'sudo bash ke-deploy/scripts/consultar-vps-ke.sh'

Para reindexar outro commit ou renovar a credencial: `scripts/ingest-vps-ke.sh` (git bundle e manifesto).

## Segundo repositório (25/12/2026)

`personal-platform-infra` no commit `159d0c3`: 100 arquivos (`corpus-infra.json`), 298 trechos. Cada repositório tem a própria credencial; `consultar-vps-ke.sh <nome>` escolhe qual. Uma consulta em cada um respondeu `OK`. Ficaram fora dois documentos acima de 64 KiB, 52 arquivos por falta de espaço e todos os `.sh` e `.py`. Qualidade das respostas sobre o infra: NOT_TESTED.

## Piloto de fichas (25/12/2026)

Uma ficha por projeto (`docs/FICHA.md`, KE em `d4f0cf1`, infra em `026602c`), reunidas por `scripts/gerar-mapa-ke.sh` e indexadas como `mapa-piloto` (commit local `0cb0c2a`, 17 trechos; geração `7fdc6448…`). Os índices anteriores foram preservados. Medição com `scripts/avaliar-vps-ke.py` e `gabarito-piloto.txt`: o fato esperado em algum trecho.

| Índice | 1º trecho | 3 primeiros | 5 primeiros |
|---|---|---|---|
| `personal-platform-infra` (298 trechos) | 4/10 | 8/10 | 8/10 |
| `mapa-piloto` (17 trechos) | 9/10 | 10/10 | 10/10 |

Limitações: quem escreveu as fichas conhecia as perguntas; com 17 trechos, os 5 primeiros cobrem quase um terço do índice. Perguntas do próprio operador: NOT_TESTED.
