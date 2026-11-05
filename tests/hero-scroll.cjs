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
assert(html.includes('id="source-video"'),'Original footage must remain mounted');assert(html.includes('id="footage-mask"'));assert(!html.includes('href="/assets/hero-truck-clean.png"'),'Opaque image must never render');
console.log('PASS all 97 source frames: lift, approach, load, release, drive, stable wheels and reverse timeline');
for(const [width,height,portrait] of [[1440,960,false],[430,932,true]]){
 const events={},queue=[],styles=()=>({setProperty(k,v){this[k]=v}});
 const ids=['track','scene','handling','source-video','strip','letters','speed','error','truck-pose','loaded-container','erase-road','erase-chassis','erase-cab','erase-container'];
 const nodes=Object.fromEntries(ids.map(id=>[id,{style:styles(),dataset:{},attrs:{},scrollWidth:3000,offsetTop:0,setAttribute(k,v){this.attrs[k]=String(v)}}]));
 Object.defineProperty(nodes.track,'offsetHeight',{get(){return parseFloat(this.style.height)}});
 const video=nodes['source-video'];Object.assign(video,{_time:0,seeking:false,readyState:2,pause(){},addEventListener(k,fn){events['video:'+k]=fn}});
 Object.defineProperty(video,'currentTime',{get(){return this._time},set(value){this.requested=value;this.seeking=true}});
 const rims=Array.from({length:5},()=>({setAttribute(k,v){this[k]=v}})),cards=[{style:styles(),getBoundingClientRect:()=>({left:width/2})}];
 const reduced={matches:false},context={document:{getElementById:id=>nodes[id],querySelectorAll:q=>q==='.card'?cards:rims},innerWidth:width,innerHeight:height,scrollY:0,performance:{now:()=>0},matchMedia:q=>q.includes('prefers-reduced')?reduced:{matches:portrait},requestAnimationFrame:fn=>{queue.push(fn);return queue.length},addEventListener:(k,fn)=>events[k]=fn,Image:class{},URLSearchParams,location:{search:''},window:{}};
 context.scrollTo=(_x,y)=>context.scrollY=y;vm.runInNewContext(source,context);
 let now=0;const tick=()=>queue.shift()(now+=16),commit=()=>{if(video.seeking){video._time=video.requested;video.seeking=false;events['video:seeked']()}};
 const go=t=>{context.scrollY=t/4*2.4*height;tick();commit();tick()};
 tick();const initial=nodes['truck-pose'].attrs.transform;
 context.scrollY=2.5/4*2.4*height;tick();assert.equal(nodes['truck-pose'].attrs.transform,initial,'Overlay waits for the displayed source frame');commit();tick();assert.equal(nodes.scene.dataset.phase,'load');assert.equal(nodes['loaded-container'].attrs.visibility,'hidden');
 go(4);assert.equal(nodes.scene.dataset.phase,'drive');assert.equal(nodes['loaded-container'].attrs.visibility,'visible');assert.equal(nodes['truck-pose'].attrs.visibility,'visible');
 const stopped=nodes['truck-pose'].attrs.transform,angle=rims[0].transform;tick();assert.equal(nodes['truck-pose'].attrs.transform,stopped);assert.equal(rims[0].transform,angle,'No idle rotation');
 go(.5);assert.equal(nodes.scene.dataset.phase,'lift');assert.equal(nodes['truck-pose'].attrs.visibility,'hidden');assert.equal(nodes['erase-chassis'].attrs.visibility,'hidden');
 go(4);assert.equal(nodes['truck-pose'].attrs.transform,stopped,'Reversing and returning restores the same pose');
 reduced.matches=true;tick();commit();tick();assert.equal(rims[0].transform,'rotate(0 0 0)');events.resize();assert(Number.isFinite(parseFloat(nodes.scene.style['--edge-px'])));
 console.log(`PASS ${width}x${height}: real controller seek synchronization, reverse, stop, resize and reduced motion`);
}
