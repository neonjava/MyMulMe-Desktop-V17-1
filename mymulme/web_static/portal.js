(()=>{'use strict';
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const state={mode:'',challenge:null,frames:[],stream:null,step:0,poseTimer:null,checking:false};
const views=$$('.view');
function show(id,record=true){if(id!=='camera')stopCamera();views.forEach(v=>v.classList.toggle('active',v.id===id));if(record&&location.hash!==`#${id}`)history.pushState({view:id},'',`#${id}`);scrollTo(0,0)}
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
async function openCamera(){stopCamera();const epoch=state.cameraEpoch;show('camera');state.step=0;state.frames=[];renderSteps();try{const stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:'user',width:{ideal:1280},height:{ideal:720}},audio:false});if(epoch!==state.cameraEpoch){stream.getTracks().forEach(t=>t.stop());return}state.stream=stream;const video=$('#cameraVideo');video.srcObject=stream;await video.play();if(epoch!==state.cameraEpoch)return;$('#cameraError').hidden=true;$('#poseStatus').textContent='Hold still — checking your face automatically…';state.poseTimer=setTimeout(autoVerifyPose,700)}catch(err){if(epoch!==state.cameraEpoch)return;stopCamera();notice($('#cameraError'),err.name==='NotFoundError'?'No camera was found. Connect a camera and try again.':'Camera could not start. Check browser permission and whether another app is using it.',true)}}
function stopCamera(){state.cameraEpoch=(state.cameraEpoch||0)+1;clearTimeout(state.poseTimer);state.checking=false;if(state.stream)state.stream.getTracks().forEach(t=>t.stop());state.stream=null;$('#cameraVideo').srcObject=null}
function stepText(){return [{title:'Look at the camera',help:'Keep your face centered and look straight ahead.'},{title:'Turn your head right',help:'Turn right while keeping your face inside the guide.'},{title:'Turn your head left',help:'Turn left while keeping your face inside the guide.'}]}
function renderSteps(){const steps=stepText();$('#challengeSteps').innerHTML=steps.map((x,i)=>`<div class="challenge-step ${i<state.step?'done':i===state.step?'current':''}"><b>${i<state.step?'✓':i+1}</b><span>${x.title}</span></div>`).join('');const active=steps[Math.min(state.step,2)];$('#challengeTitle').textContent=state.step>=3?'Pose check complete':active.title;$('#challengeHelp').textContent=state.step>=3?'Matching your face with an approved profile…':active.help;$('#poseProgressFill').style.width=`${Math.round(state.step/3*100)}%`}
function capture(){const v=$('#cameraVideo'),c=$('#captureCanvas');c.width=v.videoWidth||1280;c.height=v.videoHeight||720;c.getContext('2d').drawImage(v,0,0,c.width,c.height);return new Promise(ok=>c.toBlob(ok,'image/jpeg',.9))}
async function autoVerifyPose(){
  if(!state.stream||state.step>=3||state.checking)return;
  const epoch=state.cameraEpoch;state.checking=true;
  try{
    const names=['forward','right','left'],blob=await capture();
    if(epoch!==state.cameraEpoch)return;
    if(!blob)throw new Error('Could not capture a camera frame.');
    const fd=new FormData();fd.append('challenge_id',state.challenge.challenge_id);fd.append('step',names[state.step]);fd.append('frame',blob,`${names[state.step]}.jpg`);
    const result=await api('/api/v1/camera/pose',{method:'POST',body:fd});
    if(epoch!==state.cameraEpoch)return;
    if(result.verified){state.frames.push(blob);state.step++;renderSteps();$('#poseStatus').textContent=state.step>=3?'Matching identity…':state.step===1?'Front verified — now turn right':'Right verified — now turn left';if(state.step>=3){await submitChallenge();return}}
    else $('#poseStatus').textContent=result.message||'Adjust your face and hold still';
  }catch(err){if(epoch===state.cameraEpoch)$('#poseStatus').textContent=err.message}
  finally{if(epoch===state.cameraEpoch){state.checking=false;if(state.stream&&state.step<3)state.poseTimer=setTimeout(autoVerifyPose,850)}}
}
async function submitChallenge(){const fd=new FormData();fd.append('challenge_id',state.challenge.id||state.challenge.challenge_id);['forward','right','left'].forEach((name,i)=>fd.append(name,state.frames[i],`${name}.jpg`));try{if(state.mode==='enroll'||state.mode==='recover'){const url=state.mode==='enroll'?'/api/v1/registration/complete':'/api/v1/auth/recovery/complete';await api(url,{method:'POST',body:fd});stopCamera();show('pending')}else{await api('/api/v1/auth/face/complete',{method:'POST',body:fd});stopCamera();await loadGallery()}}catch(err){stopCamera();notice($('#cameraError'),`${err.message} Go back and start a new scan.`,true)}}
let galleryPhotos=[],activePhotoIndex=-1,previousFocus=null,galleryNext=null,galleryLoading=false,lightboxPhotos=[];
function fitLightboxImage(){
  const img=$('#lightbox img');
  if(!img.naturalWidth||!img.naturalHeight)return;
  const maxWidth=Math.max(120,innerWidth-(innerWidth<=600?84:148));
  const maxHeight=Math.max(120,innerHeight-96);
  const scale=Math.min(maxWidth/img.naturalWidth,maxHeight/img.naturalHeight);
  img.style.width=`${Math.round(img.naturalWidth*scale)}px`;
  img.style.height=`${Math.round(img.naturalHeight*scale)}px`;
}
function openPhoto(index,photos=lightboxPhotos){
  if(index<0||index>=photos.length)return;
  lightboxPhotos=photos;
  const light=$('#lightbox'),img=light.querySelector('img');
  const opening=light.hidden;
  if(opening)previousFocus=document.activeElement;
  activePhotoIndex=index;
  $('#lightboxError').hidden=true;
  img.style.width='';img.style.height='';
  img.src=photos[index].view;
  img.alt=`Your photo ${index+1} of ${photos.length}`;
  $('#previousPhoto').disabled=index===0;
  $('#nextPhoto').disabled=index===photos.length-1;
  light.hidden=false;
  if(opening)$('#closeLightbox').focus();
}
function closePhoto(){
  $('#lightbox').hidden=true;
  $('#lightbox img').removeAttribute('src');
  activePhotoIndex=-1;
  previousFocus?.focus();
}
async function loadGallery(append=false){
  if(galleryLoading)return;
  galleryLoading=true;
  $('#loadMorePhotos').disabled=true;
  try{
    const data=await api(`/api/v1/me/photos?offset=${append?(galleryNext||0):0}&page_size=60`);
    if(!append){galleryPhotos=[];$('#photoGrid').innerHTML=''}
    const start=galleryPhotos.length;galleryPhotos.push(...data.photos);galleryNext=data.next_offset;
    const grid=$('#photoGrid');
    data.photos.forEach((photo,i)=>{
      const index=start+i;
      const button=document.createElement('button'),img=document.createElement('img');
      button.type='button';button.setAttribute('aria-label',`Open photo ${index+1} of ${galleryPhotos.length}`);
      img.src=photo.thumbnail;img.alt='';img.loading='lazy';
      img.onerror=()=>{img.remove();button.textContent='Preview unavailable — open photo';button.classList.add('photo-unavailable')};
      button.append(img);button.onclick=()=>openPhoto(index,galleryPhotos);grid.append(button);
    });
    $('#galleryEmpty').hidden=galleryPhotos.length>0;
    $('#galleryCount').textContent=`${galleryPhotos.length} of ${data.total??galleryPhotos.length} photos`;
    $('#loadMorePhotos').hidden=galleryNext==null;
    $('#galleryError').hidden=true;
    $('#portalStatus').hidden=true;
    show('gallery');
  }catch(err){
    show('gallery');
    notice($('#galleryError'),`Could not load photos: ${err.message}. Try refreshing your gallery or sign in again.`,true);
  }finally{galleryLoading=false;$('#loadMorePhotos').disabled=false}
}
$('#loadMorePhotos').onclick=()=>loadGallery(true);
$('#refreshGallery').onclick=()=>loadGallery();
let uploadLocation=null;
let uploadedPhotos=[],uploadsNext=null,uploadsLoading=false,uploadsLoaded=false;
async function loadUploads(append=false){
  if(uploadsLoading)return;
  uploadsLoading=true;$('#loadMoreUploads').disabled=true;
  try{
    const data=await api(`/api/v1/me/uploads?offset=${append?(uploadsNext||0):0}&page_size=60`);
    if(!append){uploadedPhotos=[];$('#uploadsGrid').innerHTML=''}
    const start=uploadedPhotos.length;uploadedPhotos.push(...data.photos);uploadsNext=data.next_offset;
    data.photos.forEach((photo,i)=>{
      const card=document.createElement('div'),button=document.createElement('button'),img=document.createElement('img'),caption=document.createElement('p');
      card.className='upload-card';button.type='button';button.setAttribute('aria-label',`Open uploaded photo ${photo.filename}`);
      img.src=photo.thumbnail;img.alt='';img.loading='lazy';img.onerror=()=>{img.remove();button.textContent='Preview unavailable — open photo'};
      button.append(img);button.onclick=()=>openPhoto(start+i,uploadedPhotos);
      const date=photo.captured_at||photo.uploaded_at;
      caption.textContent=[photo.filename,photo.event_name||'Unassigned',date?`${photo.date_source==='upload'?'Uploaded':'Taken'} ${new Date(date).toLocaleString()}`:'',photo.notes,...(photo.tags||[]).map(tag=>`#${tag}`)].filter(Boolean).join(' · ');
      card.append(button,caption);$('#uploadsGrid').append(card);
    });
    uploadsLoaded=true;$('#uploadsError').hidden=true;$('#loadMoreUploads').hidden=uploadsNext==null;
    $('#uploadSummary').textContent=data.total?`${uploadedPhotos.length} of ${data.total} uploaded photos`:'No uploads yet. Add your first photo above.';
  }catch(err){notice($('#uploadsError'),`Could not load uploads: ${err.message}`,true)}
  finally{uploadsLoading=false;$('#loadMoreUploads').disabled=false}
}
$('#myUploads').ontoggle=()=>{if($('#myUploads').open&&!uploadsLoaded)loadUploads()};
$('#refreshUploads').onclick=()=>loadUploads();
$('#loadMoreUploads').onclick=()=>loadUploads(true);
$('#openUpload').onclick=()=>{$('#uploadDialog').showModal()};
$('#uploadLocationConsent').onchange=()=>{uploadLocation=null;$('#uploadLocationStatus').textContent=''};
$('#captureUploadLocation').onclick=()=>{
  const out=$('#uploadLocationStatus');
  if(!$('#uploadLocationConsent').checked){out.textContent='Choose whether to include your location first.';return}
  if(!navigator.geolocation){out.textContent='Location unavailable. You can still upload.';return}
  out.textContent='Getting location…';
  navigator.geolocation.getCurrentPosition(position=>{
    if(!$('#uploadLocationConsent').checked)return;
    uploadLocation={latitude:position.coords.latitude,longitude:position.coords.longitude,accuracy:position.coords.accuracy,captured_at:new Date(position.timestamp).toISOString(),consent:true};
    out.textContent=`Location attached (accuracy about ${Math.round(position.coords.accuracy)} metres).`;
  },()=>{uploadLocation=null;out.textContent='Location could not be obtained. You can still upload.'},{timeout:10000,maximumAge:0});
};
$('#portalUploadForm').onsubmit=async event=>{
  event.preventDefault();const button=event.submitter;button.disabled=true;
  try{
    const metadata={event_name:$('#uploadEvent').value.trim(),tags:$('#uploadTags').value.split(',').map(s=>s.trim()).filter(Boolean),notes:$('#uploadNotes').value,captured_at:$('#uploadDate').value?new Date($('#uploadDate').value).toISOString():null,location:$('#uploadLocationConsent').checked?uploadLocation:null};
    const fd=new FormData();fd.append('file',$('#uploadFile').files[0]);fd.append('metadata',JSON.stringify(metadata));
    await api('/api/v1/me/uploads',{method:'POST',body:fd});
    notice($('#uploadStatus'),'Photo uploaded. It will appear in matched galleries after analysis.');
    $('#portalUploadForm').reset();uploadLocation=null;$('#uploadLocationStatus').textContent='';
    await loadUploads();
  }catch(err){notice($('#uploadStatus'),err.message,true)}finally{button.disabled=false}
};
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
$('#logoutBtn').onclick=async()=>{try{await api('/api/auth/logout',{method:'POST'});closePhoto();galleryPhotos=[];uploadedPhotos=[];uploadsLoaded=false;$('#photoGrid').innerHTML='';$('#uploadsGrid').innerHTML='';$('#myUploads').open=false;show('landing')}catch(err){notice($('#galleryError'),err.message,true)}};
window.addEventListener('pagehide',stopCamera);
window.addEventListener('popstate',()=>{closePhoto();const view=location.hash.slice(1);if(view==='gallery')loadGallery();else show(['register','pending'].includes(view)?view:'landing',false)});
const params=new URLSearchParams(location.search),verify=params.get('verify'),recover=params.get('recover');if(verify)verifyEmail(verify);else if(recover)verifyRecovery(recover);else if(location.hash==='#gallery')loadGallery();
})();
