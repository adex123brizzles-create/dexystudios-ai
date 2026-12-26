const assert=require('node:assert/strict'),html=require('fs').readFileSync('studio.html','utf8')
let poll,busy=false,status='running',calls=[]
const el=()=>({children:[],append(...a){this.children.push(...a)},style:{},classList:{toggle(){},remove(){}},isConnected:true})
const btn=(label,click)=>({label,click,style:{}}),safe=fn=>fn,state={jobs:{},connected:{argo:true},history:[],project:'p'}
const epoch=1,intervals=[],setInterval=()=>1,clearInterval=()=>{},setTimeout=f=>{poll=f},refreshWallet=()=>{},setBusy=b=>busy=b
const api=async(path,b)=>path.startsWith('status?')?{status}:calls.push([path,b]),load=async()=>{},jumpToLatest=()=>{},notice=assert.fail
const make=eval(html.slice(html.indexOf('function recreateTaskButton'),html.indexOf('\n',html.indexOf('function taskCard(m)')))+'\ntaskCard')
async function test(){
 const card=make({task_id:'abc'}),actions=card.children[3].children
 await poll()
 assert.equal(actions.length,0)
 status='failed'
 await poll()
 assert.equal(actions[0].label,'Recreate')
 await Promise.all([actions[0].click(),actions[0].click()])
 assert.deepEqual(calls,[['recreate-failed-review',{project:'p',task:'abc',replace_review:false}]])
}
test().catch(e=>{console.error(e);process.exitCode=1})
