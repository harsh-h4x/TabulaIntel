// Node test of the actual browser JS behavior under a minimal DOM double.
// This is not a rendered browser test.
const vm = require("node:vm");
const fs = require("node:fs");
const assert = require("node:assert/strict");
const {webcrypto} = require("node:crypto");
class El {
  constructor(tag="div"){this.tag=tag;this.children=[];this.value="";this.textContent="";}
  append(...children){this.children.push(...children)}
  replaceChildren(...children){this.children=children}
  addEventListener(){}
}
const ids = new Map();
const document={getElementById(id){if(!ids.has(id))ids.set(id,new El());return ids.get(id)},createElement(tag){return new El(tag)}};
document.getElementById("asof").value="2026-12-27T10:00";
const context=vm.createContext({document,crypto:webcrypto,TextEncoder,Date,JSON,Map,Set,URL,Blob,setTimeout,console,AbortSignal,fetch});
vm.runInContext(fs.readFileSync("docs/argus.js","utf8"),context);
(async()=>{
  await vm.runInContext("ingest(JSON.stringify(fixture))",context);
  assert.equal(vm.runInContext("rows.size",context),2);
  assert.equal(vm.runInContext("events().length",context),0);
  await vm.runInContext("ingest(JSON.stringify(fixture))",context);
  assert.equal(vm.runInContext("rows.size",context),2);
  vm.runInContext("rows.values().next().value.reviews.push({at:cutoff(),status:'accepted',reviewer:'Demo',rationale:'Synthetic'})",context);
  let e=JSON.parse(vm.runInContext("JSON.stringify(events())",context));
  assert.equal(e.length,1);
  assert.equal(e[0].source,"argus-intelligence");
  assert.equal(e[0].schema_version,"1");
  assert.equal(Object.hasOwn(e[0],"note"),false);
  document.getElementById("asof").value="2027-02-01T10:00";
  assert.equal(vm.runInContext("events().length",context),0);
  await assert.rejects(vm.runInContext("ingest('{}')",context));
  let called;
  const metadata=await vm.runInContext("catalogStatus",context)(async (url,opts)=>{called=[url,opts];return {ok:true,json:async()=>({full_name:"cisagov/kev-data",pushed_at:"2026-12-23T19:50:15Z",unnecessary:"ignored"})}});
  assert.equal(called[0],"https://api.github.com/repos/cisagov/kev-data");
  assert.equal(called[1].credentials,"omit");
  assert.equal(metadata.mirror_pushed_at,"2026-12-23T19:50:15.000Z");
  assert.equal(Object.keys(metadata).length,2);
  await assert.rejects(vm.runInContext("catalogStatus",context)(async()=>({ok:false})));
  console.log("Browser JS model test passed (minimal DOM double; not rendered).");
})().catch(e=>{console.error(e);process.exitCode=1});
