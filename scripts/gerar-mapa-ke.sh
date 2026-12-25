#!/usr/bin/env bash
# Junta as fichas (docs/FICHA.md) de vários repositórios públicos num repositório git local, pronto para o KE.
# Uso: bash gerar-mapa-ke.sh <destino-novo> <dono/repo@commit>...
# Saída em <destino>: mapa.bundle, manifest.json e commit.txt. Nada é publicado; não edite o resultado à mão.
set -euo pipefail
[ $# -ge 2 ] || { sed -n 3p "$0"; exit 2; }
dest=$1; shift
mkdir "$dest"; git init -q -b main "$dest/repo"
for ref in "$@"; do
  repo=${ref%@*} commit=${ref#*@}
  curl -sSfL -o "$dest/ficha.md" "https://raw.githubusercontent.com/$repo/$commit/docs/FICHA.md"
  python3 -I - "$dest" "$repo" "$commit" <<'PY'
import os,re,sys,unicodedata
dest,repo,commit=sys.argv[1:]
nome=repo.split("/")[1]
os.makedirs(f"{dest}/repo/fichas/{nome}")
for i,bloco in enumerate(re.split(r"(?m)^## ",open(f"{dest}/ficha.md",encoding="utf-8").read())[1:]):
    titulo,corpo=bloco.split("\n",1)
    ascii_=unicodedata.normalize("NFKD",titulo).encode("ascii","ignore").decode().lower()
    slug=re.sub(r"[^a-z]+","-",ascii_).strip("-")
    # Um arquivo por trecho do índice: seção grande vira partes, todas com o projeto e o título.
    cabeca,rodape=f"# {nome}: {titulo}\n\n",f"\nOrigem: {repo}@{commit[:7]}\n"
    cabe=1400-len(cabeca)-len(rodape)
    partes=[""]
    for linha in corpo.strip().splitlines(keepends=True):
        if len(linha)>cabe: sys.exit(f"linha longa demais em {repo}, seção '{titulo}'; quebre em linhas menores")
        if partes[-1] and len(partes[-1])+len(linha)>cabe: partes.append("")
        partes[-1]+=linha
    for n,parte in enumerate(partes,1):
        sufixo=f"-{n}" if len(partes)>1 else ""
        with open(f"{dest}/repo/fichas/{nome}/{i+1:02d}-{slug}{sufixo}.md","w",encoding="utf-8") as f:
            f.write(cabeca+parte.rstrip()+rodape)
PY
done
export GIT_AUTHOR_NAME=mapa GIT_AUTHOR_EMAIL=mapa@localhost GIT_COMMITTER_NAME=mapa GIT_COMMITTER_EMAIL=mapa@localhost
export GIT_AUTHOR_DATE="2000-01-01T00:00:00Z" GIT_COMMITTER_DATE="2000-01-01T00:00:00Z"
git -C "$dest/repo" add -A; git -C "$dest/repo" -c commit.gpgsign=false commit -qm "mapa gerado"
git -C "$dest/repo" rev-parse HEAD >"$dest/commit.txt"
git -C "$dest/repo" bundle create ../mapa.bundle HEAD main >/dev/null 2>&1
python3 -I - "$dest" <<'PY'
import json,subprocess,sys
d=sys.argv[1]
paths=subprocess.check_output(["git","-C",d+"/repo","ls-files"],text=True).split()
if len(paths)>100: sys.exit(f"{len(paths)} arquivos; o KE aceita 100 por índice")
json.dump({"repository":"vinicius-ssantos/mapa-piloto","commitSha":open(d+"/commit.txt").read().strip(),"paths":paths},
          open(d+"/manifest.json","w"),separators=(",",":"))
PY
rm "$dest/ficha.md"
