#!/usr/bin/env python3
"""Mede se o fato esperado aparece nos primeiros trechos. Roda na VPS com sudo.
Uso: sudo python3 avaliar-vps-ke.py <gabarito> <consultar-vps-ke.sh> <repositorio>...
Cada linha do gabarito: expressão regular do fato, '|' e a pergunta (depois do último '|')."""
import pathlib,re,subprocess,sys,tempfile
gabarito,consultar,*repos=sys.argv[1:]
# A consulta normal corta o trecho em 600 caracteres; a medição precisa do trecho inteiro.
inteiro=tempfile.NamedTemporaryFile("w",suffix=".sh",delete=False)
inteiro.write(pathlib.Path(consultar).read_text().replace("[:600]","")); inteiro.close()
linhas=[l.rsplit("|",1) for l in pathlib.Path(gabarito).read_text().splitlines() if l.strip()]
for repo in repos:
    posicoes=[]
    print("##",repo)
    for fato,pergunta in linhas:
        saida=subprocess.run(["bash",inteiro.name,repo],input=pergunta,capture_output=True,text=True,check=True).stdout
        trechos=saida.split("\n== ")[1:]
        pos=next((i for i,t in enumerate(trechos,1) if re.search(fato,t.split("\n",1)[1],re.I)),0)
        posicoes.append(pos)
        print(f"{pos or '-'} | {pergunta} | 1o: {trechos[0].split(chr(10))[0] if trechos else '?'}")
    n=len(linhas)
    print("fato no 1o: %d/%d; nos 3 primeiros: %d/%d; nos 5: %d/%d"%(
        sum(p==1 for p in posicoes),n,sum(0<p<=3 for p in posicoes),n,sum(p>0 for p in posicoes),n))
pathlib.Path(inteiro.name).unlink()
