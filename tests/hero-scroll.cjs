'use strict';
// node tests/hero-scroll.cjs: timeline and real controller tests without dependencies.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const base=path.join(__dirname,'..'),source=fs.readFileSync(path.join(base,'assets/hero-sequence.js'),'utf8'),html=fs.readFileSync(path.join(base,'index.html'),'utf8');
const {poseAt,frames}=require('../assets/hero-sequence.js');
assert.equal(frames.length,97);
assert.equal(poseAt(.5).phase,'lift');assert.equal(poseAt(1.5).phase,'approach');assert.equal(poseAt(2.5).phase,'load');assert.equal(poseAt(3).phase,'release');assert.equal(poseAt(4).phase,'drive');
assert(!poseAt(.5).present);assert(poseAt(1.5).present);assert(!poseAt(2.5).loaded);assert(poseAt(3).loaded);
assert.equal(poseAt(2.5).angle,0,'Parked truck wheels stop while loading');
assert(poseAt(4,.8).drive>poseAt(4,.2).drive);assert.notEqual(poseAt(4,.8).angle,poseAt(4,.2).angle);
assert.equal(poseAt(4,.8,true).angle,0);assert.equal(poseAt(4,.8,true).drive,0);
for(let i=0;i<frames.length;i++){const p=poseAt(i/24);for(const k of ['x','y','floor','scale','left','drive','angle'])assert(Number.isFinite(p[k]),k);assert(p.scale>0);assert(Math.abs(p.y+670*p.scale-p.floor)<.00001,'Tire baseline follows road');assert.deepEqual(poseAt(i/24),p,'Absolute scroll is reversible');}
assert.equal((html.match(/class="rim-sheen"/g)||[]).length,5);
assert(html.includes('<video id="handling"'),'ZIP native video must remain mounted');assert(!html.includes('foreignObject'));assert(html.includes('id="footage-clip"'));assert(!html.includes('href="/assets/hero-truck-clean.png"'),'Opaque image must never render');
console.log('PASS all 97 source frames: lift, approach, load, release, drive, stable wheels and reverse timeline');

