"""Safe read-only Gateway private repository authorization probe.
Run inside the isolated M8 Gateway pod. Never prints token or repo content.
"""
import json, os, re, urllib.error, urllib.request
URL = "http://127.0.0.1:8080/mcp"
TOKEN = os.environ.get("GATEWAY_PUBLIC_BEARER_TOKEN", "")
VERSION = "2024-11-05"
if not TOKEN:
    print("M8_PRIVATE_READ=BLOCKED missing_gateway_bearer")
    raise SystemExit(1)

def rpc(payload, session=None):
    headers = {"Accept":"application/json, text/event-stream", "Authorization":"Bearer " + TOKEN,
      "Content-Type":"application/json", "MCP-Protocol-Version":VERSION}
    if session: headers["Mcp-Session-Id"] = session
    req=urllib.request.Request(URL,data=json.dumps(payload).encode(),headers=headers)
    try: resp=urllib.request.urlopen(req,timeout=25)
    except urllib.error.HTTPError as e: return e.code, e.headers, None
    with resp:
      body=resp.read(1_000_000); c=resp.headers.get_content_type()
      if c == "text/event-stream":
        body="\n".join(line[5:].strip() for line in body.decode().splitlines() if line.startswith("data:")).encode()
      try: obj=json.loads(body) if body else None
      except Exception: obj=None
      return resp.status, resp.headers, obj

def classify(obj):
    if not isinstance(obj,dict): return "empty_or_invalid"
    if "error" in obj:
      err=obj.get("error") or {}
      code=err.get("data",{}).get("code") if isinstance(err.get("data"),dict) else None
      return str(code or err.get("code") or "jsonrpc_error")[:64]
    result=obj.get("result") or {}
    raw=" ".join(x.get("text","") for x in result.get("content",[]) if isinstance(x,dict))
    match=re.search(r"permission denied|permission_denied|forbidden|unauthorized|not allowed|allowlist|UPSTREAM_[A-Z_]+",raw,re.I)
    if match: return match.group(0).lower().replace(" ","_")[:64]
    if result.get("isError"): return "tool_error"
    return "success"
status, headers, init=rpc({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":VERSION,"capabilities":{},"clientInfo":{"name":"m8-read-only-probe","version":"1"}}})
if status != 200 or not isinstance(init,dict) or "error" in init:
    print("M8_PRIVATE_READ=BLOCKED gateway_initialize_http="+str(status)); raise SystemExit(1)
sid=headers.get("Mcp-Session-Id")
if sid:
    ps,_,_=rpc({"jsonrpc":"2.0","method":"notifications/initialized"},sid)
    if ps not in (200,202): print("M8_PRIVATE_READ=BLOCKED initialized_http="+str(ps)); raise SystemExit(1)

def call(repo):
    return rpc({"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"repo.list_files","arguments":{"repository":repo,"path":""}}},sid)

def describe(obj):
    if not isinstance(obj,dict): return "shape=invalid"
    if "error" in obj: return "jsonrpc_error=true"
    result=obj.get("result") or {}
    blocks=result.get("content",[]) if isinstance(result,dict) else []
    texts=[x.get("text","") for x in blocks if isinstance(x,dict) and isinstance(x.get("text"),str)]
    raw=" ".join(texts)
    parsed=[]
    for text in texts:
      try:
        value=json.loads(text)
        if isinstance(value,dict): parsed.append(value)
      except Exception: pass
    keys=sorted({str(k) for value in parsed for k in value.keys()})
    codes=sorted({str(value.get(k)) for value in parsed for k in ("code","error_code","reason") if value.get(k) is not None})
    return "is_error="+str(bool(result.get("isError")))+" blocks="+str(len(blocks))+" text_chars="+str(sum(map(len,texts)))+" permission_marker="+str(bool(re.search(r"permission|forbidden|unauthoriz|denied|allow.?list",raw,re.I)))+" not_found_marker="+str(bool(re.search(r"not found|404",raw,re.I)))+" json_keys="+",".join(keys)+" code="+",".join(codes)
allowed_status,_,allowed=call("vinicius-ssantos/test-repo-delete-me")
allowed_result=classify(allowed)
print("allowed_repo_http="+str(allowed_status)+" result="+allowed_result+" "+describe(allowed))
denied_status,_,denied=call("vinicius-ssantos/m8-outside-allowlist-fixture")
denied_result=classify(denied)
print("outside_allowlist_http="+str(denied_status)+" result="+denied_result+" "+describe(denied))
ok=allowed_status==200 and allowed_result=="success" and denied_status==200 and denied_result not in ("success","empty_or_invalid")
print("M8_PRIVATE_READ="+("PASS" if ok else "BLOCKED"))
raise SystemExit(0 if ok else 1)





