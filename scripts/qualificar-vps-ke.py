#!/usr/bin/env python3
"""Qualifica revogação e carga do KE na VPS. Uso: sudo python3 qualificar-vps-ke.py
Revoga por instantes a concessão do mapa-piloto e restaura a original ao terminar."""
import base64, concurrent.futures, json, socket, subprocess, time, urllib.error, urllib.request

K = ["k3s", "kubectl", "-n", "knowledge"]


def kubectl(*a, entrada=None):
    return subprocess.run(K + list(a), input=entrada, capture_output=True, check=True).stdout


def segredo(nome):
    return json.loads(kubectl("get", "secret", nome, "-o", "json"))["data"]


def gravar_concessoes(dados):
    objeto = {"apiVersion": "v1", "kind": "Secret", "type": "Opaque",
              "metadata": {"name": "ke-grants", "namespace": "knowledge"},
              "data": {"grants.json": base64.b64encode(json.dumps(dados).encode()).decode()}}
    # replace não grava o conteúdo em anotação; o Secret entra por subPath, então reinicia.
    kubectl("replace", "-f", "-", entrada=json.dumps(objeto).encode())
    kubectl("rollout", "restart", "deploy/ke-context")
    kubectl("rollout", "status", "deploy/ke-context", "--timeout=180s")


class Tunel:
    def __enter__(self):
        s = socket.socket(); s.bind(("127.0.0.1", 0)); self.porta = s.getsockname()[1]; s.close()
        self.p = subprocess.Popen(K + ["port-forward", "deploy/ke-context", f"{self.porta}:18082"],
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.p.stdout.readline()
        return self

    def __exit__(self, *_):
        self.p.terminate()

    def consultar(self, concessao, token, pergunta="como e feito o backup?"):
        corpo = {"repositorio": concessao["repository"], "commitSha": concessao["commitSha"],
                 "geracao": concessao["generation"], "consulta": pergunta, "modo": "hibrida", "kRrf": 60, "limite": 5}
        pedido = urllib.request.Request(f"http://127.0.0.1:{self.porta}/api/v1/contexto", json.dumps(corpo).encode(),
                                        {"Content-Type": "application/json", "Authorization": "Bearer " + token})
        inicio = time.time()
        try:
            with urllib.request.urlopen(pedido, timeout=60) as r:
                r.read(); codigo = r.status
        except urllib.error.HTTPError as e:
            codigo = e.code
        except OSError:
            codigo = "erro"
        return codigo, (time.time() - inicio) * 1000


def main():
    originais = json.loads(base64.b64decode(segredo("ke-grants")["grants.json"]))
    tokens = {n: base64.b64decode(v).decode() for n, v in segredo("ke-token").items()}
    mapa = next(g for g in originais["grants"] if g["repository"].endswith("/mapa-piloto"))
    infra = next(g for g in originais["grants"] if g["repository"].endswith("/personal-platform-infra"))
    t_mapa, t_infra = tokens["mapa-piloto"], tokens["personal-platform-infra"]

    print("## revogação")
    with Tunel() as t:
        print("antes: mapa", t.consultar(mapa, t_mapa)[0])
    revogadas = {**originais, "grants": [{**g, "revoked": True} if g is mapa else g for g in originais["grants"]]}
    try:
        gravar_concessoes(revogadas)
        with Tunel() as t:
            print("revogado: mapa", t.consultar(mapa, t_mapa)[0], "| outro índice", t.consultar(infra, t_infra)[0])
    finally:
        gravar_concessoes(originais)
    with Tunel() as t:
        print("restaurado: mapa", t.consultar(mapa, t_mapa)[0])

    print("## carga (60 consultas por nível)")
    with Tunel() as t:
        for paralelas in (1, 4, 8):
            inicio = time.time()
            with concurrent.futures.ThreadPoolExecutor(paralelas) as pool:
                rs = list(pool.map(lambda i: t.consultar(infra, t_infra, f"como e feito o backup numero {i}?"), range(60)))
            ms = sorted(m for _, m in rs)
            codigos = {c: sum(x == c for x, _ in rs) for c in {c for c, _ in rs}}
            print(f"paralelas={paralelas} codigos={codigos} mediana={ms[30]:.0f}ms p95={ms[56]:.0f}ms "
                  f"max={ms[-1]:.0f}ms total={time.time()-inicio:.1f}s")
    pod = json.loads(kubectl("get", "pod", "-l", "app=ke-context", "-o", "json"))["items"][0]
    print("reinícios:", [c["restartCount"] for c in pod["status"]["containerStatuses"]])


main()
