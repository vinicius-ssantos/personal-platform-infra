"""M8 auth-denial probes; no credentials or response payloads are printed."""
import json,os,urllib.error,urllib.request
V="2024-11-05"
GATEWAY="http://127.0.0.1:8080/mcp"
UPSTREAMS={"github":"http://github-unified-mcp.mcp.svc.cluster.local:8765/mcp","repo-research":"http://repo-research-sidecar.mcp.svc.cluster.local:8081/mcp"}
def request(url,token=None,payload=None):
 headers={"Accept":"application/json, text/event-stream","Content-Type":"application/json","MCP-Protocol-Version":V}
 if token is not None:headers["Authorization"]="Bearer "+token
 body=json.dumps(payload or {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":V,"capabilities":{},"clientInfo":{"name":"m8-negative-probe","version":"1"}}}).encode()
 req=urllib.request.Request(url,data=body,headers=headers)
 try:
  with urllib.request.urlopen(req,timeout=8) as r:return r.status,r.read(200000)
 except urllib.error.HTTPError as e:return e.code,e.read(200000)
def marker(url,token):return request(url,token)[0]
public=os.environ.get("GATEWAY_PUBLIC_BEARER_TOKEN","")
if not public:print("M8_AUTH_NEGATIVES=BLOCKED missing_gateway_auth");raise SystemExit(1)
results={"gateway_missing":marker(GATEWAY,None),"gateway_invalid":marker(GATEWAY,"invalid-m8-bearer"),"github_missing":marker(UPSTREAMS["github"],None),"github_invalid":marker(UPSTREAMS["github"],"invalid-m8-bearer"),"research_missing":marker(UPSTREAMS["repo-research"],None),"research_invalid":marker(UPSTREAMS["repo-research"],"invalid-m8-bearer")}
for k,v in results.items():print(k+"="+str(v))
payload={"jsonrpc":"2.0","id":9,"method":"tools/call","params":{"name":"github.file_create_or_update","arguments":{}}}
status,body=request(GATEWAY,public,payload)
try:obj=json.loads(body)
except Exception:obj={}
err=obj.get("error") or {}
data=err.get("data") or {}
code=data.get("code") if isinstance(data,dict) else None
code=code or err.get("code")
print("gateway_write_denial="+str(code or "none"))
ok=all(v==401 for v in results.values()) and code in ("TOOL_NOT_ALLOWED","INSUFFICIENT_SCOPE","OWNER_REQUIRED","FORBIDDEN")
print("M8_AUTH_NEGATIVES="+("PASS" if ok else "BLOCKED"))
raise SystemExit(0 if ok else 1)
