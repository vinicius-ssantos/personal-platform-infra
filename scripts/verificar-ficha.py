#!/usr/bin/env python3
"""Verifica se a ficha do projeto segue o template. Uso: python3 verificar-ficha.py docs/FICHA.md
Roda a partir da raiz do repositório. Não detecta informação desatualizada."""
import pathlib,re,sys
OBRIGATORIAS=["O que é","Onde roda","Dependências","Implantação e versões","Backup",
              "Acesso e segurança","Limites e recursos","Quando falha"]

def verificar(texto,raiz=pathlib.Path(".")):
    erros=[]
    if not texto.startswith("# "): erros.append("a ficha deve começar com '# <projeto>'")
    secoes={}
    for bloco in re.split(r"(?m)^## ",texto)[1:]:
        titulo,_,corpo=bloco.partition("\n")
        if titulo in secoes: erros.append(f"seção repetida: {titulo}")
        secoes[titulo]=corpo.strip()
    erros+=[f"falta a seção '{t}'" for t in OBRIGATORIAS if t not in secoes]
    if len(secoes)>20: erros.append("mais de 20 seções")
    for titulo,corpo in secoes.items():
        if len(corpo)>3000: erros.append(f"{titulo}: mais de 3000 caracteres")
        fontes=[l for l in corpo.splitlines() if l.startswith("Fontes:")]
        caminhos=re.findall(r"`([^`]+)`",fontes[0]) if len(fontes)==1 else []
        if not caminhos: erros.append(f"{titulo}: precisa de uma linha 'Fontes:' com caminhos entre crases")
        for c in caminhos:
            p=(raiz/c).resolve()
            if not p.is_relative_to(raiz.resolve()) or not p.exists(): erros.append(f"{titulo}: fonte inexistente: {c}")
    for n,linha in enumerate(texto.splitlines(),1):
        if len(linha)>1000: erros.append(f"linha {n}: mais de 1000 caracteres")
        # O mapa reúne várias fichas; endereço de máquina não entra nele.
        if re.search(r"(?<!\d)(?<!\d\.)(\d{1,3}\.){3}\d{1,3}(?!\.?\d)",linha): erros.append(f"linha {n}: endereço IP")
    return erros

if __name__=="__main__":
    erros=verificar(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
    for e in erros: print("ERRO:",e,file=sys.stderr)
    print("ficha reprovada" if erros else "ficha OK")
    sys.exit(1 if erros else 0)
