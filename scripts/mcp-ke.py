#!/usr/bin/env python3
"""Servidor MCP local (stdio) que consulta o KE na VPS por SSH. Somente leitura; nada é exposto na rede.

Variáveis: KE_SSH_DESTINO (usuario@host, obrigatória) e KE_SSH_CHAVE (caminho da chave, opcional).
Registro no Claude Code: claude mcp add ke --env KE_SSH_DESTINO=usuario@host -- python3 scripts/mcp-ke.py (no Windows: py).
"""
import json
import os
import subprocess
import sys

# Lista fechada: o nome do índice entra na linha de comando remota.
INDICES = ["mapa-piloto", "engineering-knowledge-engine", "personal-platform-infra"]
FERRAMENTA = {
    "name": "consultar_plataforma",
    "description": (
        "Busca trechos sobre a plataforma pessoal. Use o índice mapa-piloto (fichas dos projetos) primeiro "
        "e os outros para detalhe. Devolve trechos com arquivo e linhas, não uma resposta pronta."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "pergunta": {"type": "string", "maxLength": 500},
            "indice": {"type": "string", "enum": INDICES, "default": INDICES[0]},
        },
        "required": ["pergunta"],
    },
}


def consultar(argumentos):
    pergunta = str(argumentos.get("pergunta", "")).strip()
    indice = argumentos.get("indice", INDICES[0])
    if not pergunta or len(pergunta) > 500:
        return "pergunta vazia ou longa demais", True
    if indice not in INDICES:
        return "índice desconhecido", True
    destino = os.environ.get("KE_SSH_DESTINO")
    if not destino:
        return "defina KE_SSH_DESTINO (usuario@host)", True
    comando = [os.environ.get("KE_SSH", "ssh"), "-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]
    if os.environ.get("KE_SSH_CHAVE"):
        comando += ["-i", os.environ["KE_SSH_CHAVE"], "-o", "IdentitiesOnly=yes"]
    comando += [destino, f"sudo bash ke-deploy/scripts/consultar-vps-ke.sh {indice}"]
    try:
        r = subprocess.run(comando, input=pergunta.encode(), capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as erro:
        return f"consulta falhou: {type(erro).__name__}", True
    if r.returncode:
        return "consulta falhou: " + r.stderr.decode("utf-8", "replace")[-300:], True
    return r.stdout.decode("utf-8", "replace"), False


def responder(pedido):
    metodo, params = pedido.get("method"), pedido.get("params") or {}
    if metodo == "initialize":
        return {"result": {"protocolVersion": params.get("protocolVersion", "2025-06-18"),
                           "capabilities": {"tools": {}}, "serverInfo": {"name": "ke", "version": "1"}}}
    if metodo == "ping":
        return {"result": {}}
    if metodo == "tools/list":
        return {"result": {"tools": [FERRAMENTA]}}
    if metodo == "tools/call" and params.get("name") == FERRAMENTA["name"]:
        texto, erro = consultar(params.get("arguments") or {})
        return {"result": {"content": [{"type": "text", "text": texto}], "isError": erro}}
    return {"error": {"code": -32601, "message": "método ou ferramenta desconhecida"}}


def main():
    for linha in sys.stdin.buffer:
        try:
            pedido = json.loads(linha)
        except ValueError:
            continue
        if not isinstance(pedido, dict) or "id" not in pedido:
            continue  # notificações não têm resposta
        saida = {"jsonrpc": "2.0", "id": pedido["id"], **responder(pedido)}
        sys.stdout.buffer.write(json.dumps(saida, ensure_ascii=False).encode() + b"\n")
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