const {visibleSourceRects,clipPathFor}=require('../assets/hero-sequence.js');
const visible=(rects,x,y)=>rects.some(r=>x>=r.x&&x<r.x+r.width&&y>=r.y&&y<r.y+r.height);
for(let i=0;i<97;i++){const p=poseAt(i/24),rects=visibleSourceRects(p);assert(rects.length);for(const r of rects){assert(r.x>=0&&r.y>=0&&r.width>0&&r.height>0);assert(r.x+r.width<=1920.001&&r.y+r.height<=1080.001);}assert(!visible(rects,10,p.floor+2));assert(!clipPathFor(p).includes('NaN'));}
assert(visible(visibleSourceRects(poseAt(.5)),500,500),'Forklift boom remains visible');
assert(!visible(visibleSourceRects(poseAt(2.5)),500,850),'Old deformed wheel is removed');
console.log('PASS native video clip: forklift retained, old truck removed, normalized source rectangles valid');
for(const [width,height,portrait,modern] of [[1440,960,false,false],[430,932,true,true],[390,844,true,true],[360,740,true,true]]){
 const events={},queue=[],decoded=[],styles=()=>({setProperty(k,v){this[k]=v}});
 const ids=['track','scene','handling','source','truck-overlay','strip','letters','speed','error','truck-pose','loaded-container','footage-cutout'];
 const nodes=Object.fromEntries(ids.map(id=>[id,{style:styles(),dataset:{},attrs:{},scrollWidth:3000,offsetHeight:310,offsetTop:0,setAttribute(k,v){this.attrs[k]=String(v)}}]));
 Object.defineProperty(nodes.track,'offsetHeight',{get(){return parseFloat(this.style.height)}});
 const on=(k,fn)=>(events[k]??=[]).push(fn),emit=k=>(events[k]||[]).forEach(fn=>fn());
 const video=nodes.handling;Object.assign(video,{_time:0,seeking:false,readyState:2,duration:97/24,pause(){},load(){},addEventListener:(k,fn)=>on('video:'+k,fn)});
 Object.defineProperty(video,'currentTime',{get(){return this._time},set(value){this._time=value;this.requested=value;this.seeking=true;emit('video:seeking')}});
 if(modern)video.requestVideoFrameCallback=fn=>{decoded.push(fn);return decoded.length};
 const rims=Array.from({length:5},()=>({setAttribute(k,v){this[k]=v}})),cards=[{style:styles(),getBoundingClientRect:()=>({left:width/2})}];
 const reduced={matches:false},context={document:{getElementById:id=>nodes[id],querySelectorAll:q=>q==='.card'?cards:rims,querySelector:q=>q==='.pill'?{offsetHeight:34}:null},getComputedStyle:()=>({top:portrait?'44px':'76px'}),innerWidth:width,innerHeight:height,scrollY:1500,performance:{now:()=>0},matchMedia:q=>q.includes('prefers-reduced')?reduced:{matches:portrait},requestAnimationFrame:fn=>{queue.push(fn);return queue.length},addEventListener:on,Image:class{},URLSearchParams,location:{search:'',hash:''},window:{history:{}}};
 context.scrollTo=(_x,y)=>context.scrollY=y;vm.runInNewContext(source,context);
 assert.equal(context.scrollY,0,'Reload resets saved end-of-hero scroll');assert.equal(context.window.history.scrollRestoration,'manual');
 let now=0;const tick=()=>queue.shift()(now+=16),commit=()=>{let count=0;while(video.seeking){assert(++count<10);video.seeking=false;if(modern)decoded.shift()(now,{mediaTime:video.currentTime});emit('video:seeked')}};
 const end=video.duration-1/48,go=t=>{context.scrollY=t/end*2.4*height;tick();commit();tick();commit()};
 const checkLayout=()=>{const edge=parseFloat(nodes.scene.style['--edge-px']);if(portrait){assert.equal(edge,height-44-310-34-44,'Road reserves only card panel plus its padding');assert.equal(video.style.top,nodes['truck-overlay'].style.top,'Video and transparent sprite stay aligned');}else{const scale=Math.max(width/1920,height/1080);const expected=(height-1080*scale)/2+poseAt(video.currentTime).floor*scale;assert(Math.abs(edge-expected)<1e-6,'Desktop road geometry stays unchanged');}};
 tick();checkLayout();assert.equal(nodes.scene.dataset.phase,'lift');assert.equal(nodes['truck-pose'].attrs.visibility,'hidden');
 context.scrollY=2.5/end*2.4*height;tick();assert.equal(nodes.scene.dataset.phase,'lift','Changing currentTime must not skip ahead of the decoded video frame');commit();tick();commit();assert.equal(nodes.scene.dataset.phase,'load');assert.equal(nodes['loaded-container'].attrs.visibility,'visible','Same cargo surface is already visible during lowering');
 go(end);assert.equal(nodes.scene.dataset.phase,'drive');assert.equal(nodes['loaded-container'].attrs.visibility,'visible');checkLayout();
 const stopped=nodes['truck-pose'].attrs.transform,angle=rims[0].transform;tick();assert.equal(nodes['truck-pose'].attrs.transform,stopped);assert.equal(rims[0].transform,angle,'No idle rotation');
 go(.5);assert.equal(nodes.scene.dataset.phase,'lift');assert.equal(nodes['truck-pose'].attrs.visibility,'hidden');checkLayout();
 go(end);assert.equal(nodes['truck-pose'].attrs.transform,stopped,'Reverse and return restores pose');
 reduced.matches=true;tick();assert.equal(rims[0].transform,'rotate(0 0 0)');emit('resize');assert(Number.isFinite(parseFloat(nodes.scene.style['--edge-px'])));
 context.scrollY=1500;emit('pageshow');assert.equal(context.scrollY,0);
 console.log(`PASS ${width}x${height}: original ZIP controller, native video, ${modern?'decoded-frame':'seeked'} synchronization, reload, reverse, stop and resize`);
}
