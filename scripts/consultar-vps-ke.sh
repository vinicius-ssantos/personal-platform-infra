#!/usr/bin/env bash
# Lê uma pergunta do stdin e consulta o KE na VPS. A credencial não sai da máquina.
# Uso: echo 'pergunta' | sudo bash consultar-vps-ke.sh [repositorio]   (padrão: engineering-knowledge-engine)
exec python3 -c '
import base64,json,socket,subprocess,sys,time,urllib.request
q=sys.stdin.buffer.read().decode("utf-8-sig","replace").strip()
if not q: sys.exit("pergunta vazia")
k=["k3s","kubectl","-n","knowledge"]
def secret(n,c): return base64.b64decode(subprocess.check_output(k+["get","secret",n,"-o","jsonpath={.data.%s}"%c.replace(".","\\.")])).decode()
nome=sys.argv[1] if len(sys.argv)>1 else "engineering-knowledge-engine"
gs={x["repository"].split("/")[1]:x for x in json.loads(secret("ke-grants","grants.json"))["grants"]}
if nome not in gs: sys.exit("repositorio nao indexado; disponiveis: "+", ".join(sorted(gs)))
g=gs[nome]
try: token=secret("ke-token",nome)
except Exception: token=""
if not token: token=secret("ke-token","token")
s=socket.socket(); s.bind(("127.0.0.1",0)); port=s.getsockname()[1]; s.close()
pf=subprocess.Popen(k+["port-forward","deploy/ke-context","%d:18082"%port],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
try:
    pf.stdout.readline()
    body=json.dumps({"repositorio":g["repository"],"commitSha":g["commitSha"],"geracao":g["generation"],"consulta":q,"modo":"hibrida","kRrf":60,"limite":5}).encode()
    t=time.time()
    with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%d/api/v1/contexto"%port,body,{"Content-Type":"application/json","Authorization":"Bearer "+token}),timeout=30) as r: d=json.load(r)
    print("status=%s commit=%s %dms expira=%s"%(d.get("status"),g["commitSha"][:7],(time.time()-t)*1000,g["expiresAt"]))
    for c in d.get("chunks",[]):
        print("\n== %s:%s-%s"%(c.get("caminho"),c.get("linhaInicio"),c.get("linhaFim")))
        print(str(c.get("conteudo",""))[:600])
finally: pf.terminate()
' "$@"
