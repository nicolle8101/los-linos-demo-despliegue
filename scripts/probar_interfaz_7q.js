// Pruebas aisladas del bloqueo de peticiones del navegador (Node opcional).
// No abre servidor ni SQLite. Ejecutar: node scripts/probar_interfaz_7q.js
const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const code=fs.readFileSync(require('node:path').join(__dirname,'../static/app.js'),'utf8');
const js=code.slice(0,code.indexOf('function notify('));
let calls=0;
const requests=[];
const context={
 document:{querySelector:()=>({content:'csrf_sintetico'})},
 fetch:(_url,_options)=>{calls++;return new Promise((resolve,reject)=>{requests.push({resolve,reject});});},
 Intl, console, TypeError
};
vm.runInNewContext(js+'\nthis.apitest=api; this.pending=pendingMutations;',context);
const jsonOk=()=>({ok:true,json:async()=>({registrado:true})});
const jsonError=()=>({ok:false,json:async()=>({detail:'Operación no permitida'})});
(async()=>{
 const data={method:'POST',body:JSON.stringify({id_pedido:1,monto_pagado_soles:'5.00'})};
 const p1=context.apitest('/api/pagos',data);
 await assert.rejects(context.apitest('/api/pagos',data),/ya se está procesando/);
 assert.equal(calls,1);
 requests.shift().resolve(jsonOk());
 await p1;
 assert.equal(context.pending.size,0);
 const p2=context.apitest('/api/pagos',data);
 assert.equal(calls,2);
 requests.shift().resolve(jsonError());
 await assert.rejects(p2,/Operación no permitida/);
 assert.equal(context.pending.size,0);
 const p3=context.apitest('/api/pagos',data);
 requests.shift().reject(new TypeError('connection lost'));
 await assert.rejects(p3,/historial de operaciones antes de reintentar/);
 assert.equal(context.pending.size,0);
 const p4=context.apitest('/api/pagos',data);
 const p5=context.apitest('/api/pagos',{...data,body:'{"id_pedido":2}'});
 assert.equal(calls,5);
 assert.equal(context.pending.size,2);
 requests.shift().resolve(jsonOk());
 requests.shift().resolve(jsonOk());
 await Promise.all([p4,p5]);
 assert.equal(context.pending.size,0);
 const q1=context.apitest('/api/health');
 const q2=context.apitest('/api/health');
 assert.equal(calls,7); // Las consultas GET nunca se bloquean entre sí.
 requests.shift().resolve(jsonOk());
 requests.shift().resolve(jsonOk());
 await Promise.all([q1,q2]);
 assert.equal(context.pending.size,0);
 console.log('FASE 7Q: protección JS de doble envío, GET paralelo y recuperación CORRECTA.');
})().catch(e=>{console.error(e);process.exitCode=1});
