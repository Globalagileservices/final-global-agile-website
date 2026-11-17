/* Approved workflow preview: native page scroll after the existing hero. */
(()=>{
  'use strict';
  const root=document.getElementById('gas-workflow-preview');
  if(!root)return;
  const track=root.querySelector('.gas-track'),pin=root.querySelector('.gas-pin'),gallery=root.querySelector('.gas-gallery');
  const cards=Array.from(root.querySelectorAll('.gas-document')),fills=Array.from(root.querySelectorAll('.gas-segment span'));
  const label=root.querySelector('.gas-current-label'),count=root.querySelector('.gas-current-count'),live=root.querySelector('.gas-live'),bar=root.querySelector('.gas-segments');
  const labels=['Negotiation','Carrier approval','Load booking','Pickup & BOL','Delivery & POD','Factoring route','Carrier payment','RIG dispatch fee'];
  const reduced=window.matchMedia?window.matchMedia('(prefers-reduced-motion:reduce)'):{matches:false};
  let current=0,target=0,stepPixels=550,cardWidth=300,gap=342,width=736,active=-1,raf=0,trackTop=0;
  const clamp=(n,a,b)=>Math.max(a,Math.min(b,n));
  const pageY=()=>window.scrollY||document.documentElement.scrollTop||0;
  function draw(){
    const index=clamp(Math.round(current),0,cards.length-1);
    cards.forEach((card,i)=>{
      const distance=(current-i)*gap,relative=distance/gap;
      const angle=reduced.matches?0:-Math.atan2(distance,1300)*180/Math.PI;
      const arc=reduced.matches?0:Math.min(Math.abs(relative),2.3)**2*13;
      const scale=1-Math.min(Math.abs(relative)*.065,.16);
      card.style.transform='translate3d(calc(-50% + '+distance.toFixed(3)+'px),calc(-50% + '+arc.toFixed(3)+'px),0) rotate('+angle.toFixed(3)+'deg) scale('+scale.toFixed(4)+')';
      card.style.zIndex=String(100-Math.round(Math.abs(relative)*10));
      card.style.visibility=Math.abs(distance)>width/2+cardWidth?'hidden':'visible';
      card.style.opacity=String(1-Math.min(Math.abs(relative)*.11,.3));
      if(index!==active){card.classList.toggle('is-active',i===index);card.setAttribute('aria-hidden',String(i!==index));card.inert=i!==index;}
    });
    fills.forEach((fill,i)=>{fill.style.transform='scaleX('+clamp(current-i+1,0,1)+')';});
    if(index!==active){active=index;label.textContent=labels[index].toUpperCase();count.textContent=String(index+1).padStart(2,'0')+' / 08';bar.setAttribute('aria-valuenow',String(index+1));live.textContent='Step '+(index+1)+' of 8: '+labels[index];}
  }
  function animate(){
    raf=0;
    current=reduced.matches?target:current+(target-current)*.14;
    if(Math.abs(target-current)<.0007)current=target;
    draw();
    if(current!==target)raf=window.requestAnimationFrame(animate);
  }
  function schedule(){if(!raf)raf=window.requestAnimationFrame(animate);}
  function sync(){
    const progress=clamp((pageY()-trackTop)/stepPixels,0,cards.length-1);
    if(progress===target&&current===target)return;
    target=progress;schedule();
  }
  function measure(){
    width=gallery.getBoundingClientRect().width;
    cardWidth=Math.min(300,Math.max(220,width-48));gap=cardWidth+42;
    cards.forEach(card=>{card.style.width=cardWidth+'px';});
    const height=pin.getBoundingClientRect().height;
    stepPixels=Math.max(340,height*.84);
    track.style.height=(height+stepPixels*(cards.length-1))+'px';
    trackTop=track.getBoundingClientRect().top+pageY();
    sync();draw();
  }
  window.addEventListener('scroll',sync,{passive:true});
  window.addEventListener('resize',measure,{passive:true});
  window.addEventListener('pageshow',measure);
  if(reduced.addEventListener)reduced.addEventListener('change',schedule);
  else if(reduced.addListener)reduced.addListener(schedule);
  if(window.ResizeObserver){
    const observer=new ResizeObserver(measure);observer.observe(gallery);observer.observe(pin);
    // The hero computes its own height. Observe it without changing its code,
    // timing, styles, media or scroll state, so the workflow offset stays correct.
    const hero=document.getElementById('track');if(hero)observer.observe(hero);
  }
  if(document.fonts&&document.fonts.ready)document.fonts.ready.then(measure);
  measure();current=target;draw();
})();
