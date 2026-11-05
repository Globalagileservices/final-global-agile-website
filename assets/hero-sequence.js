/* Original forklift footage + alpha truck sprite. No white rectangle is composited. */
(function(root){
'use strict';
const frames=[[896,1033,288,235,222],[896,1034,284,234,224],[896,1034,280,234,224],[896,1034,278,234,224],[896,1034,275,234,221],[896,1034,272,234,222],[896,1034,268,234,224],[896,1034,266,234,222],[896,1034,264,234,222],[896,1034,260,234,222],[896,1034,258,234,222],[896,1034,254,234,222],[896,1034,250,234,222],[896,1034,246,234,224],[896,1034,244,234,224],[896,1034,242,234,224],[896,1034,240,234,224],[896,1034,238,234,224],[896,1034,238,234,224],[896,1034,238,234,222],[896,1034,239,233,223],[896,1034,238,233,224],[896,1034,238,233,224],[896,1036,240,227,224],[896,1034,240,222,224],[896,1006,232,276,230],[896,970,236,350,226],[896,1124,234,242,228],[896,1062,234,346,226],[896,993,226,457,236],[896,916,228,568,232],[896,838,228,674,232],[896,744,228,792,232],[896,656,224,894,234],[896,512,226,65,224],[895,412,224,1126,232],[895,308,228,1170,228],[895,284,224,1166,230],[895,250,226,1172,228],[895,244,226,1170,228],[895,244,226,1170,228],[895,236,226,1170,228],[895,234,226,1172,228],[895,234,226,1172,228],[895,234,228,1172,226],[895,234,228,1172,226],[895,234,228,1172,226],[895,234,228,1172,226],[895,236,228,1170,226],[895,236,228,1170,226],[895,234,232,1172,226],[895,234,238,1172,228],[895,234,252,1170,228],[895,234,271,1172,231],[895,234,292,1172,230],[895,234,308,1172,232],[895,233,324,1173,232],[895,234,362,1170,236],[895,234,395,1172,233],[895,234,426,1172,232],[895,234,504,1172,224],[895,234,526,1170,226],[895,234,544,1170,224],[895,234,558,1170,224],[895,234,570,1172,222],[895,234,586,1172,222],[895,234,586,1172,222],[895,234,586,1172,222],[895,234,586,1170,222],[895,234,586,1170,222],[895,234,586,1170,222],[895,234,586,1170,222],[895,234,586,1172,222],[891,236,580,1166,223],[882,238,576,1158,218],[869,240,566,1144,214],[852,248,558,1119,210],[833,252,542,1096,204],[811,256,526,1074,200],[788,260,511,1050,194],[762,266,496,1026,188],[733,274,468,986,182],[704,282,440,947,174],[676,290,414,907,165],[607,298,387,868,157],[573,302,367,843,153],[545,307,347,818,147],[520,311,327,793,143],[502,316,306,770,140],[488,316,303,766,139],[484,317,300,762,138],[484,317,296,759,137],[484,318,294,756,135],[485,318,294,756,135],[485,318,294,756,135],[485,318,294,756,135],[485,318,294,756,135]];
const clamp=(x,a=0,b=1)=>Math.max(a,Math.min(b,x));
const entry=[[0,2600],[1.15,2080],[1.25,1880],[1.3333,1650],[1.5,1305],[1.6667,765],[1.8333,350],[2,234]];
function interpolate(t){for(let i=1;i<entry.length;i++){if(t<=entry[i][0]){const [a,x]=entry[i-1],[b,y]=entry[i];return x+(y-x)*clamp((t-a)/(b-a))}}return 234}
function poseAt(time,serviceProgress=0,reduced=false){
 const t=clamp(time,0,4),i=clamp(Math.floor(t*24+.001),0,frames.length-1),[floor,cx,cy,cw,ch]=frames[i];
 const scale=t<=3?1172/1228:cw/1228,left=t<2?interpolate(t):t<=3?234:cx;
 const present=t>=1.2,loaded=t>=2.92,drive=reduced?0:Math.max(0,t-3)*45+serviceProgress*240;
 const angle=reduced?0:t<2?(234-left)*.35:t<3?0:(t-3)*250+serviceProgress*440;
 return {time:t,index:i,floor,scale,left,drive,angle,present,loaded,x:left-270*scale+drive,y:floor-670*scale,
  chassis:{x:left-24,y:floor-106*scale,width:2200,height:120*scale},
  cab:{x:left+1238*scale,y:floor-335*scale,width:1900,height:350*scale},
  container:{x:cx-7,y:cy-5,width:cw+14,height:ch+10},
  phase:t<1.2?'lift':t<2?'approach':t<2.92?'load':t<3.05?'release':'drive'};
}
// Subtract the old vehicle and road using positive rectangles. No XOR holes,
// foreignObject, SVG masks on video, canvas readback or per-pixel mobile work.
function visibleSourceRects(p){
 let kept=[{x:0,y:0,width:1920,height:p.floor}];
 const cuts=p.present?[p.chassis,p.cab]:[];if(p.loaded)cuts.push(p.container);
 for(const cut of cuts){const next=[];for(const r of kept){
  const x=Math.max(r.x,cut.x),y=Math.max(r.y,cut.y),right=Math.min(r.x+r.width,cut.x+cut.width),bottom=Math.min(r.y+r.height,cut.y+cut.height);
  if(x>=right||y>=bottom){next.push(r);continue;}
  if(y>r.y)next.push({x:r.x,y:r.y,width:r.width,height:y-r.y});
  if(bottom<r.y+r.height)next.push({x:r.x,y:bottom,width:r.width,height:r.y+r.height-bottom});
  if(x>r.x)next.push({x:r.x,y,width:x-r.x,height:bottom-y});
  if(right<r.x+r.width)next.push({x:right,y,width:r.x+r.width-right,height:bottom-y});
 }kept=next;}return kept;
}
function clipPathFor(p){return visibleSourceRects(p).map(r=>`M${r.x/1920} ${r.y/1080}h${r.width/1920}v${r.height/1080}h${-r.width/1920}Z`).join(' ')}
const api={poseAt,visibleSourceRects,clipPathFor,duration:4,frames};
if(typeof module==='object'&&module.exports)module.exports=api;
root.GASHeroSequence=api;
if(typeof document==='undefined')return;
const $=id=>document.getElementById(id),svg=$('truck-overlay'),scene=$('scene'),truck=$('truck-pose'),loaded=$('loaded-container'),cutout=$('footage-cutout');
const rims=[...document.querySelectorAll('.rim-sheen')],reduced=matchMedia('(prefers-reduced-motion:reduce)'),nativeVideo=$('handling');let clipTop=0,clipHeight=1080,displayedTime=0,lastService=0,targetRoadY=null;
api.layout=({w,h,left,top,roadY=null})=>{clipTop=top;clipHeight=h;targetRoadY=roadY;Object.assign(svg.style,{width:w+'px',height:h+'px',left:left+'px',top:top+'px'})};
api.frame=(_requestedTime,service=lastService)=>{
 lastService=service;const p=poseAt(displayedTime,service,reduced.matches);
 cutout.setAttribute('d',clipPathFor(p));
 truck.setAttribute('visibility',p.present?'visible':'hidden');loaded.setAttribute('visibility',p.loaded?'visible':'hidden');
 truck.setAttribute('transform',`translate(${p.x} ${p.y}) scale(${p.scale})`);
 rims.forEach(rim=>rim.setAttribute('transform',`rotate(${p.angle} 0 0)`));
 // On phones keep the road above the measured services panel throughout the sequence.
 const frameTop=targetRoadY===null?clipTop:targetRoadY-p.floor*clipHeight/1080;
 if(targetRoadY!==null){nativeVideo.style.top=frameTop+'px';svg.style.top=frameTop+'px'}
 scene.style.setProperty('--edge-px',(frameTop+p.floor*clipHeight/1080)+'px');scene.dataset.phase=p.phase;
};
// currentTime changes before a seeked frame is painted. Use the decoded media time.
if(typeof nativeVideo.requestVideoFrameCallback==='function'){
 const decoded=(_now,metadata)=>{displayedTime=metadata.mediaTime;api.frame();nativeVideo.requestVideoFrameCallback(decoded)};nativeVideo.requestVideoFrameCallback(decoded);
}else{
 const decoded=()=>{displayedTime=nativeVideo.currentTime;api.frame()};nativeVideo.addEventListener('seeked',decoded);nativeVideo.addEventListener('loadeddata',decoded);
}
const sprite=new Image();sprite.onerror=()=>{$('error').style.display='block'};sprite.src='/assets/hero-truck-transparent.png';
// A fresh homepage/reload must show the lift, not Chrome's saved end-of-hero position.
if(!location.hash){if(root.history)root.history.scrollRestoration='manual';scrollTo(0,0);addEventListener('pageshow',()=>scrollTo(0,0),{once:true})}
})(typeof window==='object'?window:globalThis);

