"""Four-client read-only M8 load probe at 16 aggregate calls/min for 6 minutes."""
import concurrent.futures,json,math,os,threading,time,urllib.error,urllib.request
URL="http://127.0.0.1:8080/mcp";TOKEN=os.environ.get("GATEWAY_PUBLIC_BEARER_TOKEN","");V="2024-11-05"
if not TOKEN:print("M8_CONCURRENT_CAPACITY=BLOCKED missing_auth");raise SystemExit(1)
results=[];lock=threading.Lock();errors=[]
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
def client(index,start):
 st,h,o=post({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":V,"capabilities":{},"clientInfo":{"name":"m8-load-client","version":"1"}}})
 if st!=200 or not isinstance(o,dict) or "error" in o:errors.append("initialize");return
 sid=h.get("Mcp-Session-Id")
 if sid:post({"jsonrpc":"2.0","method":"notifications/initialized"},sid)
 at=start+index*0.5
 for n in range(24):
  time.sleep(max(0,at-time.monotonic()));t=time.monotonic()
  st,_,o=post({"jsonrpc":"2.0","id":n+2,"method":"tools/call","params":{"name":"repo.list_files","arguments":{"repository":"vinicius-ssantos/test-repo-delete-me","path":""}}},sid)
  elapsed=(time.monotonic()-t)*1000;ok=False
  if st==200 and isinstance(o,dict):
   payload=o.get("result") or {}
   for block in payload.get("content",[]) if isinstance(payload,dict) else []:
    if isinstance(block,dict) and isinstance(block.get("text"),str):
     try:
      value=json.loads(block["text"])
      if isinstance(value,dict) and value.get("repository")=="vinicius-ssantos/test-repo-delete-me" and not payload.get("isError"):ok=True
     except Exception:pass
  with lock:
   results.append(elapsed)
   if not ok:errors.append("call")
  at+=15.0
start=time.monotonic()
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
 list(pool.map(lambda i:client(i,start),range(4)))
lat=sorted(results)
def pct(p):return lat[max(0,math.ceil(p*len(lat))-1)] if lat else 0
print("duration_seconds="+str(round(time.monotonic()-start,1))+" clients=4 calls="+str(len(lat))+" errors="+str(len(errors)))
print("aggregate_rate_per_minute=16 latency_ms_p50="+str(round(pct(.5),1))+" p95="+str(round(pct(.95),1))+" p99="+str(round(pct(.99),1))+" max="+str(round(max(lat) if lat else 0,1)))
ok=len(lat)==96 and not errors
print("M8_CONCURRENT_CAPACITY="+("PASS_FUNCTIONAL" if ok else "BLOCKED"))
raise SystemExit(0 if ok else 1)
