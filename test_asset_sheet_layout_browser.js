/* Local Chromium mobile/desktop layout regression; only synthetic assets. */
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {chromium}=require('playwright');
const source=fs.readFileSync(process.argv[2]||__dirname+'/studio.html','utf8');
const css=[...source.matchAll(/<style(?:\s[^>]*)?>([\s\S]*?)<\/style>/g)].map(m=>m[1]).join('\n');
const svg='<svg xmlns="http://www.w3.org/2000/svg" width="640" height="360"><rect fill="#766a89" width="640" height="360"/></svg>';
const photo='data:image/svg+xml;base64,'+Buffer.from(svg).toString('base64');
const card=(i)=>'<button class="asset-sheet-tile" type="button"><span class="asset-sheet-thumb"><img src="'+photo+'" alt=""><span class="asset-sheet-check">✓</span></span><span class="asset-sheet-name">Synthetic asset '+i+'</span><span class="asset-sheet-project">This project</span></button>';
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
 try{
 for(const [w,h] of [[393,830],[360,680],[1000,800]]){
  const page=await browser.newPage({viewport:{width:w,height:h}});
  await page.setContent('<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1"><style>'+css+'</style><dialog id="directorAssets"><div class="asset-sheet-head"><div><h2>Select assets</h2><p class="caption">0 of 70 selected</p></div></div><div class="asset-sheet-tools"><input class="asset-sheet-search" placeholder="Search saved assets"><select class="asset-sheet-scope"><option>This project</option></select></div><div class="asset-sheet-tabs"><button>Images</button><button>Videos</button><button>Audio</button></div><div class="asset-sheet-grid"><button class="asset-sheet-upload">Upload</button>'+Array.from({length:45},(_,i)=>card(i)).join('')+'</div><div class="asset-sheet-foot"><p class="caption">Select references across categories.</p><button class="asset-sheet-apply">Apply</button></div></dialog>');
  await page.evaluate(()=>document.querySelector('dialog').showModal());
  await page.waitForTimeout(250);
  const sizes=await page.evaluate(()=>{
   const grid=document.querySelector('.asset-sheet-grid'),thumbs=[...grid.querySelectorAll('.asset-sheet-thumb')];
   return {scrollHeight:grid.scrollHeight,height:grid.clientHeight,thumbs:thumbs.map(x=>({w:x.getBoundingClientRect().width,h:x.getBoundingClientRect().height})),tiles:[...grid.querySelectorAll('.asset-sheet-tile')].map(x=>x.getBoundingClientRect().height)};
  });
  assert.ok(sizes.scrollHeight>sizes.height,'grid scrolls rather than squeezing rows');
  for(const z of sizes.thumbs){assert.ok(z.h>=z.w/1.16-2,JSON.stringify({w,h,z}));assert.ok(z.h>70,JSON.stringify({w,h,z}));}
  assert.ok(Math.max(...sizes.tiles)-Math.min(...sizes.tiles)<2,'all asset cards have equal height');
  await page.locator('.asset-sheet-tile').last().scrollIntoViewIfNeeded();
  assert.ok(await page.locator('.asset-sheet-grid').evaluate(el=>el.scrollTop>0),'last assets can scroll into view');
  console.log(w+'x'+h+': 45 full-sized cards; scrollable grid; thumbnail '+JSON.stringify(sizes.thumbs[0]));
  await page.close();
 }
 }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exit(1)});
