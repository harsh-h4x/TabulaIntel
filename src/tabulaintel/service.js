"use strict";
const $=id=>document.getElementById(id);let token="",role="";
const say=text=>$("status").textContent=text;
function node(tag,text){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;}
async function api(path,method="GET",value){const r=await fetch(path,{method,headers:{...(token?{Authorization:"Bearer "+token}:{}),...(value!==undefined?{"Content-Type":"application/json"}:{})},body:value===undefined?undefined:JSON.stringify(value),credentials:"omit",cache:"no-store"});const x=await r.json();if(!r.ok)throw Error(x.error||"Request failed");return x;}
function query(){return "?campaign="+encodeURIComponent($("campaign").value)+"&as_of="+encodeURIComponent($("asof").value);}
function reset(){token="";role="";$("workspace").hidden=true;$("login").hidden=false;$("rows").replaceChildren();$("report").value="";$("password").value="";$("catalog-results").replaceChildren();$("catalog-status").textContent="Not checked. Only aggregate counts are retained.";}
$("login").onsubmit=async e=>{e.preventDefault();try{const x=await api("/api/login","POST",{username:$("user").value,password:$("password").value});token=x.token;role=x.role;$("identity").textContent="Signed in as "+x.username+" ("+role+")";$("login").hidden=true;$("workspace").hidden=false;$("writer").hidden=role==="viewer";$("publisher-refresh").hidden=role==="viewer";$("catalog-refresh").hidden=role==="viewer";$("asof").value=new Date().toISOString();say("Authenticated.");}catch(e){say(e.message)}finally{$("password").value=""}};
$("logout").onclick=async()=>{try{await api("/api/logout","POST",{})}catch(e){}reset();say("Signed out.")};
$("ingest").onclick=async()=>{try{const x=await api("/api/ingest","POST",JSON.parse($("report").value));say(x.added+" imported; "+x.duplicates+" duplicates");}catch(e){say(e.message)}};
$("timeline").onclick=async()=>{try{const a=await api("/api/timeline"+query());$("rows").replaceChildren();for(const r of a){const article=node("article");article.append(node("h3",r.event_type+" · "+r.severity),node("p",r.observed_at+" | confidence "+r.confidence+" | "+r.source_grade),node("p",r.note),node("p","Review: "+(r.review?.status||"pending")+(r.expired?" (expired)":"")));if(role!=="viewer"){const choices=node("select");for(const v of ["accepted","pending","rejected"]){const o=node("option",v);o.value=v;choices.append(o)}const input=node("input");input.placeholder="Review rationale";input.setAttribute("aria-label","Review rationale");const b=node("button","Save review");b.onclick=async()=>{try{await api("/api/review","POST",{id:r.id,status:choices.value,rationale:input.value});$("asof").value=new Date().toISOString();say("Review saved.");$("timeline").click();}catch(e){say(e.message)}};article.append(choices,input,b)}$("rows").append(article)}say(a.length+" observations loaded.");}catch(e){say(e.message)}};
async function download(path,name,type){try{const x=await api(path+query());const a=node("a");const u=URL.createObjectURL(new Blob([typeof x==="string"?x:JSON.stringify(x,null,2)],{type}));a.href=u;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)}catch(e){say(e.message)}}
$("events").onclick=()=>download("/api/events","argus-events.json","application/json");$("brief").onclick=()=>download("/api/brief","argus-brief.txt","text/plain");

async function publisher(refresh){try{const x=await api(refresh?"/api/publisher/refresh":"/api/publisher",refresh?"POST":"GET",refresh?{}:undefined);$("publisher-status").textContent=(x.mirror_pushed_at?"Mirror push: "+x.mirror_pushed_at+" | ":"")+"Last check: "+(x.checked_at||"Never")+" | Last success: "+(x.last_success_at||"Never")+" | "+(x.error|| (x.fresh?"Recent successful check":"Not current"))+". "+x.semantics}catch(e){$("publisher-status").textContent=e.message}}
$("publisher").onclick=()=>publisher(false);$("publisher-refresh").onclick=()=>publisher(true);

function ratioLabel(count,total){
 if(!Number.isSafeInteger(count)||!Number.isSafeInteger(total)||total<=0||count<0||count>total)return "Not comparable";
 return (100*count/total).toFixed(1)+"%";
}
async function catalog(refresh){
 try{
  const x=await api(refresh?"/api/catalog/refresh":"/api/catalog",refresh?"POST":"GET",refresh?{}:undefined);
  $("catalog-status").textContent="Last check: "+(x.checked_at||"Never")+" | Last success: "+(x.last_success_at||"Never")+" | "+(x.error||(x.fresh?"Recent successful check":x.refresh_in_progress?"Refresh in progress":"Not current"))+". "+x.semantics;
  $("catalog-results").replaceChildren();
  if(x.metrics){
   const m=x.metrics, a=m.age_buckets, r=m.ransomware_use;
   for(const [label,value] of [
    ["Catalog release",m.released_at],["Total records",m.total],["Added 0–30 days before release",a["0_to_30_days"]],
    ["Added 31–90 days before release",a["31_to_90_days"]],["Added 91–365 days before release",a["91_to_365_days"]],
    ["Added over 365 days before release",a.over_365_days],["Known ransomware use",r.known],["Ransomware use unknown",r.unknown],["Known ransomware-use share of catalog",ratioLabel(r.known,m.total)],["Unknown ransomware-use share of catalog",ratioLabel(r.unknown,m.total)],["Share included over 365 days before release",ratioLabel(a.over_365_days,m.total)]
   ])$("catalog-results").append(node("dt",label),node("dd",String(value)));
  }
 }catch(e){$("catalog-results").replaceChildren();$("catalog-status").textContent=e.message}
}
$("catalog").onclick=()=>catalog(false);$("catalog-refresh").onclick=()=>catalog(true);
