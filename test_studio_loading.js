const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const html=fs.readFileSync(__dirname+'/studio.html','utf8');
const source=html.slice(html.indexOf('let pendingComposerRecovery=null,loadSequence=0,'),html.indexOf('async function selectProject('));
const spaces=[{name:'Film',count:3},{name:'Other',count:2}];
const previous={project:'Film',projects:['Film'],spaces:[spaces[0]],files:[{name:'Clip 19.mp4'}],history:[{role:'user',text:'Saved scene'}],jobs:{},connected:{argo:true}};
const next={...previous,projects:['Film','Other'],spaces};
const messages=[];const rendered=[];let calls=[],fail=true,syncFail=false;
const context=vm.createContext({
 state:previous,current:'home',attached:['Clip 19.mp4'],extensionSource:'',extensionKinds:{},localStorage:{setItem(){},removeItem(){}},
 api:async path=>{calls.push(path);if(path.startsWith('state')){if(fail)throw Error('Selected project failed');return next;}if(path==='catalog')return {projects:next.projects,spaces,trash:[]};throw Error('Unexpected request')},
 renderSpaces:()=>rendered.push(context.state.spaces.map(p=>p.name)),
 reconcileComposerAttempt:()=>false,$:()=>({value:''}),notice:t=>messages.push(t),
 sync:()=>{if(syncFail)throw Error('Optional control unavailable')},console:{error(){}}
});
vm.runInContext(source,context);
(async()=>{
 await assert.rejects(context.load('Film'),/Selected project failed/);
 assert.deepEqual(calls,['state?project=Film','catalog']);
 assert.deepEqual(context.state.spaces.map(p=>p.name),['Film','Other']);
 assert.equal(context.state.history[0].text,'Saved scene');
 assert.equal(context.state.files[0].name,'Clip 19.mp4');
 assert.deepEqual(context.attached,['Clip 19.mp4']);
 assert.equal(rendered.length,1);
 fail=false;syncFail=true;await context.load('Film');
 assert.deepEqual(rendered.at(-1),['Film','Other']);
 assert.ok(messages.some(t=>t.includes('Projects loaded.')));
 assert.equal(vm.runInContext('stateLoadError',context),'');
 const librarySource=html.slice(html.indexOf('function renderLibraryRecovery('),html.indexOf('function renderLibraryRecovery(')+html.slice(html.indexOf('function renderLibraryRecovery(')).indexOf('\nfunction '));
 // The independent loader is tested as a unit with a stub fallback renderer.
 const refreshSource=html.slice(html.indexOf('async function refreshLibrary('),html.indexOf('\nfunction ',html.indexOf('async function refreshLibrary(')));
 const fallback=[];let failLibrary=false,badCards=true;
 const library=vm.createContext({librarySequence:0,libraryLoaded:false,globalFiles:[],libraryWarnings:[],libraryTrashCount:0,
 api:async()=>{if(failLibrary)throw Error('Connection interrupted');return {files:[{name:'Clip 19.mp4',project:'Film'}],warnings:[],trash_count:0}},
 renderMedia:()=>{if(badCards)throw Error('Card failed')},renderLibraryRecovery:m=>fallback.push(m),console:{error(){}}});
 vm.runInContext(refreshSource,library);
 await library.refreshLibrary();
 assert.equal(library.libraryLoaded,true);
 assert.equal(library.globalFiles[0].name,'Clip 19.mp4');
 assert.ok(fallback[0].includes('Saved files are available'));
 failLibrary=true;
 await assert.rejects(library.refreshLibrary(),/Connection interrupted/);
 assert.equal(library.globalFiles[0].name,'Clip 19.mp4');
 assert.ok(fallback.at(-1).includes('last successful list'));
 console.log('Project catalog recovery, ancillary control failure, and independent Library retention passed.');
})().catch(err=>{console.error(err);process.exitCode=1});
