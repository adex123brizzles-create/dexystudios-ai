// Library selection regression test with a minimal DOM/API harness (no paid calls).
const fs=require('fs'),assert=require('assert'),vm=require('vm');
const html=fs.readFileSync('studio.html','utf8');
assert(html.includes('id="galleryDeleteSelected"'));
assert(html.includes('id="mediaTrash"'));
assert(html.includes('#library .gallery-selection button{min-height:44px'));
const src=html.match(/<script>([\s\S]*?)<\/script>/)[1];
const selection=src.match(/function gallerySelectionUI\(\).*?\n/)[0];
const deleteFns=src.slice(src.indexOf('function mediaTrashSelection('),src.indexOf('async function showMediaTrash('));
const nodes={};let confirmResult=false,requests=[],messages=[];
const a={project:'Film',project_id:'id-a',name:'same.jpg'},b={project:'Other',project_id:'id-b',name:'same.jpg'};
const c={gallerySelected:new Set(),gallerySelecting:true,busy:false,$:id=>nodes[id]??=( {setAttribute(){}} ),globalFiles:[a,b],state:{project:'Film',files:[a]},attached:['same.jpg'],mediaTrashCount:0,loadSequence:0,librarySequence:0,galleryKey:f=>JSON.stringify([f.project,f.name]),confirm:()=>confirmResult,notice:m=>messages.push(m),galleryClose(){},stopPolls(){},renderMedia(){},renderAttachments(){},load:async()=>{},refreshLibrary:async()=>{},api:async(path,body)=>{requests.push([path,body]);return {count:body.items.length}}};
c.setBusy=b=>c.busy=b;
vm.createContext(c);vm.runInContext(selection+'\n'+deleteFns,c);
(async()=>{
 c.gallerySelectionUI();assert(nodes['#galleryDeleteSelected'].disabled);
 c.gallerySelected.add(c.galleryKey(a));c.gallerySelectionUI();assert(!nodes['#galleryDeleteSelected'].disabled);
 await c.galleryDeleteMany([a]);assert.equal(requests.length,0);
 confirmResult=true;await c.galleryDeleteMany([a]);assert.equal(requests.length,1);assert.equal(requests[0][0],'media-trash/move');
 assert.equal(requests[0][1].items[0].project_id,'id-a');assert.equal(c.globalFiles.length,1);assert.equal(c.globalFiles[0].project,'Other');assert.equal(c.attached.length,0);assert.equal(c.mediaTrashCount,1);
 assert(nodes['#galleryDeleteSelected'].disabled);
 console.log('Library media Trash UI checks passed.');
})().catch(err=>{console.error(err);process.exitCode=1});
