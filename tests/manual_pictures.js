const fs=require('fs'),assert=require('assert'),html=fs.readFileSync('studio.html','utf8')
const el=(tag,cls,text)=>({tag,cls,textContent:text,children:[],dataset:{},value:'',append(...a){this.children.push(...a)},replaceChildren(...a){this.children=a},setAttribute(k,v){this[k]=v}})
const btn=(t,f,c)=>Object.assign(el('button',c,t),{click:f}),safe=f=>f,projectMediaLabel=n=>n,media=n=>el('img','',n)
const state={project:'p',project_id:'x',files:['one.png','two.png','three.jpg','voice.wav'].map(name=>({name}))}
let panel,busy=false,working=false,settingsDirty=false,settingsValid=true,calls=[]
const showModal=(title,body)=>panel=body,closeModal=()=>{},jumpToLatest=()=>{},notice=assert.fail,$=()=>({}),setBusy=b=>busy=b,uploadStatus=()=>{}
const guideDirty=()=>false
const plan={references:['one.png']},isImage=false,payload=()=>({token:'test'}),run=async(path,b)=>{calls.push([path,b]);return true}
const uploadOne=async f=>({name:f.name,file:f})
eval(html.slice(html.indexOf('function referenceUpload('),html.indexOf("if(active&&!['first','frames'].includes(plan.input_mode)){",html.indexOf('function referenceUpload(')))+'\n'+html.split('\n').find(x=>x.startsWith('async function uploadForProposal')))
;(async()=>{
 const ref={name:'one.png',label:'@Image 1'}
 pickReference(ref)
 const [upload,,filter,list,apply]=panel.children
 assert.equal(list.children.length,2)
 list.children[0].click();await apply.click()
 assert.equal(calls[0][1].replacement,'two.png')
 let file=upload.children[0];assert(!file.multiple)
 file.files=[{name:'replacement.jpg',size:10}];await file.onchange()
 assert.equal(calls[1][1].replacement,'replacement.jpg')
 file=referenceUpload(null,true).children[0];assert(file.multiple)
 file.files=['a.jpg','b.png'].map(name=>({name,size:3}));await file.onchange()
 assert.deepEqual(calls[2][1].files,['a.jpg','b.png'])
 assert.equal(calls[2][0],'add-proposal-references')
 console.log('Picker, single replacement and multi-file upload callbacks passed')
})()

async function testGuide(){
 const draft={},active=true,card=el('div'),refs=[{kind:'image',label:'@Image 1',name:'one.png',purpose:'Unassigned visual — Test'}]
 const resetApproval=()=>{},safe=f=>f,run=async(path,b)=>{assert.equal(path,'edit-image-guide');assert.equal(b.instructions['one.png'],'Richard — Navy suit only');return true}
 eval(html.slice(html.indexOf('const guideRows='),html.indexOf("card.append(el('h4','','Selected references'))")))
 const panel=card.children[0],fields=panel.children[2].children[1],who=fields.children[1].children[0],desc=fields.children[2].children[0]
 who.value='Richard';desc.value='Navy suit only';desc.oninput()
 const save=panel.children.at(-1);assert.equal(save.disabled,false);await save.click()
 console.log('Role and description save passed')
}
testGuide()
