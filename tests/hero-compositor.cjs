'use strict';
const assert=require('node:assert/strict');
const {createFootageSurface,poseAt,footageCuts}=require('../assets/hero-sequence.js');
let draws=0,clears=[],output,inserted;
const pixels=new Uint8ClampedArray([255,255,255,255,244,244,244,255,20,140,160,255,0,0,0,255]);
const ctx={clearRect(...args){clears.push(args)},drawImage(){draws++},getImageData(){return {data:pixels.slice()}},putImageData(image){output=image.data}};
global.document={createElement:()=>({style:{},setAttribute(){},getContext:type=>type==='2d'?ctx:null})};
const video={style:{},readyState:2,parentNode:{insertBefore(canvas){inserted=canvas}},nextSibling:null};
const surface=createFootageSurface(video);assert(surface&&inserted);assert.equal(video.style.opacity,'0','Opaque native source never composites over the lettering');
surface.layout({width:'640px',height:'360px',left:'0px',top:'200px'});assert.equal(inserted.style.top,'200px');
const p=poseAt(2.6);surface.draw(p);assert.equal(draws,1);assert.equal(output[3],0,'Pure white is transparent');assert.equal(output[7],0,'Compressed white edges are transparent');assert.equal(output[11],255,'Teal forklift is retained');assert.equal(output[15],255,'Black machinery is retained');
assert(clears.some(r=>r[1]===p.floor&&r[2]===1920),'Road is removed');for(const cut of footageCuts(p))assert(clears.some(r=>r[0]===cut.x&&r[1]===cut.y&&r[2]===cut.width&&r[3]===cut.height),'Old truck and container are removed');
surface.draw(p);assert.equal(draws,1,'Idle frames do not repeat pixel processing');surface.draw(poseAt(2.5));assert.equal(draws,2,'Reverse scroll re-renders its decoded frame');
assert.equal(footageCuts(poseAt(.5))[0].width,0,'Initial forklift is never erased');
delete global.document;
console.log('PASS transparent video fallback: pure/compressed white removal, original teal retention, truck/container cuts, idle freeze and reverse frame update');

// Exercise the GPU path used on Chrome/Android, including interrupted contexts.
let uploads=0,gpuDraws=0,cuts,floor;
const gpu={createShader(){return {}},shaderSource(){},compileShader(){},getShaderParameter(){return true},
 createProgram(){return {}},attachShader(){},linkProgram(){},getProgramParameter(){return true},useProgram(){},
 createBuffer(){return {}},bindBuffer(){},bufferData(){},getAttribLocation(){return 0},enableVertexAttribArray(){},vertexAttribPointer(){},
 createTexture(){return {}},bindTexture(){},texParameteri(){},getUniformLocation(_p,name){return name},uniform1i(){},clearColor(){},viewport(){},clear(){},
 texImage2D(){uploads++},uniform1f(_u,value){floor=value},uniform4fv(_u,value){cuts=Array.from(value)},drawArrays(){gpuDraws++}};
const gpuEvents={};let gpuCanvas;
global.document={createElement:()=>gpuCanvas={style:{},setAttribute(){},getContext:type=>type==='webgl'?gpu:null,
 addEventListener(name,fn){gpuEvents[name]=fn},remove(){}}};
const gpuSurface=createFootageSurface(video);gpuSurface.draw(p);
assert.equal(uploads,1);assert.equal(gpuDraws,1);assert.equal(floor,p.floor);
assert.deepEqual(cuts,Array.from(new Float32Array(footageCuts(p).flatMap(r=>[r.x,r.y,r.width,r.height]))));
gpuSurface.draw(p);assert.equal(uploads,1,'Idle GPU frames reuse the decoded texture');
gpuSurface.draw(poseAt(2.5));assert.equal(uploads,2,'Reverse scrubbing uploads its decoded frame');
let prevented=false;gpuEvents.webglcontextlost({preventDefault(){prevented=true}});
gpuSurface.draw(p);assert(prevented);assert.equal(uploads,2,'Lost GPU contexts do not receive stale texture uploads');
let restored=false;video.dispatchEvent=event=>{restored=event.type==='hero-context-restored'};
gpuEvents.webglcontextrestored();assert(restored,'Restoration requests a fresh renderer');
delete global.document;
console.log('PASS GPU compositor: source upload, matching masks, idle/reverse updates and context-loss recovery');
