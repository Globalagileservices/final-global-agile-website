/* Decorative effect follows the existing scroll position; never seeks video or sets scroll. */
(()=>{'use strict';
const word=document.querySelector('.dispatch-wordmark'),rig=document.querySelector('.dispatch-rig'),scene=document.getElementById('scene'),track=document.getElementById('track');
if(!word||!rig||!scene||!track)return;
const reduce=matchMedia('(prefers-reduced-motion: reduce)'),clamp=x=>Math.max(0,Math.min(1,x));let scheduled=false;
function draw(){scheduled=false;const vh=scene.clientHeight||innerHeight,start=track.offsetTop+2.4*vh,run=Math.max(1,track.offsetHeight-vh-2.4*vh),p=clamp((scrollY-start)/run),font=parseFloat(getComputedStyle(word).fontSize)||100;
word.style.setProperty('--link-joint',(rig.offsetWidth-.075*font)+'px');
word.style.setProperty('--link-tilt',reduce.matches?'0deg':(4-6*p).toFixed(3)+'deg');
word.style.setProperty('--link-shine',reduce.matches?'85%':(85-70*p).toFixed(3)+'%');
const pulse=clamp((p-.15)/.65);word.style.setProperty('--link-pulse',String(18-148*pulse));word.style.setProperty('--link-pulse-opacity',reduce.matches||p<=.15||p>=.8?'0':'1');}
function schedule(){if(!scheduled){scheduled=true;requestAnimationFrame(draw)}}
addEventListener('scroll',schedule,{passive:true});addEventListener('resize',schedule,{passive:true});reduce.addEventListener('change',schedule);if(document.fonts)document.fonts.ready.then(schedule);schedule();
})();
