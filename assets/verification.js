(()=>{
'use strict';
const $=id=>document.getElementById(id);
const lookup=$('lookup-form'),account=$('account-form');
let busy=false,record=null,revision=0;
function clearMessages(){ $('form-error').hidden=true;$('form-error').textContent='';$('form-status').textContent=''; }
function showError(message){$('form-error').textContent=message;$('form-error').hidden=false;}
function setBusy(value,message=''){
 busy=value; $('verify-button').disabled=value;$('account-button').disabled=value;
 $('change-dot').disabled=value;$('dot').disabled=value;$('company').disabled=value;
 $('email').disabled=value;$('form-status').textContent=message;
 $('lookup-panel').setAttribute('aria-busy',String(value));$('result-panel').setAttribute('aria-busy',String(value));
}
async function post(path,body){
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),30000);
 try{
  const response=await fetch(path,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:controller.signal});
  let data;try{data=await response.json()}catch{throw new Error('Start the website with python server.py, then try again.')}
  if(!response.ok)throw new Error(data.error||'The request could not be completed. Please try again.');
  return data;
 }catch(error){
  if(error.name==='AbortError')throw new Error('The request took too long. Please try again.');
  if(error instanceof TypeError)throw new Error('Unable to reach the server. Check your connection and try again.');
  throw error;
 }finally{clearTimeout(timer)}
}
function focusTitle(id){$(id).focus({preventScroll:true});$(id).scrollIntoView({block:'start',behavior:'instant'});}
lookup.addEventListener('submit',async event=>{
 event.preventDefault();if(busy||!lookup.reportValidity())return;
 clearMessages();record=null;const current=++revision;
 setBusy(true,'Looking up your carrier record…');
 try{
  const data=await post('/api/carrier/verify',{dotNumber:$('dot').value.trim(),companyName:$('company').value.trim()});
  const found=data.carrier;
  if(!found||typeof found.businessName!=='string'||!found.businessName||found.dotNumber!==$('dot').value.trim())throw new Error('The carrier lookup returned an incomplete record. Please try again.');
  if(current!==revision)return;record=found;
  $('result-dot').textContent=found.dotNumber;$('result-mc').textContent=found.mcNumber||'Not listed';$('result-address').textContent=found.address||'Not listed';
  $('account-company').value=found.businessName;$('account-dot').value=found.dotNumber;
  $('lookup-panel').hidden=true;$('result-panel').hidden=false;
  $('step-one').removeAttribute('aria-current');$('step-two').setAttribute('aria-current','step');
  focusTitle('result-title');
 }catch(error){showError(error.message)}finally{setBusy(false)}
});
$('change-dot').addEventListener('click',()=>{
 if(busy)return;revision++;record=null;clearMessages();
 $('result-panel').hidden=true;$('lookup-panel').hidden=false;
 $('step-two').removeAttribute('aria-current');$('step-one').setAttribute('aria-current','step');$('dot').focus();
});
account.addEventListener('submit',async event=>{
 event.preventDefault();if(busy||!record||!account.reportValidity())return;
 clearMessages();setBusy(true,'Creating your account…');
 try{
  // Company and DOT are taken from the verified server-side record,
  // never from editable browser fields. Only email is submitted here.
  const data=await post('/api/carrier/accounts',{email:$('email').value.trim()});
  if(data.created!==true)throw new Error('Your account could not be confirmed. Please try again.');
  $('success-copy').textContent='Your account for '+data.businessName+' (DOT '+data.dotNumber+') has been created.';
  $('result-panel').hidden=true;$('success-panel').hidden=false;
  $('step-two').removeAttribute('aria-current');focusTitle('success-title');
 }catch(error){showError(error.message)}finally{setBusy(false)}
});
})();
