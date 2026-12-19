"""Read-only MCP initialize/tools-list probe using in-Pod Gateway credentials.

Run by piping this file to `kubectl exec -i deploy/m8-gateway-canary -- python -`.
Only HTTP status, JSON-RPC error codes, and tool counts are printed; bearer values
and response payload text are never emitted.
"""
import json
import os
import sys
import urllib.error
import urllib.request

VERSION = "2024-11-05"
TARGETS = (
    ("github", "http://github-unified-mcp.mcp.svc.cluster.local:8765/mcp",
     "GATEWAY_MCP_BEARER_TOKEN", "GATEWAY_GITHUB_TOKEN"),
    ("repo-research", "http://repo-research-sidecar.mcp.svc.cluster.local:8081/mcp",
     "GATEWAY_REPO_RESEARCH_API_KEY", None),
)


def request(url, token, payload, session=None, github_token=None):
    headers = {
        "Accept": "application/json, text/event-stream",
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json",
        "MCP-Protocol-Version": VERSION,
    }
    if github_token:
        headers["X-GitHub-Token"] = github_token
    if session:
        headers["Mcp-Session-Id"] = session
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers)
    try:
        response = urllib.request.urlopen(req, timeout=5)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers, None
    except Exception as exc:  # no URL or response text in output
        return 0, {}, type(exc).__name__
    with response:
        body = response.read(1024 * 1024 + 1)
        if len(body) > 1024 * 1024:
            return response.status, response.headers, "response-too-large"
        content_type = response.headers.get_content_type()
        if content_type == "text/event-stream":
            data = [line[5:].strip() for line in body.decode().splitlines()
                    if line.startswith("data:")]
            body = data[-1].encode() if data else b""
        try:
            parsed = json.loads(body) if body else None
        except (ValueError, UnicodeDecodeError):
            parsed = "invalid-json"
        return response.status, response.headers, parsed


def run_one(name, url, env_name, github_env_name=None):
    token = os.environ.get(env_name, "")
    github_token = os.environ.get(github_env_name, "") if github_env_name else None
    if not token:
        print(f"upstream={name} result=missing-credential")
        return False
    if github_env_name and not github_token:
        print(f"upstream={name} result=missing-credential")
        return False
    status, headers, result = request(url, token, {
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": VERSION, "capabilities": {},
                   "clientInfo": {"name": "m8-upstream-probe", "version": "1"}},
    }, github_token=github_token)
    if status != 200 or not isinstance(result, dict) or "error" in result:
        code = result.get("error", {}).get("code") if isinstance(result, dict) else None
        print(f"upstream={name} initialize_http={status} rpc_error={code}")
        return False
    session = headers.get("Mcp-Session-Id")
    if session:
        note_status, _, _ = request(url, token, {
            "jsonrpc": "2.0", "method": "notifications/initialized"}, session,
            github_token=github_token)
        if note_status not in (200, 202):
            print(f"upstream={name} initialize_http=200 initialized_http={note_status}")
            return False
    status, _, result = request(url, token, {
        "jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}, session,
        github_token=github_token)
    if status != 200 or not isinstance(result, dict) or "error" in result:
        code = result.get("error", {}).get("code") if isinstance(result, dict) else None
        print(f"upstream={name} initialize_http=200 tools_list_http={status} rpc_error={code}")
        return False
    tools = result.get("result", {}).get("tools", [])
    print(f"upstream={name} initialize_http=200 tools_list_http=200 tool_count={len(tools)}")
    return True


def main():
    ok = all(run_one(*target) for target in TARGETS)
    print("M8_UPSTREAM_CONTRACT=" + ("PASS" if ok else "BLOCKED"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
