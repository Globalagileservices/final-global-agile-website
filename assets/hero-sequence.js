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
const api={poseAt,duration:4,frames};
if(typeof module==='object'&&module.exports)module.exports=api;
root.GASHeroSequence=api;
if(typeof document==='undefined')return;
const $=id=>document.getElementById(id),track=$('track'),scene=$('scene'),svg=$('handling'),video=$('source-video'),strip=$('strip'),letters=$('letters'),speed=$('speed'),truck=$('truck-pose'),loaded=$('loaded-container');
const cards=[...document.querySelectorAll('.card')],rims=[...document.querySelectorAll('.rim-sheen')],mobile=matchMedia('(max-width:767px), (orientation:portrait)'),reduced=matchMedia('(prefers-reduced-motion:reduce)');
const A=2.4;
let vw=innerWidth,vh=innerHeight,B=2,stripWidth=0,lettersWidth=0,w=1920,h=1080,top=0,target=0,service=0,lastY=scrollY,lastT=performance.now(),velocity=0,recSpeed=null;
function rect(id,r,show=true){const el=$(id);for(const [k,v] of Object.entries(r))el.setAttribute(k,v);el.setAttribute('visibility',show?'visible':'hidden')}
function composite(){
 // Use the displayed video's time, never the requested time, to prevent double trucks during seeking.
 const p=poseAt(video.currentTime||0,service,reduced.matches);
 rect('erase-road',{x:0,y:p.floor,width:1920,height:1080});
 rect('erase-chassis',p.chassis,p.present);rect('erase-cab',p.cab,p.present);rect('erase-container',p.container,p.loaded);
 truck.setAttribute('visibility',p.present?'visible':'hidden');loaded.setAttribute('visibility',p.loaded?'visible':'hidden');
 truck.setAttribute('transform',`translate(${p.x} ${p.y}) scale(${p.scale})`);
 rims.forEach(rim=>rim.setAttribute('transform',`rotate(${p.angle} 0 0)`));
 scene.style.setProperty('--edge-px',(top+p.floor*h/1080)+'px');scene.dataset.phase=p.phase;
}
function measure(){
 vw=innerWidth;vh=innerHeight;stripWidth=strip.scrollWidth;lettersWidth=letters.scrollWidth;B=((stripWidth+.45*vw)/vw)*1.1;track.style.height=((1+A+B)*vh)+'px';
 let left;if(mobile.matches){w=1.55*vw;h=w*1080/1920;left=vw*.5-w*.4;top=vh*.36-.448*h}else{const scale=Math.max(vw/1920,vh/1080);w=1920*scale;h=1080*scale;left=(vw-w)/2;top=(vh-h)/2}
 Object.assign(svg.style,{width:w+'px',height:h+'px',left:left+'px',top:top+'px'});composite();
}
function seek(){if(video.readyState>=1&&!video.seeking&&Math.abs(target-video.currentTime)>1/48){try{video.currentTime=target}catch(_){}}}
function draw(now){
 const y=clamp(scrollY-track.offsetTop,0,Math.max(0,track.offsetHeight-vh)),dt=Math.max(1,now-lastT),q=clamp(y/(A*vh));service=clamp((y-A*vh)/(B*vh));
 velocity=recSpeed===null?velocity+(clamp(Math.abs(y-lastY)/dt*30,0,99)-velocity)*.2:recSpeed;lastY=y;lastT=now;
 target=reduced.matches?4:q*4;seek();composite();
 scene.style.setProperty('--ph',q>=.94?'1':'0');speed.textContent=String(Math.round(velocity)).padStart(2,'0')+' KM/H';
 strip.style.transform=`translate3d(${vw-service*(stripWidth+.45*vw)}px,0,0)`;letters.style.transform=`translate3d(${vw-service*(lettersWidth+vw)}px,0,0)`;
 for(const card of cards){const rect=card.getBoundingClientRect();card.style.setProperty('--s',(clamp((.98-rect.left/vw)/.3,-.4,1.6)*100)+'%')}
 requestAnimationFrame(draw);
}
video.pause();video.addEventListener('play',()=>video.pause());
video.addEventListener('loadedmetadata',()=>{video.pause();seek();composite()});
video.addEventListener('seeked',()=>{composite();seek()});video.addEventListener('loadeddata',composite);
video.addEventListener('error',()=>{$('error').style.display='block'});
const sprite=new Image();sprite.onerror=()=>{$('error').style.display='block'};sprite.src='/assets/hero-truck-transparent.png';
addEventListener('resize',measure,{passive:true});if(document.fonts)document.fonts.ready.then(measure);
measure();requestAnimationFrame(draw);
if(new URLSearchParams(location.search).get('rec')==='1'){
 root.__recTime=(_video,t)=>{const p=clamp((t/11-.04)/.92),eased=p*p*(3-2*p);scrollTo(0,eased*(track.offsetHeight-vh));target=clamp(eased*(track.offsetHeight-vh)/(A*vh))*4;recSpeed=clamp(6*p*(1-p)*8,0,99);seek();composite();return target};
}
})(typeof window==='object'?window:globalThis);
