import json, os, pathlib, subprocess, sys, tempfile, unittest

SERVIDOR = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "mcp-ke.py"


def conversar(pedidos, env):
    entrada = "".join(json.dumps(p) + "\n" for p in pedidos).encode()
    r = subprocess.run([sys.executable, str(SERVIDOR)], input=entrada, capture_output=True, env=env, timeout=30, check=True)
    return [json.loads(l) for l in r.stdout.splitlines()]


def chamada(i, **argumentos):
    return {"jsonrpc": "2.0", "id": i, "method": "tools/call",
            "params": {"name": "consultar_plataforma", "arguments": argumentos}}


class McpKeTest(unittest.TestCase):
    def test_protocolo_e_consulta(self):
        with tempfile.TemporaryDirectory() as d:
            falso = pathlib.Path(d, "ssh")
            falso.write_text('#!/bin/sh\nfor a; do ultimo=$a; done\necho "remoto: $ultimo"\ncat\n')
            falso.chmod(0o755)
            env = {**os.environ, "KE_SSH": str(falso), "KE_SSH_DESTINO": "u@exemplo"}
            r = conversar([
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                chamada(3, pergunta="como é o backup?"),
                chamada(4, pergunta="x", indice="mapa-piloto; reboot"),
            ], env)
        self.assertEqual([x["id"] for x in r], [1, 2, 3, 4])
        self.assertEqual(r[1]["result"]["tools"][0]["name"], "consultar_plataforma")
        texto = r[2]["result"]["content"][0]["text"]
        self.assertIn("consultar-vps-ke.sh mapa-piloto", texto)
        self.assertIn("como é o backup?", texto)
        self.assertTrue(r[3]["result"]["isError"])

    def test_sem_destino(self):
        env = {k: v for k, v in os.environ.items() if k != "KE_SSH_DESTINO"}
        r = conversar([chamada(1, pergunta="x")], env)
        self.assertTrue(r[0]["result"]["isError"])


if __name__ == "__main__":
    unittest.main()
