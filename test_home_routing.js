/* Exercise the actual homepage routing functions in an isolated JS environment. */
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const html = fs.readFileSync(__dirname + '/studio.html', 'utf8');
const routing = html.slice(html.indexOf('async function selectProject('), html.indexOf('function newSpace()'));
const send = html.slice(html.indexOf('async function send('), html.indexOf('// Persistent film production controls.'));
const homeInput = {value: '', focus(){}};
const chatInput = {value: 'stale old project draft', focus(){}};
const home = {dataset:{composer:'home'},querySelector:()=>homeInput};
const chat = {dataset:{composer:'chat'},querySelector:()=>chatInput};
const requests = [], dispatched = [];
let sequence = 0, failLoad = false;
const ctx = vm.createContext({
  state:{project:'Old Movie',projects:['Old Movie'],history:['old chat'],connected:{argo:true}},
  current:'home',mode:'director',busy:false,stateLoadError:'',dictation:false,
  attached:['old.png'],extensionSource:'old.mp4',extensionKinds:{},activeWorkflow:null,
  $:s=>({'#chat .composer':chat,'#chat .composer textarea':chatInput,'#home .composer textarea':homeInput}[s]),
  setBusy:b=>ctx.busy=b, go:p=>ctx.current=p,setMode:m=>ctx.mode=m,
  clearWorkflow:()=>{}, notice:()=>{},
  api:async(path,body)=>{assert.equal(path,'project');assert.equal(body.fresh,true);requests.push(body.project);return {project:body.project+' '+(++sequence)}},
  load:async name=>{if(failLoad){ctx.state.missing_project=name;return}ctx.state={project:name,projects:[...ctx.state.projects,name],history:[],connected:{argo:true}}},
  // Observe entry to the normal chat pipeline, before any provider or paid action.
  simpleGreeting:()=>false,
  autoFilmLooksLikeBrief:()=>{throw Error('AutoFilm must not intercept Director chat')},
  productionLooksLikeScript:()=>{throw Error('Numbered production must not intercept Director chat')},
  composerAttempt:(project,text)=>{dispatched.push({project,text,attachments:Array.from(ctx.attached)});throw Error('observed normal chat dispatch')}
});
vm.runInContext(routing+'\n'+send,ctx);
const actualSend=ctx.send;ctx.send=async (...args)=>{try{return await actualSend(...args)}catch(e){if(e.message!=='observed normal chat dispatch')throw e}};
(async()=>{
  homeInput.value='Hi';await ctx.send(home);
  assert.deepEqual(dispatched,[{project:'Hi 1',text:'Hi',attachments:[]}]);
  assert.equal(homeInput.value,'');assert.equal(ctx.current,'chat');
  ctx.current='home';homeInput.value='Hi';await ctx.send(home);
  assert.notEqual(dispatched[0].project,dispatched[1].project);
  assert.equal(dispatched[1].text,'Hi');
  await ctx.selectProject('Old Movie');assert.equal(ctx.state.project,'Old Movie');
  ctx.current='home';chatInput.value='old draft';await ctx.openDirector();
  assert.match(ctx.state.project,/^New project/);assert.equal(chatInput.value,'');
  ctx.current='home';homeInput.value='New film';await ctx.openDirector();
  assert.match(ctx.state.project,/^New film/);assert.equal(chatInput.value,'New film');
  ctx.current='home';homeInput.value='Do not lose this';failLoad=true;
  await assert.rejects(ctx.send(home),/New project could not be opened/);
  assert.equal(homeInput.value,'Do not lose this');assert.equal(dispatched.length,2);
  assert.equal(ctx.current,'home');assert.equal(ctx.busy,false);
  failLoad=false;ctx.state.missing_project=null;homeInput.value='One tap';
  await Promise.all([ctx.send(home),ctx.send(home)]);
  assert.equal(dispatched.length,3);assert.equal(dispatched[2].text,'One tap');
  assert.ok(!html.includes('id="autofilmOpen"')&&!html.includes('id="productionOpen"'));
  assert.match(html,/studio-shortcut autofilm[^>]*data-page="autofilm"/);
  assert.match(html,/modeSelect\.options\[1\]\.text='Full Script/);
  assert.match(html,/modeSelect=options\(\['autonomous','full_script'\]/);
  assert.match(html,/assemble:false,budget:/);
  chatInput.value='Keep Director draft';await ctx.createSpace('Autonomous project','','autofilm');
  assert.equal(ctx.current,'autofilm');assert.equal(chatInput.value,'Keep Director draft');
  // Exercise the real request helper and saved-production recovery.
  // Both protected GET endpoints must receive the CSRF request header.
  const calls=[];
  const recoveryCtx=vm.createContext({
    current:'autofilm',state:{project:'Stone'},legacyAutoFilmMode:null,
    $:()=>modeControl,openAutoFilm:async(...a)=>calls.push({opened:a}),
    openProduction:async()=>{throw Error('Incorrect production mode')},
    isAutoFilmMode:()=>true,
    fetch:async(url,opts)=>{
      calls.push({url,opts});
      assert.equal(opts.headers['X-Dexy-Request'],'1');
      assert.equal(opts.credentials,'same-origin');
      assert.equal(opts.cache,'no-store');
      return {ok:true,json:async()=>({job:url.includes('/autofilm?')?{state:'paused',input_mode:'full_script'}:null})};
    }
  });
  const modeControl={value:'autonomous'};
  const requestHelper=html.slice(html.indexOf('async function api('),html.indexOf('async function streamChat('));
  const recovery=html.slice(html.indexOf('async function openAutoFilmMode('),html.indexOf('function showAutoFilmProjects('));
  vm.runInContext(requestHelper+'\n'+recovery,recoveryCtx);
  await recoveryCtx.openAutoFilmMode(true);
  assert.equal(calls[0].url,'/studio-api/autofilm?project=Stone');
  assert.equal(calls[1].url,'/studio-api/production?project=Stone');
  assert.equal(modeControl.value,'full_script');
  assert.deepEqual(Array.from(calls[2].opened),['',true]);
  // Explicit headers and protected POST still work; neither can omit protection.
  await recoveryCtx.api('autofilm?project=Stone',undefined,{headers:{'X-Dexy-Request':'0',Accept:'application/json'}});
  await recoveryCtx.api('autofilm/resume',{project:'Stone'},{headers:{'X-Dexy-Request':'0'}});
  assert.equal(calls[4].opts.method,'POST');
  assert.equal(calls[4].opts.headers['Content-Type'],'application/json');
  console.log('Homepage and isolated automation routing regression tests passed.');
})().catch(err=>{console.error(err);process.exitCode=1});
