const assert=require('node:assert/strict'), fs=require('node:fs'),vm=require('node:vm'),crypto=require('node:crypto').webcrypto;
const html=fs.readFileSync(__dirname+'/studio.html','utf8');
const source=html.slice(html.indexOf('async function directorChat('),html.indexOf('function mediaUrl('));
(async()=>{
 const posts=[],polls=[],stages=[],texts=[];
 let calls=0;
 const reply=data=>({ok:true,status:200,json:async()=>data});
 const fetch=async(url,opts)=>{
  calls++;
  if(opts.method==='POST'){posts.push(JSON.parse(opts.body));if(posts.length===1)throw Error('lost POST receipt');return reply({state:'running',text:''})}
  polls.push(url);
  if(polls.length===1)throw Error('mobile disconnect');
  if(polls.length===2)return reply({state:'running',text:'Preparing scene',stage:{step:'context',label:'Context loaded'}});
  return reply({state:'final',status:200,result:{ok:true}});
 };
 const ctx=vm.createContext({state:{project:"Film",project_id:"fixture"},AbortSignal,crypto,Uint8Array,fetch,Date,JSON,encodeURIComponent,setTimeout:fn=>{return global.setTimeout(fn,0)},clearTimeout});
 vm.runInContext(source,ctx);
 const result=await ctx.directorChat({project:'Film',text:'Plan scene'},t=>texts.push(t),s=>stages.push(s),new AbortController().signal);
 assert.equal(result.ok,true);assert.equal(posts.length,2);assert.equal(posts[0].request_id,posts[1].request_id);assert.equal(polls.length,3);assert.ok(polls.every(p=>p.includes(posts[0].request_id)));assert.deepEqual(texts,['Preparing scene']);assert.ok(stages.some(s=>s.label==='Reconnecting to Director'));
 console.log('Detached Director recovers lost POST receipt and dropped status polling without a duplicate request.');
})().catch(err=>{console.error(err);process.exitCode=1});
