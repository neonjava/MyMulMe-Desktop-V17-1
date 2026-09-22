(()=>{'use strict';
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const state={mode:'',challenge:null,frames:[],stream:null,step:0,poseTimer:null,checking:false};
const views=$$('.view');
function show(id){views.forEach(v=>v.classList.toggle('active',v.id===id));scrollTo(0,0)}
async function api(url,options={}){const r=await fetch(url,{credentials:'same-origin',...options});let data={};try{data=await r.json()}catch{}if(!r.ok)throw new Error(data.detail||'Request failed');return data}
function notice(el,msg,error=false){el.hidden=false;el.textContent=msg;el.classList.toggle('error',error)}
$$('[data-back],[data-home]').forEach(b=>b.onclick=()=>{stopCamera();show('landing')});
$('[data-open="privacy"]').onclick=()=>$('#privacyDialog').showModal();
$('#registerBtn').onclick=()=>show('register');
$('#loginBtn').onclick=()=>beginLogin();
$('#recoveryBtn').onclick=()=>$('#recoveryDialog').showModal();
$('#recoveryForm').onsubmit=async e=>{e.preventDefault();const out=$('#recoveryStatus');try{const data=await api('/api/v1/auth/recovery/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:$('#recoveryEmail').value})});notice(out,'If this email is registered, a recovery link has been sent.');if(data.local_verification_token){$('#recoveryDialog').close();await verifyRecovery(data.local_verification_token)}}catch(err){notice(out,err.message,true)}};
$('#registerForm').onsubmit=async e=>{e.preventDefault();const out=$('#registerStatus');out.hidden=true;const button=e.submitter;button.disabled=true;try{const data=await api('/api/v1/registration/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({full_name:$('#fullName').value,email:$('#email').value,consent:$('#consent').checked})});if(data.local_verification_token){notice(out,'Email delivery is not configured on this local server. Continuing with local verification.');await verifyEmail(data.local_verification_token)}else notice(out,'Check your email for the one-time verification link.')}catch(err){notice(out,err.message,true)}finally{button.disabled=false}};
async function verifyEmail(token){try{const fd=new FormData();fd.append('token',token);state.challenge=await api('/api/v1/registration/verify',{method:'POST',body:fd});state.mode='enroll';await openCamera()}catch(err){notice($('#registerStatus'),err.message,true)}}
async function verifyRecovery(token){try{const fd=new FormData();fd.append('token',token);state.challenge=await api('/api/v1/auth/recovery/verify',{method:'POST',body:fd});state.mode='recover';await openCamera()}catch(err){alert(err.message)}}
async function beginLogin(){try{state.challenge=await api('/api/v1/auth/face/start',{method:'POST'});state.mode='login';await openCamera()}catch(err){alert(err.message);if(err.message.includes('Complete registration'))show('register')}}
async function openCamera(){show('camera');state.step=0;state.frames=[];renderSteps();try{state.stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:'user',width:{ideal:1280},height:{ideal:720}},audio:false});const video=$('#cameraVideo');video.srcObject=state.stream;await video.play();$('#cameraError').hidden=true;$('#poseStatus').textContent='Hold still — checking your face automatically…';state.poseTimer=setTimeout(autoVerifyPose,700)}catch(err){notice($('#cameraError'),'Camera access is required. Allow permission and try again.',true)}}
function stopCamera(){clearTimeout(state.poseTimer);state.checking=false;if(state.stream)state.stream.getTracks().forEach(t=>t.stop());state.stream=null}
function stepText(){return [{title:'Look at the camera',help:'Keep your face centered and look straight ahead.'},{title:'Turn your head right',help:'Turn right while keeping your face inside the guide.'},{title:'Turn your head left',help:'Turn left while keeping your face inside the guide.'}]}
function renderSteps(){const steps=stepText();$('#challengeSteps').innerHTML=steps.map((x,i)=>`<div class="challenge-step ${i<state.step?'done':i===state.step?'current':''}"><b>${i<state.step?'✓':i+1}</b><span>${x.title}</span></div>`).join('');const active=steps[Math.min(state.step,2)];$('#challengeTitle').textContent=state.step>=3?'Pose check complete':active.title;$('#challengeHelp').textContent=state.step>=3?'Matching your face with an approved profile…':active.help;$('#poseProgressFill').style.width=`${Math.round(state.step/3*100)}%`}
function capture(){const v=$('#cameraVideo'),c=$('#captureCanvas');c.width=v.videoWidth||1280;c.height=v.videoHeight||720;c.getContext('2d').drawImage(v,0,0,c.width,c.height);return new Promise(ok=>c.toBlob(ok,'image/jpeg',.9))}
async function autoVerifyPose(){if(!state.stream||state.step>=3||state.checking)return;state.checking=true;const names=['forward','right','left'],blob=await capture(),fd=new FormData();fd.append('challenge_id',state.challenge.challenge_id);fd.append('step',names[state.step]);fd.append('frame',blob,`${names[state.step]}.jpg`);try{const result=await api('/api/v1/camera/pose',{method:'POST',body:fd});if(result.verified){state.frames.push(blob);state.step++;renderSteps();$('#poseStatus').textContent=state.step>=3?'Matching identity…':state.step===1?'Front verified — now turn right':state.step===2?'Right verified — now turn left':'Verified';if(state.step>=3){await submitChallenge();return}}else{$('#poseStatus').textContent=result.message||'Adjust your face and hold still'}}catch(err){$('#poseStatus').textContent=err.message}finally{state.checking=false;if(state.stream&&state.step<3)state.poseTimer=setTimeout(autoVerifyPose,850)}}
async function submitChallenge(){const fd=new FormData();fd.append('challenge_id',state.challenge.id||state.challenge.challenge_id);['forward','right','left'].forEach((name,i)=>fd.append(name,state.frames[i],`${name}.jpg`));try{if(state.mode==='enroll'||state.mode==='recover'){const url=state.mode==='enroll'?'/api/v1/registration/complete':'/api/v1/auth/recovery/complete';await api(url,{method:'POST',body:fd});stopCamera();show('pending')}else{await api('/api/v1/auth/face/complete',{method:'POST',body:fd});stopCamera();await loadGallery()}}catch(err){stopCamera();notice($('#cameraError'),`${err.message} Go back and start a new scan.`,true)}}
let galleryPhotos=[],activePhotoIndex=-1,previousFocus=null;
function fitLightboxImage(){
  const img=$('#lightbox img');
  if(!img.naturalWidth||!img.naturalHeight)return;
  const maxWidth=Math.max(120,innerWidth-(innerWidth<=600?84:148));
  const maxHeight=Math.max(120,innerHeight-96);
  const scale=Math.min(maxWidth/img.naturalWidth,maxHeight/img.naturalHeight);
  img.style.width=`${Math.round(img.naturalWidth*scale)}px`;
  img.style.height=`${Math.round(img.naturalHeight*scale)}px`;
}
function openPhoto(index){
  if(index<0||index>=galleryPhotos.length)return;
  const light=$('#lightbox'),img=light.querySelector('img');
  const opening=light.hidden;
  if(opening)previousFocus=document.activeElement;
  activePhotoIndex=index;
  $('#lightboxError').hidden=true;
  img.style.width='';img.style.height='';
  img.src=galleryPhotos[index].view;
  img.alt=`Your event photo ${index+1} of ${galleryPhotos.length}`;
  $('#previousPhoto').disabled=index===0;
  $('#nextPhoto').disabled=index===galleryPhotos.length-1;
  light.hidden=false;
  if(opening)$('#closeLightbox').focus();
}
function closePhoto(){
  $('#lightbox').hidden=true;
  $('#lightbox img').removeAttribute('src');
  activePhotoIndex=-1;
  previousFocus?.focus();
}
async function loadGallery(){
  try{
    const data=await api('/api/v1/me/photos');
    galleryPhotos=data.photos;
    const grid=$('#photoGrid');grid.innerHTML='';
    galleryPhotos.forEach((photo,index)=>{
      const button=document.createElement('button'),img=document.createElement('img');
      button.type='button';button.setAttribute('aria-label',`Open photo ${index+1} of ${galleryPhotos.length}`);
      img.src=photo.thumbnail;img.alt='';img.loading='lazy';
      img.onerror=()=>{img.remove();button.textContent='Photo unavailable';button.classList.add('photo-unavailable');button.disabled=true};
      button.append(img);button.onclick=()=>openPhoto(index);grid.append(button);
    });
    $('#galleryEmpty').hidden=galleryPhotos.length>0;
    $('#portalStatus').hidden=true;
    show('gallery');
  }catch(err){
    show('landing');
    notice($('#portalStatus'),`Could not open your gallery: ${err.message}`,true);
  }
}
$('#closeLightbox').onclick=closePhoto;
$('#previousPhoto').onclick=()=>openPhoto(activePhotoIndex-1);
$('#nextPhoto').onclick=()=>openPhoto(activePhotoIndex+1);
$('#lightbox img').onerror=()=>{$('#lightboxError').hidden=false};
$('#lightbox img').onload=fitLightboxImage;
window.addEventListener('resize',()=>{if(!$('#lightbox').hidden)fitLightboxImage()});
$('#lightbox').onclick=e=>{if(e.target.id==='lightbox')closePhoto()};
document.addEventListener('keydown',e=>{
  if($('#lightbox').hidden)return;
  if(e.key==='Escape')closePhoto();
  else if(e.key==='ArrowLeft')openPhoto(activePhotoIndex-1);
  else if(e.key==='ArrowRight')openPhoto(activePhotoIndex+1);
});
$('#logoutBtn').onclick=async()=>{await api('/api/auth/logout',{method:'POST'});show('landing')};
const params=new URLSearchParams(location.search),verify=params.get('verify'),recover=params.get('recover');if(verify)verifyEmail(verify);else if(recover)verifyRecovery(recover);else if(location.hash==='#gallery')loadGallery();
})();
