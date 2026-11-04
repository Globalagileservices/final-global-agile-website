(()=>{
'use strict';
const $=id=>document.getElementById(id);
const lookup=$('lookup-form'),account=$('account-form'),codeForm=$('code-form');
let busy=false,record=null,revision=0,resendAt=0;
function clearMessages(){ $('form-error').hidden=true;$('form-error').textContent='';$('form-status').textContent=''; }
function showError(message){$('form-error').textContent=message;$('form-error').hidden=false;}
function setBusy(value,message=''){
 busy=value; $('verify-button').disabled=value;$('account-button').disabled=value;
 $('change-dot').disabled=value;$('dot').disabled=value;$('company').disabled=value;
 $('email').disabled=value;$('password').disabled=value;$('confirm-button').disabled=value;
 $('edit-email').disabled=value;$('email-code').disabled=value;
 updateResend();$('form-status').textContent=message;
 $('lookup-panel').setAttribute('aria-busy',String(value));$('result-panel').setAttribute('aria-busy',String(value));$('code-panel').setAttribute('aria-busy',String(value));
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
function updateResend(){const wait=Math.max(0,Math.ceil((resendAt-Date.now())/1000));$('resend-button').disabled=busy||wait>0;$('resend-button').textContent=wait?'Resend code in '+wait+'s':'Resend code';}
setInterval(updateResend,1000);
function showCode(data){
 $('result-panel').hidden=true;$('lookup-panel').hidden=true;$('code-panel').hidden=false;
 $('code-copy').textContent='Enter the 6-digit code sent to '+data.email+'.';
 $('email-code').value='';$('password').value='';
 $('step-one').removeAttribute('aria-current');$('step-two').removeAttribute('aria-current');$('step-three').setAttribute('aria-current','step');
 resendAt=Date.now()+(data.resendAfter||60)*1000;updateResend();focusTitle('code-title');
}
function showSuccess(data){
 $('success-copy').textContent='Your account for '+data.businessName+' (DOT '+data.dotNumber+') is ready.';
 ['lookup-panel','result-panel','code-panel'].forEach(id=>$(id).hidden=true);$('success-panel').hidden=false;
 ['step-one','step-two','step-three'].forEach(id=>$(id).removeAttribute('aria-current'));
 $('password').value='';$('email-code').value='';focusTitle('success-title');
}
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
 clearMessages();setBusy(true,'Sending your verification code…');
 try{
  // Company and DOT are taken from the verified server-side record,
  // never from editable browser fields. Passwords are never stored in the browser.
  const data=await post('/api/carrier/accounts',{email:$('email').value.trim(),password:$('password').value});
  if(data.pending!==true)throw new Error('The verification email could not be confirmed. Please try again.');
  showCode(data);
 }catch(error){showError(error.message)}finally{setBusy(false)}
});
codeForm.addEventListener('submit',async event=>{
 event.preventDefault();if(busy||!codeForm.reportValidity())return;
 clearMessages();setBusy(true,'Verifying your email…');
 try{
  const data=await post('/api/carrier/confirm-email',{code:$('email-code').value.trim()});
  if(data.created!==true||data.emailVerified!==true)throw new Error('Your email could not be verified. Please try again.');
  showSuccess(data);
 }catch(error){showError(error.message)}finally{setBusy(false)}
});
$('resend-button').addEventListener('click',async()=>{
 if(busy||Date.now()<resendAt)return;clearMessages();setBusy(true,'Sending a new code…');
 try{const data=await post('/api/carrier/resend-code',{});resendAt=Date.now()+(data.resendAfter||60)*1000;$('email-code').value='';setBusy(false,'A new code has been sent. Use the latest code.');}
 catch(error){setBusy(false);showError(error.message)}
});
$('edit-email').addEventListener('click',()=>{
 if(busy)return;clearMessages();$('code-panel').hidden=true;$('step-three').removeAttribute('aria-current');
 if(record){$('result-panel').hidden=false;$('step-two').setAttribute('aria-current','step');$('email').focus();}
 else{$('lookup-panel').hidden=false;$('step-one').setAttribute('aria-current','step');$('dot').focus();}
});
// Restore an authenticated account after a page refresh. No code or password is cached.
fetch('/api/carrier/me',{credentials:'same-origin',cache:'no-store'}).then(response=>response.ok?response.json():null).then(data=>{if(data&&data.emailVerified)showSuccess(data)}).catch(()=>{});
})();
