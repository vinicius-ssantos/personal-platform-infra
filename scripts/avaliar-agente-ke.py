#!/usr/bin/env python3
"""Compara o Claude Code com e sem a ferramenta KE, no PC do operador. Consome a cota do Claude.
Uso: py avaliar-agente-ke.py <clone-do-infra> <mcp-ke.py>   (KE_SSH_DESTINO e KE_SSH_CHAVE no ambiente)
Perguntas e gabarito foram fixados antes da primeira execução; não ajuste depois de ver o resultado."""
import json, os, re, shutil, subprocess, sys, tempfile, time

CASOS = [
    ("Como é feito o backup do Redis da plataforma? O serviço precisa parar?", [r"AOF", r"não|sem parar"]),
    ("A cada quanto tempo o ponto de backup externo é renovado?", [r"12 ?(h|horas)"]),
    ("Qual o limite de memória do contêiner ke do Engineering Knowledge Engine no cluster?", [r"768"]),
    ("Quantos arquivos e quantos trechos uma indexação do Engineering Knowledge Engine aceita?", [r"\b100\b", r"\b512\b"]),
    ("Que status HTTP o Engineering Knowledge Engine devolve para uma concessão revogada?", [r"\b403\b"]),
    ("A sequência completa de reconstrução da VPS já foi executada num host limpo?", [r"nunca|não"]),
]


def rodar(clone, pergunta, mcp):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump({"mcpServers": {"ke": {"command": sys.executable, "args": [mcp]}} if mcp else {}}, f)
    ferramentas = "Read,Grep,Glob" + (",mcp__ke__consultar_plataforma" if mcp else "")
    pedido = f"Responda em português, em no máximo 3 frases. Se não souber, diga que não sabe. Pergunta: {pergunta}"
    comando = [shutil.which("claude"), "-p", "--model", "sonnet", "--output-format", "stream-json", "--verbose",
               "--strict-mcp-config", "--mcp-config", f.name, "--allowedTools", ferramentas,
               "--disallowedTools", "Bash,PowerShell,Edit,Write,WebFetch,WebSearch,Task,Agent"]
    inicio = time.time()
    r = subprocess.run(comando, input=pedido.encode(), capture_output=True, cwd=clone, timeout=600)
    os.unlink(f.name)
    usadas, fim = [], {}
    for linha in r.stdout.decode("utf-8", "replace").splitlines():
        try:
            e = json.loads(linha)
        except ValueError:
            continue
        if e.get("type") == "assistant":
            usadas += [b["name"] for b in e["message"]["content"] if b.get("type") == "tool_use"]
        elif e.get("type") == "result":
            fim = e
    if not fim or fim.get("is_error"):
        sys.exit("execução falhou: " + (fim.get("result") or r.stderr.decode("utf-8", "replace"))[-400:])
    uso = fim.get("usage", {})
    tokens = sum(uso.get(k, 0) for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return fim.get("result", ""), usadas, tokens, time.time() - inicio


def main():
    clone, mcp = sys.argv[1], os.path.abspath(sys.argv[2])
    total = {}
    for i, (pergunta, fatos) in enumerate(CASOS, 1):
        for nome, servidor in (("sem", None), ("com", mcp)):
            texto, usadas, tokens, seg = rodar(clone, pergunta, servidor)
            certo = all(re.search(f, texto, re.I) for f in fatos)
            t = total.setdefault(nome, [0, 0, 0.0, 0])
            t[0] += certo; t[1] += tokens; t[2] += seg; t[3] += len(usadas)
            usou_ke = sum(u.startswith("mcp__ke__") for u in usadas)
            print(f"{i} {nome} certo={int(certo)} ferramentas={len(usadas)} ke={usou_ke} tokens={tokens} "
                  f"seg={seg:.0f} | {' '.join(texto.split())[:200]}", flush=True)
    for nome, (certos, tokens, seg, chamadas) in total.items():
        print(f"TOTAL {nome}: certos={certos}/{len(CASOS)} ferramentas={chamadas} tokens={tokens} seg={seg:.0f}")


main()
