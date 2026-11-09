'use strict';
// Run with: node tests/workflow-scroll.cjs
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../assets/workflow.js'),'utf8');
for(const [width,height] of [[320,640],[430,860],[1440,960]]){
 const queue=[],events={},observed=[],make=()=>({style:{},attrs:{},inert:false,setAttribute(k,v){this.attrs[k]=v},classList:{toggle(){}}});
 const cards=Array.from({length:8},make),fills=Array.from({length:8},make),track=make(),pin=make(),gallery=make(),label=make(),count=make(),live=make(),bar=make(),hero=make();
 let heroHeight=height*6.4,observerCallback;
 const nodes={'.gas-track':track,'.gas-pin':pin,'.gas-gallery':gallery,'.gas-current-label':label,'.gas-current-count':count,'.gas-live':live,'.gas-segments':bar};
 const root={querySelector:q=>nodes[q],querySelectorAll:q=>q==='.gas-document'?cards:fills};
 const reduced={matches:false,addEventListener(k,f){this[k]=f}};
 const win={scrollY:0,matchMedia:()=>reduced,requestAnimationFrame:f=>{queue.push(f);return queue.length},addEventListener:(k,f)=>events[k]=f,scrollTo(){throw Error('Workflow must never move the page or restart the hero')}};
 Object.defineProperty(win,'history',{get(){throw Error('Workflow must not change hero scroll restoration')}});
 track.getBoundingClientRect=()=>({top:heroHeight-win.scrollY});pin.getBoundingClientRect=()=>({height});gallery.getBoundingClientRect=()=>({width});
 class ResizeObserver{constructor(cb){observerCallback=cb}observe(node){observed.push(node)}}win.ResizeObserver=ResizeObserver;
 const context={document:{getElementById:id=>id==='gas-workflow-preview'?root:id==='track'?hero:null,documentElement:{scrollTop:0}},window:win,ResizeObserver};
 vm.runInNewContext(source,context);
 const flush=()=>{let n=0;while(queue.length){assert(++n<300,'Animation must settle');queue.shift()()}};
 const step=Math.max(340,height*.84),scroll=y=>{win.scrollY=y;events.scroll();flush()};
 const x=()=>Number(cards[0].style.transform.match(/-50% \+ ([\d.-]+)px/)[1]);
 flush();assert.equal(count.textContent,'01 / 08');assert.equal(x(),0);assert(observed.includes(hero),'Hero layout changes must refresh the section offset');
 scroll(heroHeight-1);assert.equal(x(),0);assert.equal(queue.length,0,'Do not animate while the earlier hero is scrolling');
 scroll(heroHeight);assert.equal(count.textContent,'01 / 08');
 scroll(heroHeight+2*step);const forward=x();assert(forward>0,'Down scroll moves cards right');assert.equal(count.textContent,'03 / 08');assert(!cards[2].inert);assert(cards[0].inert);
 scroll(heroHeight+step);assert(x()<forward,'Up scroll moves cards left');assert.equal(count.textContent,'02 / 08');
 scroll(heroHeight+7*step);assert.equal(count.textContent,'08 / 08');assert.equal(bar.attrs['aria-valuenow'],'8');
 assert.equal(parseFloat(track.style.height),height+7*step,'Sticky containment must end after the last card');
 const before=cards[7].style.transform;scroll(heroHeight+7*step+200);assert.equal(cards[7].style.transform.replace(/-0\.000/g,'0.000'),before.replace(/-0\.000/g,'0.000'),'The page can continue below the finished workflow');assert.equal(count.textContent,'08 / 08');
 scroll(0);assert.equal(count.textContent,'01 / 08');assert.equal(x(),0);
 scroll(heroHeight+3*step);heroHeight+=height;observerCallback();flush();assert.equal(count.textContent,'03 / 08','Refresh offset when the preceding hero changes height');
 reduced.matches=true;reduced.change();flush();assert(cards[0].style.transform.includes('rotate(0.000deg)'));
 const rest=cards[0].style.transform;flush();assert.equal(cards[0].style.transform,rest);assert.equal(queue.length,0);
 events.pageshow();flush();assert.equal(cards[0].style.transform,rest,'Restoring a page must not reset the hero or workflow');
 console.log(`PASS ${width}x${height}: hero handoff, vertical/reverse motion, final-card release, offset refresh, reduced motion and idle freeze`);
}
vm.runInNewContext(source,{document:{getElementById:()=>null}});
