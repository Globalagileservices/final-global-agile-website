'use strict';
// Run with: node tests/hero-scroll.cjs
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const html = fs.readFileSync(path.join(__dirname, '../index.html'), 'utf8');
const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)][0][1];
assert.equal((html.match(/class="rim-sheen"/g) || []).length, 5);
assert(!html.includes('<video'), 'Distorted video must not render');
assert(fs.existsSync(path.join(__dirname, '../assets/hero-truck-clean.png')));
for (const [width, height, portrait] of [[1440, 960, false], [430, 932, true]]) {
  const events = {}, frames = [], styles = () => ({setProperty(k,v){this[k]=v;}});
  const nodes = Object.fromEntries(['track','scene','handling','strip','letters','speed','error'].map(id => [id, {style:styles(),scrollWidth:3000,offsetTop:0}]));
  Object.defineProperty(nodes.track,'offsetHeight',{get(){return parseFloat(this.style.height)}});
  const rims = Array.from({length:5},()=>({setAttribute(k,v){this[k]=v;}}));
  const cards = [{style:styles(),getBoundingClientRect:()=>({left:width*.5})}];
  const reduced = {matches:false,addEventListener(k,fn){events.reduced=fn;}};
  const context = {document:{getElementById:id=>nodes[id],querySelectorAll:q=>q==='.card'?cards:rims},innerWidth:width,innerHeight:height,scrollY:0,performance:{now:()=>10},matchMedia:q=>q.includes('prefers-reduced')?reduced:{matches:portrait},requestAnimationFrame:fn=>{frames.push(fn);return frames.length},addEventListener:(k,fn)=>events[k]=fn,Image:class {},URLSearchParams,location:{search:''},window:{}};
  context.scrollTo=(_x,y)=>{context.scrollY=y;};
  vm.runInNewContext(script, context);
  let t=100;const flush=()=>{while(frames.length)frames.shift()(t+=16);};flush();
  const scroll=y=>{context.scrollY=y;events.scroll();flush();};
  scroll(400);const forward=rims[0].transform;
  assert.equal(forward,'rotate(280 0 0)');
  assert(rims.every(r=>r.transform===forward));
  flush();assert.equal(rims[0].transform,forward,'No idle movement');
  scroll(200);assert.equal(rims[0].transform,'rotate(140 0 0)');
  scroll(400);assert.equal(rims[0].transform,forward,'Same scroll restores identical lighting');
  reduced.matches=true;events.reduced();flush();assert.equal(rims[0].transform,'rotate(0 0 0)');
  assert.equal(nodes.handling.style.transform,'translate3d(0px,0,0)');
  assert.equal(parseFloat(nodes.handling.style.width),width*(portrait?1:.96));
  events.resize();flush();assert(Number.isFinite(parseFloat(nodes.scene.style['--edge-px'])));
  console.log(`PASS ${width}x${height}: five stable wheels, forward/reverse, stop, resize, reduced motion`);
}
