/* Checkout must wait for a committed acceptance, including failure and retry. */
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
class Element{constructor(tag){this.tag=tag;this.children=[];this.events={};this.style={};this.open=true}append(...nodes){this.children.push(...nodes)}replaceChildren(){this.children=[]}addEventListener(event,fn){this.events[event]=fn}setAttribute(){}querySelector(){return new Element('button')}close(){}focus(){}reportValidity(){return true}}
(async()=>{
 const ids=['pay-invoice-dialog','dispatch-menu','pay-invoice-form','pay-invoice-error','pay-invoice-result'];
 const elements=Object.fromEntries(ids.map(id=>[id,new Element(id)]));
 const form=elements['pay-invoice-form'];form.reportValidity=()=>true;form.elements={invoiceNumber:{value:'INV-1'}};
 const navigations=[],requests=[];let mode='fail';
 const checkout='https://app.trygoflex.com/invoice/checkout/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee';
 const context={document:{getElementById:id=>elements[id],querySelectorAll:()=>[],createElement:tag=>new Element(tag),createTextNode:text=>({textContent:text}),body:{style:{}}},window:{location:{assign:url=>navigations.push(url)}},AbortController,URL,Intl,setTimeout,clearTimeout,
 fetch:async(path,options)=>{requests.push({path,data:JSON.parse(options.body)});if(path.endsWith('/lookup'))return {ok:true,json:async()=>({invoiceNumber:'INV-1',amountCents:2500,currency:'USD',acceptanceToken:'opaque-token',policyVersion:'NRP-example'})};return mode==='fail'?{ok:false,json:async()=>({error:'Unable to save acceptance.'})}:{ok:true,json:async()=>({checkoutUrl:checkout,acceptanceId:'record-id'})}}};
 vm.runInNewContext(fs.readFileSync('assets/pay-invoice.js','utf8'),context);
 async function lookup(){await form.events.submit({preventDefault(){}});const children=elements['pay-invoice-result'].children;return {first:children.find(n=>n.className==='pi-names').children[0].children[0],last:children.find(n=>n.className==='pi-names').children[1].children[0],checkbox:children.find(n=>n.className==='pi-consent').children[0],pay:children.find(n=>n.tag==='button')}}
 let {checkbox,pay,first,last}=await lookup();assert.equal(checkbox.disabled,true);assert.equal(pay.disabled,true);await pay.events.click();assert.equal(requests.length,1);assert.equal(navigations.length,0);
 first.value='Fahad';first.events.input();assert.equal(checkbox.disabled,true);last.value='Ghauri';last.events.input();assert.equal(checkbox.disabled,false);checkbox.checked=true;checkbox.events.change();assert.equal(pay.disabled,false);await pay.events.click();assert.equal(navigations.length,0);assert.equal(elements['pay-invoice-error'].hidden,false);assert.equal(pay.disabled,false);
 mode='ok';await pay.events.click();assert.deepEqual(requests.at(-1),{path:'/api/invoices/accept-policy',data:{acceptanceToken:'opaque-token',accepted:true,firstName:'Fahad',lastName:'Ghauri'}});assert.deepEqual(navigations,[checkout]);first.value='Other';first.events.input();assert.equal(checkbox.checked,false);assert.equal(pay.disabled,true);
 ({checkbox,pay}=await lookup());assert.equal(checkbox.checked,false);assert.equal(pay.disabled,true);
 console.log('PASS checkout blocked without consent or failed save; retry navigates only after success; fresh lookup resets consent');
})().catch(error=>{console.error(error);process.exitCode=1});
