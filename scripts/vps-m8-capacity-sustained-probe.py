"""Bounded low-rate live read-only M8 canary capacity probe (no response content printed)."""
import json, math, os, statistics, time, urllib.error, urllib.request
TOKEN=os.environ.get("GATEWAY_PUBLIC_BEARER_TOKEN","")
URL="http://127.0.0.1:8080/mcp"
V="2024-11-05"
if not TOKEN: print("M8_CAPACITY=BLOCKED missing_auth"); raise SystemExit(1)
def post(payload, sid=None):
 h={"Accept":"application/json, text/event-stream","Authorization":"Bearer "+TOKEN,"Content-Type":"application/json","MCP-Protocol-Version":V}
 if sid: h["Mcp-Session-Id"]=sid
 req=urllib.request.Request(URL,data=json.dumps(payload).encode(),headers=h)
 try:r=urllib.request.urlopen(req,timeout=20)
 except urllib.error.HTTPError as e:return e.code,e.headers,None
 with r:
  b=r.read(1_000_000)
  if r.headers.get_content_type()=="text/event-stream":b="\n".join(x[5:].strip() for x in b.decode().splitlines() if x.startswith("data:")).encode()
  try:o=json.loads(b) if b else None
  except Exception:o=None
  return r.status,r.headers,o
st,hh,o=post({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":V,"capabilities":{},"clientInfo":{"name":"m8-capacity-probe","version":"1"}}})
if st!=200 or not isinstance(o,dict) or "error" in o: print("M8_CAPACITY=BLOCKED initialize_http="+str(st)); raise SystemExit(1)
sid=hh.get("Mcp-Session-Id")
if sid: post({"jsonrpc":"2.0","method":"notifications/initialized"},sid)
latencies=[]; errors=0; started=time.monotonic(); next_at=started
for i in range(90):
 next_at=max(next_at, time.monotonic())
 t=time.monotonic()
 status,_,result=post({"jsonrpc":"2.0","id":i+2,"method":"tools/call","params":{"name":"repo.list_files","arguments":{"repository":"vinicius-ssantos/test-repo-delete-me","path":""}}},sid)
 latencies.append((time.monotonic()-t)*1000)
 ok=False
 if status==200 and isinstance(result,dict):
  payload=result.get("result") or {}
  for block in payload.get("content",[]) if isinstance(payload,dict) else []:
   if isinstance(block,dict) and isinstance(block.get("text"),str):
    try:
     value=json.loads(block["text"])
     if isinstance(value,dict) and value.get("repository")=="vinicius-ssantos/test-repo-delete-me" and not payload.get("isError"):ok=True
    except Exception:pass
 if not ok:errors+=1
 next_at += 5.0
 if i<89:time.sleep(max(0,next_at-time.monotonic()))

def pct(p):return sorted(latencies)[max(0,math.ceil(p*len(latencies))-1)]
print("duration_seconds="+str(round(time.monotonic()-started,1))+" calls="+str(len(latencies))+" errors="+str(errors))
print("latency_ms_p50="+str(round(pct(.50),1))+" p95="+str(round(pct(.95),1))+" p99="+str(round(pct(.99),1))+" max="+str(round(max(latencies),1)))
print("M8_CAPACITY_PROBE="+("PASS_FUNCTIONAL" if errors==0 else "BLOCKED"))
raise SystemExit(0 if errors==0 else 1)
