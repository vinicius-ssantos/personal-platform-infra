package main

import (
 "bytes"
 "crypto/tls"
 "encoding/json"
 "errors"
 "flag"
 "fmt"
 "io"
 "log"
 "net/http"
 "net/http/httptest"
 "os"
 "reflect"
 "regexp"
 "time"
)

const ns = "m7-canary"
const actor = "system:serviceaccount:m7-canary:m7-release"
const repo = "ghcr.io/vinicius-ssantos/platform-vps-canary"
const reviewVersion = "admission.k8s.io/v1"
const maxBody = 512 * 1024
var revision = "invalid"
var imageRE = regexp.MustCompile("^"+regexp.QuoteMeta(repo)+"@sha256:[0-9a-f]{64}$")
type obj = map[string]any

func parse(data []byte) (obj,error) {
 d:=json.NewDecoder(bytes.NewReader(data)); d.UseNumber()
 var x obj
 if err:=d.Decode(&x); err!=nil || x==nil {return nil,errors.New("invalid JSON object")}
 if err:=d.Decode(new(any)); err!=io.EOF {return nil,errors.New("trailing JSON")}
 return x,nil
}
func child(x obj,key string) obj {v,_:=x[key].(map[string]any);return v}
func str(x obj,key string) string {v,_:=x[key].(string);return v}
func has(x obj,key string) bool {v,ok:=x[key];return ok&&v!=nil}
func truthy(x obj,key string) bool {v,ok:=x[key].(bool);return ok&&v}
func nonempty(x obj,key string) bool {
 v,ok:=x[key]; if !ok||v==nil{return false}
 if a,ok:=v.([]any);ok{return len(a)>0};return true
}
func named(name string)bool{return name=="platform-vps-canary-stable"||name=="platform-vps-canary-candidate"}
func loadApproved(path string)(map[string]bool,error){
 b,e:=os.ReadFile(path);if e!=nil{return nil,e}; var a []string
 if json.Unmarshal(b,&a)!=nil||len(a)==0||len(a)>16{return nil,errors.New("invalid approved digests")}
 out:=map[string]bool{};for _,i:=range a{if !imageRE.MatchString(i){return nil,errors.New("invalid digest")};out[i]=true};return out,nil
}
func normalized(x obj,name string)(obj,string,error){
 meta:=child(x,"metadata"); spec:=child(x,"spec"); pod:=child(child(spec,"template"),"spec")
 if str(x,"apiVersion")!="apps/v1"||str(x,"kind")!="Deployment"||str(meta,"namespace")!=ns||str(meta,"name")!=name||str(meta,"uid")==""||str(meta,"resourceVersion")==""||has(meta,"deletionTimestamp")||spec["replicas"]!=json.Number("1"){
  return nil,"",errors.New("invalid deployment identity")
 }
 if pod["automountServiceAccountToken"]!=false||truthy(pod,"hostNetwork")||truthy(pod,"hostPID")||truthy(pod,"hostIPC")||nonempty(pod,"initContainers")||nonempty(pod,"ephemeralContainers"){
  return nil,"",errors.New("invalid topology")
 }
 cs,ok:=pod["containers"].([]any);if !ok||len(cs)!=1{return nil,"",errors.New("container topology")}
 c,ok:=cs[0].(map[string]any);if !ok||str(c,"name")!="canary"{return nil,"",errors.New("container name")}
 image:=str(c,"image");delete(c,"image");delete(meta,"generation");delete(meta,"managedFields")
 return x,image,nil
}
func decide(r obj,approved map[string]bool)bool{
 name:=str(r,"name")
 if len(approved)==0||str(r,"operation")!="UPDATE"||str(r,"namespace")!=ns||!named(name)||str(r,"subResource")!=""||str(child(r,"userInfo"),"username")!=actor||
 !reflect.DeepEqual(child(r,"resource"),obj{"group":"apps","version":"v1","resource":"deployments"})||
 !reflect.DeepEqual(child(r,"kind"),obj{"group":"apps","version":"v1","kind":"Deployment"}){return false}
 a,ai,e:=normalized(child(r,"oldObject"),name);if e!=nil{return false}
 b,bi,e:=normalized(child(r,"object"),name);if e!=nil{return false}
 return reflect.DeepEqual(a,b)&&imageRE.MatchString(ai)&&imageRE.MatchString(bi)&&approved[ai]&&approved[bi]
}
func review(x obj,approved map[string]bool)(obj,error){
 if str(x,"apiVersion")!=reviewVersion||str(x,"kind")!="AdmissionReview"{return nil,errors.New("invalid envelope")}
 r:=child(x,"request");uid:=str(r,"uid");if uid==""{return nil,errors.New("missing UID")}
 ok:=decide(r,approved);resp:=obj{"uid":uid,"allowed":ok}
 if !ok{resp["status"]=obj{"code":403,"message":"M7 release admission refused"}}
 return obj{"apiVersion":reviewVersion,"kind":"AdmissionReview","response":resp},nil
}
func admissionHandler(approved map[string]bool)http.Handler{
 return http.HandlerFunc(func(w http.ResponseWriter,r *http.Request){
  if r.Method=="GET"&&r.URL.Path=="/ready"{w.WriteHeader(200);return}
  if r.Method!="POST"||r.URL.Path!="/validate"||r.Header.Get("Content-Type")!="application/json"{http.Error(w,"invalid request",400);return}
  defer r.Body.Close();b,e:=io.ReadAll(http.MaxBytesReader(w,r.Body,maxBody));if e!=nil{http.Error(w,"invalid body",400);return}
  x,e:=parse(b);if e!=nil{http.Error(w,"invalid body",400);return}
  out,e:=review(x,approved);if e!=nil{http.Error(w,"invalid envelope",400);return}
  w.Header().Set("Content-Type","application/json");_ = json.NewEncoder(w).Encode(out)
 })
}
func fixtureHandler(rev string)http.Handler{
 return http.HandlerFunc(func(w http.ResponseWriter,r *http.Request){
  if r.Method!="GET"||(r.URL.Path!="/"&&r.URL.Path!="/ready"){http.Error(w,"not found",404);return}
  w.Header().Set("Content-Type","text/plain")
  if rev=="BROKEN"{w.WriteHeader(503);_,_=io.WriteString(w,"not-ready");return}
  _,_=io.WriteString(w,"m7-synthetic-"+rev)
 })
}
func server(addr string,h http.Handler)*http.Server{return &http.Server{Addr:addr,Handler:h,ReadHeaderTimeout:2*time.Second,ReadTimeout:3*time.Second,WriteTimeout:3*time.Second,IdleTimeout:3*time.Second,MaxHeaderBytes:8192,TLSConfig:&tls.Config{MinVersion:tls.VersionTLS12}}}
func selfTest()error{
 h:=fixtureHandler(revision);r:=httptest.NewRequest("GET","/ready",nil);w:=httptest.NewRecorder();h.ServeHTTP(w,r)
 code,body:=200,"m7-synthetic-"+revision;if revision=="BROKEN"{code,body=503,"not-ready"}
 if w.Code!=code||w.Body.String()!=body{return errors.New("fixture mismatch")}
 fmt.Printf("PASS_SCRATCH_FIXTURE %s %d %s\n",revision,code,body);return nil
}
func main(){
 if revision!="A"&&revision!="B"&&revision!="BROKEN"{log.Fatal("invalid revision")}
 if len(os.Args)==2&&os.Args[1]=="self-test"{if err:=selfTest();err!=nil{log.Fatal(err)};return}
 if len(os.Args)>1&&os.Args[1]=="admission"{
  f:=flag.NewFlagSet("admission",flag.ExitOnError);a:=f.String("approved","","digest allowlist");c:=f.String("cert","","TLS cert");k:=f.String("key","","TLS key");_ = f.Parse(os.Args[2:])
  approved,e:=loadApproved(*a);if e!=nil{log.Fatal("invalid approved images")}
  log.Fatal(server(":8443",admissionHandler(approved)).ListenAndServeTLS(*c,*k))
 }
 if len(os.Args)!=1{log.Fatal("invalid mode")}
 log.Fatal(server(":8080",fixtureHandler(revision)).ListenAndServe())
}