// Extracted from gas-polsia-frontend-package.zip/index.html. Keep native HTML video.
if(typeof document!=='undefined'){

(()=>{'use strict';const A=2.4,clipLength=4.04;const $=id=>document.getElementById(id),track=$('track'),scene=$('scene'),video=$('handling'),strip=$('strip'),letters=$('letters'),speed=$('speed');const cards=[...document.querySelectorAll('.card')];const mobile=matchMedia('(max-width:767px), (orientation:portrait)');let vw=innerWidth,vh=innerHeight,B=2,stripWidth=0,lettersWidth=0,clipTop=0,clipHeight=0,cur=0,target=0,seeking=false,lastY=scrollY,lastT=performance.now(),velocity=0,record=false,recProgress=0,recSpeed=0;const clamp=(x,a=0,b=1)=>Math.max(a,Math.min(b,x));const src1080='/assets/hero-truck-blue-orange.mp4',src720='/assets/hero-truck-blue-orange.mp4';if(innerWidth<=900){$('source').src=src720;video.load()}video.pause();video.addEventListener('play',()=>video.pause());video.addEventListener('error',()=>$('error').style.display='block');video.addEventListener('seeking',()=>seeking=true);video.addEventListener('seeked',()=>{seeking=false;cur=video.currentTime;if(Math.abs(target-video.currentTime)>1/60)seek()});function seek(){if(!seeking&&video.readyState>=1&&Math.abs(target-video.currentTime)>1/60){try{video.currentTime=clamp(target,0,Math.max(0,(video.duration||clipLength)-1/48))}catch(e){}}}function measure(){vw=innerWidth;vh=innerHeight;stripWidth=strip.scrollWidth;lettersWidth=letters.scrollWidth;B=((stripWidth+.45*vw)/vw)*1.1;track.style.height=((1+A+B)*vh)+'px';let w,h,left,top,roadY=null;if(mobile.matches){w=1.55*vw;h=w*1080/1920;left=vw*.5-w*.4;top=vh*.36-.448*h;if(vw<=767){const stripTop=parseFloat(getComputedStyle(strip).top)||0,pill=document.querySelector('.pill'),bottomSpace=(pill?pill.offsetHeight:0)+44;roadY=Math.max(0,vh-stripTop-strip.offsetHeight-bottomSpace);top=roadY-.448*h}}else{const scale=Math.max(vw/1920,vh/1080);w=1920*scale;h=1080*scale;left=(vw-w)/2;top=(vh-h)/2}Object.assign(video.style,{width:w+'px',height:h+'px',left:left+'px',top:top+'px',objectFit:'fill'});clipTop=top;clipHeight=h;window.GASHeroSequence.layout({w,h,left,top,roadY});scene.style.setProperty('--edge-px',(top+.448*h)+'px')}function draw(now){const y=clamp(scrollY,0,Math.max(0,track.offsetHeight-vh)),dt=Math.max(1,now-lastT);if(!record){const instant=clamp(Math.abs(y-lastY)/dt/32,0,99);velocity+=(instant-velocity)*.2}else velocity=recSpeed;lastY=y;lastT=now;const q=clamp(y/(A*vh)),r=clamp((y-A*vh)/(B*vh));target=q*((video.duration&&Number.isFinite(video.duration)?video.duration:clipLength)-1/48);cur+=(target-cur)*.2;if(Math.abs(cur-target)<.0005)cur=target;if(!seeking&&Math.abs(cur-video.currentTime)>1/60&&video.readyState>=1){try{video.currentTime=cur}catch(e){}}scene.style.setProperty('--ph',q>=.94?'1':'0');speed.textContent=String(Math.round(velocity)).padStart(2,'0')+' KM/H';strip.style.transform=`translate3d(${vw-r*(stripWidth+.45*vw)}px,0,0)`;letters.style.transform=`translate3d(${vw-r*(lettersWidth+vw)}px,0,0)`;for(const card of cards){const rect=card.getBoundingClientRect();const s=clamp((.98-rect.left/vw)/.3,-.4,1.6)*100;card.style.setProperty('--s',s+'%')}window.GASHeroSequence.frame(video.currentTime,r);requestAnimationFrame(draw)}addEventListener('resize',measure,{passive:true});video.addEventListener('loadedmetadata',()=>{video.pause();seek()});measure();if(document.fonts)document.fonts.ready.then(measure);requestAnimationFrame(draw);
// Deterministic recorder interface: call __recTime(video, seconds) for each captured frame.
if(new URLSearchParams(location.search).get('rec')==='1'){record=true;const anim=document.createElement('div').animate([{opacity:0,offset:0},{opacity:0,offset:.04},{opacity:1,offset:.96,easing:'cubic-bezier(.4,.05,.55,.95)'},{opacity:1,offset:1}],{duration:11000,fill:'both'});anim.pause();window.__recTime=(v,t)=>{const x=clamp(t/11);const p=x<=.04?0:x>=.96?1:(x-.04)/.92;const eased=p*p*(3-2*p);const max=track.offsetHeight-vh;const y=eased*max;recSpeed=clamp(Math.abs((6*p*(1-p)/.92)*(max/11000))/32,0,99);scrollTo(0,y);const q=clamp(y/(A*vh));target=q*((video.duration||clipLength)-1/48);cur=target;if(video.readyState>=1&&!video.seeking)video.currentTime=target;anim.currentTime=clamp(t*1000,0,11000);return target};window.__recAnimation=anim}
})();

}
