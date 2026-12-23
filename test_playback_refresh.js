/* Offline test: no video generation, media network or production data. */
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const html=fs.readFileSync(__dirname+'/studio.html','utf8');
const source=html.slice(html.indexOf('function projectPlaybackActive('),html.indexOf('async function selectProject('));
const media={isConnected:true,paused:false,ended:false,seeking:false,error:null};
let apiCalls=0,resolveRequest;
const next={project:'Film',projects:[],spaces:[],files:[],history:[],connected:{},jobs:{}};
const ctx=vm.createContext({
 document:{querySelectorAll:()=>[media]},
 state:{project:'Film'},loadSequence:0,
 api:()=>{apiCalls++;return new Promise(resolve=>resolveRequest=resolve)},
});
vm.runInContext(source+'\nfunction deferred(){return deferredPlaybackRefresh}',ctx);
(async()=>{
 assert.equal(ctx.projectPlaybackActive(),true,'Playing or buffering counts as active playback');
 await ctx.load('Film',{background:true});
 assert.equal(apiCalls,0,'No state fetch or player rebuild during playback');
 assert.equal(ctx.deferred(),true,'Deferred refresh survives until next tick');
 media.paused=true;assert.equal(ctx.projectPlaybackActive(),false);
 media.seeking=true;assert.equal(ctx.projectPlaybackActive(),true,'Seeking also protects player');
 media.seeking=false;
 const load=ctx.load('Film',{background:true});
 assert.equal(apiCalls,1);
 media.paused=false;
 resolveRequest(next);await load;
 assert.equal(ctx.deferred(),true,'Playback started while fetch in flight; no DOM rebuild');
 media.ended=true;assert.equal(ctx.projectPlaybackActive(),false);
 media.ended=false;media.error={code:4};assert.equal(ctx.projectPlaybackActive(),false,'Failed video cannot indefinitely hold refresh');
 assert.ok(html.includes('state.director_running||deferredPlaybackRefresh'),'Next polling tick resumes after playback');
 assert.ok(html.includes("await openAutoFilm('',true,false,true)"),'Auto panel refresh guards the second asynchronous fetch');
 assert.ok(html.includes("await openProduction('',true)"),'Numbered panel also guards the second asynchronous fetch');
 console.log('Playback refresh tests passed.');
})().catch(err=>{console.error(err);process.exitCode=1});
