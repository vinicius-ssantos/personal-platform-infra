"""Four staggered clients, 16 read-only calls/min for six minutes; output is redacted to status codes."""
import collections,concurrent.futures,json,math,os,re,threading,time,urllib.error,urllib.request
URL="http://127.0.0.1:8080/mcp";TOKEN=os.environ.get("GATEWAY_PUBLIC_BEARER_TOKEN","");V="2024-11-05"
if not TOKEN:print("M8_CONCURRENT_CAPACITY=BLOCKED missing_auth");raise SystemExit(1)
latencies=[];errors=[];lock=threading.Lock()
def post(payload,sid=None):
 h={"Accept":"application/json, text/event-stream","Authorization":"Bearer "+TOKEN,"Content-Type":"application/json","MCP-Protocol-Version":V}
 if sid:h["Mcp-Session-Id"]=sid
 req=urllib.request.Request(URL,data=json.dumps(payload).encode(),headers=h)
 try:r=urllib.request.urlopen(req,timeout=20)
 except urllib.error.HTTPError as e:return e.code,e.headers,None
 with r:
  b=r.read(1_000_000)
  if r.headers.get_content_type()=="text/event-stream":b="\n".join(x[5:].strip() for x in b.decode().splitlines() if x.startswith("data:")).encode()
  try:o=json.loads(b) if b else None
  except Exception:o=None
  return r.status,r.headers,o
def call_result(status,obj):
 if status!=200:return "http_"+str(status)
 if not isinstance(obj,dict):return "invalid_json"
 if "error" in obj:
  e=obj.get("error") or {};d=e.get("data") or {};c=d.get("code") if isinstance(d,dict) else None
  return "rpc_"+str(c or e.get("code") or "error")[:48]
 result=obj.get("result") or {}
 if result.get("isError"):
  texts=[b.get("text","") for b in result.get("content",[]) if isinstance(b,dict)]
  raw=" ".join(texts)
  try:
   for t in texts:
    v=json.loads(t)
    if isinstance(v,dict):raw+=" "+json.dumps(v)
  except Exception:pass
  m=re.search(r"RATE_LIMITED|UPSTREAM_[A-Z_]+|permission_denied|forbidden|timeout|429",raw,re.I)
  return "tool_"+(m.group(0).lower() if m else "error")
 for block in result.get("content",[]) if isinstance(result,dict) else []:
  if isinstance(block,dict) and isinstance(block.get("text"),str):
   try:
    v=json.loads(block["text"])
    if isinstance(v,dict) and v.get("repository")=="vinicius-ssantos/test-repo-delete-me":return None
   except Exception:pass
 return "unexpected_result"
def client(index,start):
 st,h,o=post({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":V,"capabilities":{},"clientInfo":{"name":"m8-capacity-client","version":"1"}}})
 if st!=200 or not isinstance(o,dict) or "error" in o:
  with lock:errors.append("initialize_http_"+str(st))
  return
 sid=h.get("Mcp-Session-Id")
 if sid:post({"jsonrpc":"2.0","method":"notifications/initialized"},sid)
 at=start+index*3.75
 for n in range(24):
  time.sleep(max(0,at-time.monotonic()));t=time.monotonic()
  st,_,o=post({"jsonrpc":"2.0","id":n+2,"method":"tools/call","params":{"name":"repo.list_files","arguments":{"repository":"vinicius-ssantos/test-repo-delete-me","path":""}}},sid)
  elapsed=(time.monotonic()-t)*1000;reason=call_result(st,o)
  with lock:
   latencies.append(elapsed)
   if reason:errors.append(reason)
  at+=15.0
start=time.monotonic()
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:list(pool.map(lambda i:client(i,start),range(4)))
lat=sorted(latencies)
def pct(p):return lat[max(0,math.ceil(p*len(lat))-1)] if lat else 0
print("duration_seconds="+str(round(time.monotonic()-start,1))+" clients=4 calls="+str(len(lat))+" errors="+str(len(errors)))
print("aggregate_rate_per_minute=16 p50_ms="+str(round(pct(.5),1))+" p95_ms="+str(round(pct(.95),1))+" p99_ms="+str(round(pct(.99),1))+" max_ms="+str(round(max(lat) if lat else 0,1)))
if errors:print("error_reasons="+json.dumps(dict(collections.Counter(errors)),sort_keys=True))
ok=len(lat)==96 and not errors and pct(.95)<=1000 and pct(.99)<=2000
print("M8_CONCURRENT_CAPACITY="+("PASS" if ok else "BLOCKED"))
raise SystemExit(0 if ok else 1)
