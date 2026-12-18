const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync('studio.html','utf8');
const code=html.slice(html.indexOf('const isVideoName='),html.indexOf('function renderAttachments(){'));
class Node {
 constructor(tag,cls='',content=''){this.tag=tag;this.className=cls;this.textContent=content;this.children=[];this.value='';this.disabled=false;this.attrs={};}
 append(...nodes){this.children.push(...nodes)}
 add(n){this.append(n)}
 replaceChildren(...nodes){this.children=nodes}
 setAttribute(k,v){this.attrs[k]=v}
 focus(){this.focused=true}
}
const nodes={'#extensionSource':new Node('select'),'#extensionReferenceRows':new Node('div')};
const notices=[];
const ctx=vm.createContext({Node,Option:function(text,value){return Object.assign(new Node('option','',text),{value})},state:{files:['source.mp4','voice.mp4','visual.mp4','still.jpg'].map(name=>({name}))},attached:['voice.mp4','visual.mp4','still.jpg'],extensionSource:'',extensionKinds:{},busy:false,$:id=>nodes[id],el:(tag,cls,t)=>new Node(tag,cls,t),btn:(label,fn)=>Object.assign(new Node('button','',label),{onclick:fn}),hydrate:()=>{},notice:t=>notices.push(t),renderAttachments:()=>vm.runInContext('drawExtensionRoles()',ctx)});
vm.runInContext(code,ctx);
assert.equal(vm.runInContext('getExtensionRoles()',ctx),null);
vm.runInContext("setExtensionSource('source.mp4')",ctx);
assert.equal(nodes['#extensionSource'].value,'source.mp4');
assert.equal(vm.runInContext("getExtensionRoles()",ctx),null);
let rows=nodes['#extensionReferenceRows'].children;
assert.equal(rows.length,3);
rows[0].children[1].value='voice';rows[0].children[1].onchange();
rows[1].children[1].value='visual';rows[1].children[1].onchange();
const roles=vm.runInContext('getExtensionRoles()',ctx);
assert.deepEqual(JSON.parse(JSON.stringify(roles)),{extension_source:'source.mp4',voice_sources:['voice.mp4'],visual_sources:['visual.mp4']});
vm.runInContext("setExtensionSource('voice.mp4')",ctx);
assert.deepEqual(JSON.parse(JSON.stringify(vm.runInContext('getExtensionRoles()',ctx))),{extension_source:'voice.mp4',voice_sources:[],visual_sources:['visual.mp4']});
console.log('Source picker and per-reference role controls passed DOM simulation');
