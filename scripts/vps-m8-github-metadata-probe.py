"""Safe GitHub MCP metadata read/allowlist probe; never emits response content."""
import json,os,re,sys,urllib.error,urllib.request
URL="http://github-unified-mcp.mcp.svc.cluster.local:8765/mcp"
TOKEN=os.environ.get("GATEWAY_MCP_BEARER_TOKEN","")
V="2024-11-05"
if not TOKEN: print("M8_GITHUB_METADATA=BLOCKED missing_internal_auth"); raise SystemExit(1)
def rpc(payload,sid=None):
 h={"Accept":"application/json, text/event-stream","Authorization":"Bearer "+TOKEN,"Content-Type":"application/json","MCP-Protocol-Version":V}
 if sid:h["Mcp-Session-Id"]=sid
 req=urllib.request.Request(URL,data=json.dumps(payload).encode(),headers=h)
 try:r=urllib.request.urlopen(req,timeout=15)
 except urllib.error.HTTPError as e:return e.code,e.headers,None
 with r:
  body=r.read(1_000_000)
  if r.headers.get_content_type()=="text/event-stream":body="\n".join(x[5:].strip() for x in body.decode().splitlines() if x.startswith("data:")).encode()
  try:o=json.loads(body) if body else None
  except Exception:o=None
  return r.status,r.headers,o
def text_result(obj):
 if not isinstance(obj,dict):return None
 result=obj.get("result") or {}
 texts=[x.get("text","") for x in result.get("content",[]) if isinstance(x,dict) and isinstance(x.get("text"),str)]
 for text in texts:
  try:
   parsed=json.loads(text)
   if isinstance(parsed,dict):return parsed
  except Exception:pass
 return None
st,h,init=rpc({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":V,"capabilities":{},"clientInfo":{"name":"m8-metadata-probe","version":"1"}}})
if st!=200 or not isinstance(init,dict) or "error" in init:print("M8_GITHUB_METADATA=BLOCKED initialize_http="+str(st));raise SystemExit(1)
sid=h.get("Mcp-Session-Id")
if sid:rpc({"jsonrpc":"2.0","method":"notifications/initialized"},sid)
_,_,listed=rpc({"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}},sid)
names={t.get("name") for t in (listed or {}).get("result",{}).get("tools",[]) if isinstance(t,dict)}
if "repo_get" not in names:print("M8_GITHUB_METADATA=BLOCKED tool_not_listed");raise SystemExit(1)
def call(owner,repo):return rpc({"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"repo_get","arguments":{"owner":owner,"repo":repo}}},sid)
a_status,_,a=call("vinicius-ssantos","test-repo-delete-me")
a_data=text_result(a)
a_ok=a_status==200 and isinstance(a_data,dict) and a_data.get("name")=="test-repo-delete-me"
print("fixture_metadata_http="+str(a_status)+" result="+("authorized" if a_ok else "blocked"))
d_status,_,d=call("vinicius-ssantos","m8-outside-allowlist-fixture")
d_data=text_result(d)
raw=json.dumps(d) if d is not None else ""
err=(d.get("error") or {}) if isinstance(d,dict) else {}
err_data=err.get("data") or {}
err_code=err_data.get("code") if isinstance(err_data,dict) else None
err_code=err_code or err.get("code")
if re.search(r"permission|allow.?list|not allowed|denied|forbidden|unauthoriz",raw,re.I):
 d_label="permission_denied"
elif re.search(r"not found|404|resource not accessible",raw,re.I):
 d_label="not_found_or_private"
else:
 d_label="unexpected"
d_ok=d_status==200 and d_label!="unexpected"
code=str(err_code or "none")
print("outside_allowlist_http="+str(d_status)+" result="+d_label+" rpc_error_code="+code)
ok=a_ok and d_ok
print("M8_GITHUB_METADATA="+("PASS" if ok else "BLOCKED"))
raise SystemExit(0 if ok else 1)






