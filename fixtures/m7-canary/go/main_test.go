package main
import (
 "encoding/json"
 "net/http/httptest"
 "strings"
 "testing"
)

var a=repo+"@sha256:"+strings.Repeat("a",64)
var b=repo+"@sha256:"+strings.Repeat("b",64)
func req(t *testing.T) obj {
 name:="platform-vps-canary-candidate"
 old:=obj{"apiVersion":"apps/v1","kind":"Deployment","metadata":obj{"namespace":ns,"name":name,"uid":"lab","resourceVersion":"8","generation":1,"labels":obj{"app":"fixture"}},"spec":obj{"replicas":1,"template":obj{"spec":obj{"automountServiceAccountToken":false,"containers":[]any{obj{"name":"canary","image":a,"resources":obj{"limits":obj{"cpu":"50m"}}}}}}},"status":obj{"readyReplicas":1}}
 data,_:=json.Marshal(old);newObj,e:=parse(data);if e!=nil{t.Fatal(e)}
 child(newObj,"metadata")["generation"]=json.Number("2")
 container(newObj)["image"]=b
 data,_=json.Marshal(obj{"uid":"req","operation":"UPDATE","namespace":ns,"name":name,"kind":obj{"group":"apps","version":"v1","kind":"Deployment"},"resource":obj{"group":"apps","version":"v1","resource":"deployments"},"userInfo":obj{"username":actor},"oldObject":old,"object":newObj})
 r,e:=parse(data);if e!=nil{t.Fatal(e)};return r
}
func pod(x obj)obj{return child(child(child(x,"spec"),"template"),"spec")}
func container(x obj)obj{return pod(x)["containers"].([]any)[0].(map[string]any)}
func TestAdmission(t *testing.T){
 for _,tc:=range []struct{name string;mut func(obj);allow bool}{
 {"promotion",func(r obj){},true},
 {"rollback",func(r obj){r["object"],r["oldObject"]=r["oldObject"],r["object"]},true},
 {"unapproved",func(r obj){container(child(r,"object"))["image"]=repo+"@sha256:"+strings.Repeat("c",64)},false},
 {"mutable",func(r obj){container(child(r,"object"))["image"]=repo+":main"},false},
 {"replicas",func(r obj){child(child(r,"object"),"spec")["replicas"]=json.Number("2")},false},
 {"volumes",func(r obj){pod(child(r,"object"))["volumes"]=[]any{obj{"name":"x"}}},false},
 {"command",func(r obj){container(child(r,"object"))["command"]=[]any{"x"}},false},
 {"identity",func(r obj){pod(child(r,"object"))["serviceAccountName"]="x"},false},
 {"resources",func(r obj){child(child(container(child(r,"object")),"resources"),"limits")["cpu"]="1"},false},
 {"metadata",func(r obj){child(child(child(r,"object"),"metadata"),"labels")["app"]="x"},false},
 {"unknown",func(r obj){pod(child(r,"object"))["futureField"]=true},false},
 {"status",func(r obj){child(child(r,"object"),"status")["readyReplicas"]=json.Number("0")},false},
 {"scope",func(r obj){r["namespace"]="data"},false},
 {"actor",func(r obj){child(r,"userInfo")["username"]="other"},false},
 {"scale",func(r obj){r["subResource"]="scale"},false},
 {"missing old",func(r obj){delete(r,"oldObject")},false},
 {"uid drift",func(r obj){child(child(r,"object"),"metadata")["uid"]="new"},false},
 {"rv drift",func(r obj){child(child(r,"object"),"metadata")["resourceVersion"]="9"},false},
 }{t.Run(tc.name,func(t *testing.T){r:=req(t);tc.mut(r);if decide(r,map[string]bool{a:true,b:true})!=tc.allow{t.Fatal("admission mismatch")}})}
 if decide(req(t),nil){t.Fatal("empty allowlist")}
}
func TestHTTP(t *testing.T){
 s:=httptest.NewTLSServer(admissionHandler(map[string]bool{a:true,b:true}));defer s.Close()
 data,_:=json.Marshal(obj{"apiVersion":reviewVersion,"kind":"AdmissionReview","request":req(t)})
 resp,e:=s.Client().Post(s.URL+"/validate","application/json",strings.NewReader(string(data)));if e!=nil{t.Fatal(e)};defer resp.Body.Close()
 var out obj;if json.NewDecoder(resp.Body).Decode(&out)!=nil||resp.StatusCode!=200||child(out,"response")["allowed"]!=true||str(child(out,"response"),"uid")!="req"{t.Fatal("response mismatch")}
}
func TestFixture(t *testing.T){
 for _,rev:=range []string{"A","B","BROKEN"}{w:=httptest.NewRecorder();fixtureHandler(rev).ServeHTTP(w,httptest.NewRequest("GET","/ready",nil));want:=200;if rev=="BROKEN"{want=503};if w.Code!=want{t.Fatal(rev,w.Code)}}
}
