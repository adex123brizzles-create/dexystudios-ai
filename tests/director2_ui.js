// Run from the repository root with node tests/director2_ui.js
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm')
const html=fs.readFileSync('studio.html','utf8')
const lines=html.split('\n')
const pick=prefix=>lines.find(x=>x.startsWith(prefix))
const prefs={},buttons={},label={}
const el=()=>({value:'',append(){},setAttribute(){},replaceChildren(){}})
const ctx={state:{},el,btn:(title,call)=>buttons[title]=call,clearWorkflow(){},closeModal(){},showModal(){},mode:'director',busy:false,renderAttachments(){},
 $:()=>({}),$$:q=>q==='.model-select span'?[label]:[],sessionStorage:{getItem:k=>prefs[k],setItem:(k,v)=>prefs[k]=v}}
vm.createContext(ctx)
vm.runInContext([pick('let directorBeta='),pick('try{directorBeta='),pick('const modeLabels='),pick('function refreshMode('),pick('function setMode('),pick('function modePicker('),'modePicker()'].join('\n'),ctx)
assert.equal(vm.runInContext('directorBeta',ctx),true)
buttons['Director 2.0 · Beta']()
assert.equal(label.textContent,'Director 2.0 · Beta')
assert.equal(ctx.mode,'director')
assert.equal(prefs.dexyDirectorBeta,'2')
assert.ok(pick('async function send(').includes("directorBeta&&mode==='director'?{director_version:2}"))
buttons['Director · AI']()
assert.equal(label.textContent,'Director · AI')
assert.equal(prefs.dexyDirectorBeta,'1')
console.log('Default agent, routing flag and classic mode return passed')

{
 let visible=false
 const ctx={state:{project:'abc'},busy:false,current:'chat',requestAnimationFrame:f=>f(),
 document:{querySelectorAll:()=>[{scrollIntoView(){visible=true}}]}}
 vm.runInNewContext(html.slice(html.indexOf('function openClipDraft'),html.indexOf('function proposalInThread')),ctx)
 ctx.focusClipReview({proposal:{}},'other')
 assert.equal(visible,false)
 ctx.focusClipReview({proposal:{}},'abc')
 assert.equal(visible,true)
}
