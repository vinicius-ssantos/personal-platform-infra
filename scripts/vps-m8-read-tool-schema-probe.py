import json, os, urllib.request, urllib.error
V='2024-11-05'
token=os.environ.get('GATEWAY_REPO_RESEARCH_API_KEY','')
url='http://repo-research-sidecar.mcp.svc.cluster.local:8081/mcp'
def post(payload, session=None):
 h={'Accept':'application/json, text/event-stream','Authorization':'Bearer '+token,'Content-Type':'application/json','MCP-Protocol-Version':V}
 if session: h['Mcp-Session-Id']=session
 req=urllib.request.Request(url,data=json.dumps(payload).encode(),headers=h)
 try:
  r=urllib.request.urlopen(req,timeout=8)
 except urllib.error.HTTPError as e:
  print('http_status='+str(e.code)); return e.code,{},None
 with r:
  b=r.read(1_000_000); c=r.headers.get_content_type()
  if c=='text/event-stream': b='\n'.join(x[5:].strip() for x in b.decode().splitlines() if x.startswith('data:')).encode()
  try: obj=json.loads(b)
  except Exception: obj=None
  return r.status,r.headers,obj
s,h,o=post({'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':V,'capabilities':{},'clientInfo':{'name':'m8-schema-probe','version':'1'}}})
sid=h.get('Mcp-Session-Id')
if sid: post({'jsonrpc':'2.0','method':'notifications/initialized'},sid)
s,h,o=post({'jsonrpc':'2.0','id':2,'method':'tools/list','params':{}},sid)
if s==200 and isinstance(o,dict):
 for t in o.get('result',{}).get('tools',[]):
  if t.get('name') in ('repository_overview','list_files'):
   print(json.dumps({'tool':t.get('name'),'inputSchema':t.get('inputSchema')},separators=(',',':')))
 print('M8_TOOL_SCHEMA_READ=PASS')
else: print('M8_TOOL_SCHEMA_READ=BLOCKED status='+str(s))
