"use strict";
const $ = id => document.getElementById(id);
const state = {view:"live", status:null, people:[], stream:null, socket:null, session:null,
  faces:[], receivedAt:0, lastSent:0, sentAt:0, frameTimer:null, timeout:null, retryTimer:null,
  retries:0, stopping:false, starting:false, selected:null, person:null, historyOffset:0,
  settingsBuilt:false, lastResult:0, fps:0, sourceMode:"webcam", remoteActive:false, remoteUrl:null, previewUrl:null,
  emotionVersion:0, emotionApplied:false, emotionRevision:null};
const imports = {busy:false, cancel:false, rows:[]};
const captureCanvas = document.createElement("canvas");
const overlay = $("overlay");
const ctx = overlay.getContext("2d");
const titles = {live:"Cámara en vivo",people:"Personas",history:"Historial",settings:"Configuración"};
let toastTimer, confirmResolve;
let emotionQueue=Promise.resolve();

function syncEmotions() {
  const session=state.session,enabled=$("emotion-toggle").checked,version=++state.emotionVersion;
  state.emotionApplied=false;state.emotionRevision=null;renderDetections();
  $("emotion-status").textContent=enabled?(session?"Cargando modelo de expresiones…":"Se activará al conectar la cámara"):"Desactivado";
  if(!session)return;
  if(!enabled)$("emotion-status").textContent="Desactivando análisis…";
  // Serialize rapid toggles and discard requests belonging to an old camera session.
  emotionQueue=emotionQueue.catch(()=>{}).then(async()=>{
    if(session!==state.session||version!==state.emotionVersion)return;
    try{
      const result=await api(`/api/sessions/${encodeURIComponent(session)}/emotions`,"PATCH",{enabled});
      if(session!==state.session||version!==state.emotionVersion)return;
      state.emotionApplied=result.enabled;state.emotionRevision=result.revision;
      $("emotion-status").textContent=result.enabled?`Activo · EmotiEffLib · ${result.provider}`:"Desactivado";
      renderDetections();
    }catch(error){
      if(session!==state.session||version!==state.emotionVersion)return;
      $("emotion-toggle").checked=false;state.emotionApplied=false;
      $("emotion-status").textContent=error.message;toast(error.message,true);renderDetections();
    }
  });
}
$("emotion-toggle").addEventListener("change",syncEmotions);
function emotionText(face) {
  if(!$("emotion-toggle").checked||!state.emotionApplied||state.result?.emotions?.revision!==state.emotionRevision)return "";
  return `Exp.: ${face.emotion?.label||"Sin estimación"}`;
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
function toast(message, error=false) {
  clearTimeout(toastTimer);
  $("toast").textContent = message;
  $("toast").className = `toast${error ? " error" : ""}`;
  $("toast").hidden = false;
  toastTimer = setTimeout(() => { $("toast").hidden = true; }, error ? 9000 : 4500);
}
async function api(path, method="GET", body) {
  const response = await fetch(path, {method, headers:{"X-Local-App":"1", ...(body ? {"Content-Type":"application/json"} : {})}, ...(body ? {body:JSON.stringify(body)} : {})});
  return readResponse(response);
}
async function readResponse(response) {
  if (response.status === 204) return null;
  const data = await response.json();
  if (!response.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map(e=>e.msg).join("; ") : data.detail;
    throw new Error(detail || `Error ${response.status}`);
  }
  return data;
}
function date(value) { return value ? new Date(value).toLocaleString(undefined,{dateStyle:"short",timeStyle:"medium"}) : "Sin apariciones"; }
function showView(view) {
  if (!(view in titles)) view = "live";
  state.view = view;
  for (const key of Object.keys(titles)) $("view-"+key).hidden = key !== view;
  document.querySelectorAll("[data-view]").forEach(button=>{
    button.classList.toggle("active",button.dataset.view===view);
    if (button.dataset.view === view) button.setAttribute("aria-current","page");
    else button.removeAttribute("aria-current");
    button.setAttribute("aria-label",titles[button.dataset.view]);
  });
  $("breadcrumb-current").textContent = titles[view];
  if (view === "people") loadPeople().catch(e=>toast(e.message,true));
  if (view === "history") loadHistory().catch(e=>toast(e.message,true));
  if (view === "settings") buildSettings();
}
document.querySelectorAll("[data-view]").forEach(button=>button.addEventListener("click",()=>{location.hash=button.dataset.view;}));
window.addEventListener("hashchange",()=>showView(location.hash.slice(1)));
document.querySelectorAll("[data-close]").forEach(button=>button.addEventListener("click",()=>$(button.dataset.close).close()));
for (const id of ["help-open","guide-shortcut"]) $(id).addEventListener("click",()=>$("help-dialog").showModal());
$("go-register").addEventListener("click",()=>{location.hash="live";$("start-camera").focus();});

async function refreshStatus() {
  try {
    state.status = await api("/api/status");
    const ready = state.status.state === "ready";
    $("system-badge").textContent = ready ? `${state.status.settings.model_pack} · ${state.status.provider}` : (state.status.state === "loading" ? "Cargando modelos" : "Motor sin configurar");
    $("system-badge").classList.toggle("error",state.status.state==="error");
    $("start-camera").disabled = !ready || state.starting;
    $("engine-caption").textContent = ready ? `${state.status.settings.model_pack} · ${state.status.provider}` : "Esperando al motor";
    $("system-alert").hidden = ready && !state.status.warning;
    $("system-alert").textContent = state.status.error || state.status.warning || (ready ? "" : "Cargando los modelos de reconocimiento. Puedes consultar tu biblioteca mientras tanto.");
    $("nav-count").textContent = state.status.people;
    updateImportControls();
    if (state.view === "settings") buildSettings();
  } catch (e) {
    $("system-badge").textContent = "Servidor desconectado";
    $("system-badge").classList.add("error");
    $("system-alert").textContent = "No se puede conectar con el servidor. Comprueba que ./iniciar.sh sigue abierto en la terminal.";
    $("system-alert").hidden = false;
  }
}
async function enumerateCameras() {
  if (!navigator.mediaDevices) return;
  const current = $("camera-select").value;
  const devices = (await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind==="videoinput");
  const select = $("camera-select");
  select.replaceChildren(new Option("Cámara predeterminada",""));
  devices.forEach((d,i)=>select.add(new Option(d.label || `Cámara ${i+1}`,d.deviceId)));
  if ([...select.options].some(o=>o.value===current)) select.value=current;
}
function cameraError(error) {
  const messages = {NotAllowedError:"El navegador no tiene permiso para usar la webcam. Permítela en el icono de cámara junto a la dirección.",
    NotFoundError:"No se encontró una webcam. Comprueba su conexión y los permisos del sistema.",
    NotReadableError:"La webcam está ocupada o no puede abrirse. Cierra otras aplicaciones que la estén usando.",
    OverconstrainedError:"La cámara seleccionada ya no está disponible. Elige la cámara predeterminada."};
  return messages[error.name] || error.message || "No se pudo abrir la cámara";
}
async function startCamera() {
  if (state.stream || state.remoteActive || state.starting) return;
  state.sourceMode=$("source-kind").value;
  if(state.sourceMode==="remote"){
    if(!$("source-url").value.trim()||!$("source-url").reportValidity())return toast("Introduce una URL completa de cámara o vídeo.",true);
    if(!/^(rtsp|rtsps|https?):\/\//i.test($("source-url").value.trim()))return toast("Utiliza una URL RTSP, RTSPS, HTTP o HTTPS.",true);
    if(state.status?.network_sources?.available===false)return toast("Instala FFmpeg para conectar fuentes por URL.",true);
  }else if (!navigator.mediaDevices?.getUserMedia) return toast("Abre esta página en http://localhost:8000 con un navegador compatible.",true);
  state.starting=true;state.stopping=false;state.retries=0;$("start-camera").disabled=true;
  try {
    if(state.sourceMode==="remote"){
      state.remoteActive=true;state.remoteUrl=$("source-url").value.trim();
      $("video").hidden=true;$("remote-preview").hidden=false;
      activateCaptureControls();connectSocket();return;
    }
    const deviceId=$("camera-select").value;
    state.stream=await navigator.mediaDevices.getUserMedia({audio:false,video:{...(deviceId?{deviceId:{exact:deviceId}}:{}),width:{ideal:1280},height:{ideal:720},frameRate:{ideal:30,max:30}}});
    if (state.stopping) { state.stream.getTracks().forEach(t=>t.stop());state.stream=null;return; }
    $("video").srcObject=state.stream;
    await $("video").play();
    state.stream.getVideoTracks()[0].addEventListener("ended",()=>{if(!state.stopping){stopCamera();toast("La cámara se desconectó. Conéctala y actívala de nuevo.",true);}});
    await enumerateCameras();
    activateCaptureControls();
    $("resolution").textContent=`${$("video").videoWidth} × ${$("video").videoHeight}`;
    connectSocket();
  } catch(error){stopCamera();toast(cameraError(error),true);}
  finally{state.starting=false;$("start-camera").disabled=state.status?.state!=="ready";}
}
function activateCaptureControls(){
  $("start-camera").hidden=true;$("stop-camera").hidden=false;
  $("camera-select").disabled=true;$("source-kind").disabled=true;$("source-url").disabled=true;
  $("camera-empty").hidden=true;$("live-indicator").hidden=false;
}
function updateSourceControls(){
  const remote=$("source-kind").value==="remote";
  $("camera-select-field").hidden=remote;$("source-url-field").hidden=!remote;
  $("start-camera").textContent=remote?"Conectar fuente":"Activar cámara";
  $("source-help").textContent=remote?"URL directa de vídeo: RTSP/RTSPS, MJPEG, HLS o vídeo HTTP/HTTPS. No uses el enlace a una página web. Requiere FFmpeg.":"Selecciona una webcam conectada a tu ordenador.";
}
$("source-kind").addEventListener("change",()=>{
  $("mirror").checked=$("source-kind").value==="webcam";applyMirror();updateSourceControls();
});
function connectSocket() {
  if ((!state.stream&&!state.remoteActive) || state.stopping) return;
  $("camera-badge").textContent = state.retries ? "Reconectando…" : "Conectando…";
  const ws=new WebSocket(`${location.protocol==="https:"?"wss":"ws"}://${location.host}${state.remoteActive?"/ws/remote":"/ws/live"}`);
  state.socket=ws;
  ws.addEventListener("open",()=>{if(state.socket===ws&&state.remoteActive)ws.send(JSON.stringify({url:state.remoteUrl}));});
  let ready=false;
  state.timeout=setTimeout(()=>{if(state.socket===ws)ws.close();},15000);
  ws.addEventListener("message",event=>{
    if(state.socket!==ws)return;
    if(event.data instanceof Blob){
      if(!state.remoteActive)return;
      const previous=state.previewUrl;state.previewUrl=URL.createObjectURL(event.data);
      $("remote-preview").src=state.previewUrl;if(previous)URL.revokeObjectURL(previous);
      return;
    }
    clearTimeout(state.timeout);
    let message;
    try{message=JSON.parse(event.data);}catch{stopCamera();toast("Respuesta inválida del servidor",true);return;}
    if(message.type==="ready"){
      ready=true;state.session=message.session_id;state.retries=0;
      $("camera-badge").textContent="Analizando en vivo";
      syncEmotions();
      scheduleFrame();
    }else if(message.type==="frame"){
      const now=performance.now();
      state.fps=state.lastResult ? 1000/(now-state.lastResult) : 0;state.lastResult=now;
      state.faces=message.faces;state.receivedAt=now;state.result=message;
      if(message.emotions?.error&&$("emotion-toggle").checked&&state.emotionApplied){
        $("emotion-toggle").checked=false;state.emotionApplied=false;state.emotionRevision=null;
        $("emotion-status").textContent=message.emotions.error;toast(message.emotions.error,true);
      }
      $("resolution").textContent=`${message.width} × ${message.height}`;
      $("stat-faces").textContent=message.faces.length;
      $("stat-known").textContent=message.faces.filter(f=>f.confirmed).length;
      $("stat-latency").textContent=`${message.inference_ms} ms`;
      $("stat-fps").textContent=state.fps?state.fps.toFixed(1):"—";
      renderDetections();scheduleFrame();
    }else if(message.type==="error"){
      toast(message.detail,true);
      if(!ready||state.remoteActive)stopCamera();else scheduleFrame();
    }
  });
  ws.addEventListener("close",()=>{
    if(state.socket!==ws)return;
    clearTimeout(state.timeout);clearTimeout(state.frameTimer);
    state.session=null;state.faces=[];syncEmotions();
    if(state.stopping || (!state.stream&&!state.remoteActive))return;
    if(state.retries>=3){stopCamera();toast("Se perdió la conexión. Comprueba el servidor y activa otra vez la cámara.",true);return;}
    state.retries++;$("camera-badge").textContent=`Reconectando (${state.retries}/3)`;
    state.retryTimer=setTimeout(connectSocket,1000*state.retries);
  });
}
function scheduleFrame() {
  clearTimeout(state.frameTimer);
  const delay=Math.max(0,1000/(state.status?.settings.analysis_fps||8)-(performance.now()-state.lastSent));
  state.frameTimer=setTimeout(sendFrame,document.hidden?1000:delay);
}
async function sendFrame() {
  const ws=state.socket, video=$("video");
  if(state.remoteActive&&state.session&&ws?.readyState===WebSocket.OPEN){
    state.lastSent=performance.now();ws.send("next");
    state.timeout=setTimeout(()=>{if(state.socket===ws)ws.close();},30000);return;
  }
  if(!state.stream || !state.session || ws?.readyState!==WebSocket.OPEN)return;
  if(video.readyState<2){state.frameTimer=setTimeout(sendFrame,200);return;}
  const scale=Math.min(1,(state.status?.settings.frame_width||1280)/video.videoWidth,Math.sqrt((1920*1080)/(video.videoWidth*video.videoHeight)));
  captureCanvas.width=Math.max(32,Math.floor(video.videoWidth*scale));captureCanvas.height=Math.max(32,Math.floor(video.videoHeight*scale));
  captureCanvas.getContext("2d").drawImage(video,0,0,captureCanvas.width,captureCanvas.height);
  const blob=await new Promise(resolve=>captureCanvas.toBlob(resolve,"image/jpeg",.82));
  if(!blob || state.socket!==ws || ws.readyState!==WebSocket.OPEN)return;
  state.lastSent=performance.now();
  ws.send(blob);
  state.timeout=setTimeout(()=>{if(state.socket===ws){ws.close();}},30000);
}
function stopCamera() {
  state.stopping=true;
  for(const key of ["frameTimer","retryTimer","timeout"])clearTimeout(state[key]);
  state.socket?.close();state.socket=null;state.session=null;
  state.stream?.getTracks().forEach(track=>track.stop());state.stream=null;
  state.remoteActive=false;state.remoteUrl=null;
  if(state.previewUrl)URL.revokeObjectURL(state.previewUrl);state.previewUrl=null;
  $("remote-preview").removeAttribute("src");$("remote-preview").hidden=true;$("video").hidden=false;
  $("video").srcObject=null;state.faces=[];state.result=null;state.lastResult=0;
  syncEmotions();
  $("start-camera").hidden=false;$("stop-camera").hidden=true;$("camera-select").disabled=false;
  $("source-kind").disabled=false;$("source-url").disabled=false;
  $("camera-empty").hidden=false;$("live-indicator").hidden=true;
  $("camera-badge").textContent="Cámara detenida";$("resolution").textContent="Sin señal";
  $("stat-faces").textContent="0";$("stat-known").textContent="0";$("stat-fps").textContent="—";$("stat-latency").textContent="—";
  renderDetections();
}
$("start-camera").addEventListener("click",startCamera);
$("stop-camera").addEventListener("click",stopCamera);
function applyMirror(){for(const id of ["video","remote-preview"])$(id).classList.toggle("mirrored",$("mirror").checked);}
$("mirror").addEventListener("change",applyMirror);
applyMirror();updateSourceControls();
window.addEventListener("pagehide",stopCamera);
navigator.mediaDevices?.addEventListener("devicechange",()=>enumerateCameras().catch(()=>{}));

function drawOverlay() {
  const stage=$("stage"),w=stage.clientWidth,h=stage.clientHeight,dpr=window.devicePixelRatio||1;
  if(overlay.width!==Math.round(w*dpr)||overlay.height!==Math.round(h*dpr)){overlay.width=Math.round(w*dpr);overlay.height=Math.round(h*dpr);}
  ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);
  if(state.view==="live" && state.result && performance.now()-state.receivedAt<1500){
    const frame=state.result,scale=Math.min(w/frame.width,h/frame.height),ox=(w-frame.width*scale)/2,oy=(h-frame.height*scale)/2;
    const indicator=$("live-indicator"),reserved=indicator.hidden?null:{x:indicator.offsetLeft,y:indicator.offsetTop,w:indicator.offsetWidth,h:indicator.offsetHeight};
    ctx.font="600 13px system-ui";
    for(const face of state.faces){
      const [x1,y1,x2,y2]=face.box;
      const x=ox+($("mirror").checked?frame.width-x2:x1)*scale,y=oy+y1*scale,bw=(x2-x1)*scale,bh=(y2-y1)*scale;
      const color=face.confirmed?"#88ebca":"#efc67e";
      ctx.strokeStyle=color;ctx.lineWidth=2;ctx.strokeRect(x,y,bw,bh);
      let label=face.confirmed?face.label+(face.label!==face.person_id?` · ${face.person_id}`:""):face.track_id;
      const lines=[label],expression=emotionText(face);if(expression)lines.push(expression);
      for(let i=0;i<lines.length;i++)while(ctx.measureText(lines[i]).width>w-26&&lines[i].length>1)lines[i]=lines[i].slice(0,-2)+"…";
      const tw=Math.max(...lines.map(line=>ctx.measureText(line).width))+16,th=lines.length*22+2;
      const tx=Math.min(Math.max(4,x),Math.max(4,w-tw-4));let ty=Math.max(4,Math.min(h-th-4,y-th-3));
      if(reserved&&tx<reserved.x+reserved.w&&tx+tw>reserved.x&&ty<reserved.y+reserved.h&&ty+th>reserved.y){
        ty=Math.max(4,Math.min(h-th-4,y+bh+3));
      }
      ctx.fillStyle=color;ctx.fillRect(tx,ty,tw,th);ctx.fillStyle="#12251f";
      lines.forEach((line,i)=>ctx.fillText(line,tx+8,ty+16+i*22));
    }
  }
  requestAnimationFrame(drawOverlay);
}
function renderDetections() {
  const root=$("detections");$("detection-count").textContent=state.faces.length;
  if(!state.faces.length){root.replaceChildren();const empty=element("div","empty-state compact"),active=state.stream||state.remoteActive;empty.append(element("span","empty-symbol","⌕"),element("h3","",active?"Sin caras visibles":"Esperando detecciones"),element("p","",active?"Comprueba que las caras sean visibles y estén bien iluminadas.":"Las caras aparecerán aquí al conectar una fuente de vídeo."));root.append(empty);return;}
  root.querySelector(".empty-state")?.remove();
  const ids=new Set(state.faces.map(face=>face.track_id));
  for(const child of [...root.children])if(!ids.has(child.dataset.track))child.remove();
  for(const face of state.faces){
    let card=[...root.children].find(child=>child.dataset.track===face.track_id);
    if(!card){
      card=element("div","detection");card.dataset.track=face.track_id;
      const main=element("div","detection-main"),img=element("img","face-thumb");img.alt="Rostro detectado";
      const text=element("div");text.append(element("strong"),element("small"));main.append(img,text);
      const reason=element("p","reason"),button=element("button","button","Guardar cara");
      button.addEventListener("click",()=>openEnrollment(card.face).catch(e=>toast(e.message,true)));
      card.append(main,element("p","emotion-label"),reason,button);root.append(card);
    }
    card.face=face;card.querySelector("img").src=face.thumbnail;
    const strong=card.querySelector("strong");strong.textContent=face.label;strong.className=face.confirmed?"recognized":"";
    card.querySelector("small").textContent=face.confirmed?`${face.person_id} · Similitud ${face.similarity.toFixed(3)}`:face.track_id+" · Sin identidad confirmada";
    const expression=card.querySelector(".emotion-label");expression.textContent=emotionText(face);expression.hidden=!expression.textContent;
    const reason=card.querySelector(".reason");reason.textContent=face.reason;reason.hidden=!face.reason;
    const button=card.querySelector("button");button.disabled=!face.usable;button.textContent=face.confirmed?"Añadir muestra":"Guardar cara";
  }
}
async function loadPeople() {
  state.people=await api("/api/people");
  $("nav-count").textContent=state.people.length;
  const previous=$("history-person").value;
  $("history-person").replaceChildren(new Option("Todas las personas",""));
  state.people.forEach(p=>$("history-person").add(new Option(p.name||p.id,p.id)));
  if(state.people.some(p=>p.id===previous))$("history-person").value=previous;
  renderPeople();
}
function renderPeople() {
  const root=$("people-grid"),query=$("people-search").value.trim().toLocaleLowerCase();root.replaceChildren();
  const people=state.people.filter(p=>(p.name+" "+p.id).toLocaleLowerCase().includes(query));
  $("people-summary").textContent=`${people.length} de ${state.people.length} personas`;
  if(!people.length){const empty=element("div","panel empty-state");empty.append(element("span","empty-symbol","▦"),element("h3","",query?"Sin resultados":"Tu biblioteca está lista para empezar"),element("p","",query?"Prueba con otro nombre o ID.":"Importa imágenes o guarda tu primera cara desde Cámara en vivo."));root.append(empty);return;}
  for(const person of people){
    const card=element("article","panel person-card");
    if(person.cover_id){const image=element("img","person-cover");image.src=`/api/samples/${person.cover_id}/image`;image.alt=person.name||person.id;image.loading="lazy";card.append(image);}
    else card.append(element("div","person-cover"));
    card.append(element("h2","",person.name||"Sin nombre"),element("p","person-id",person.id));
    const meta=element("div","person-meta");meta.append(element("span","",`${person.sample_count} muestras`),element("span","",person.monitored?"Historial activo":"Historial pausado"));card.append(meta);
    const button=element("button","button","Ver y editar");button.addEventListener("click",()=>openPerson(person).catch(e=>toast(e.message,true)));card.append(button);root.append(card);
  }
}
$("people-search").addEventListener("input",renderPeople);
async function openEnrollment(face) {
  if(!face || !state.session)throw new Error("La sesión de cámara ya no está disponible");
  const session=state.session;
  await api("/api/captures/pin","POST",{session_id:session,capture_token:face.capture_token});
  await loadPeople();
  state.selected={...face,session,source:"camera"};
  showEnrollment(face,face.track_id,"Se guardará esta captura exacta. Caduca después de 60 segundos.");
}
function showEnrollment(face,title,description) {
  $("enroll-image").src=face.thumbnail;$("enroll-track").textContent=title;
  $("enroll-track").nextElementSibling.textContent=description;
  $("enroll-target").replaceChildren(new Option("Nueva persona",""));
  state.people.forEach(p=>$("enroll-target").add(new Option(`${p.name||p.id} · ${p.sample_count} muestras`,p.id)));
  $("enroll-target").value=face.person_id||"";$("enroll-name").value="";$("enroll-name-field").hidden=!!face.person_id;
  $("enroll-error").hidden=true;$("enroll-dialog").showModal();
  (face.person_id?$("enroll-target"):$("enroll-name")).focus();
}
$("enroll-target").addEventListener("change",()=>$("enroll-name-field").hidden=!!$("enroll-target").value);
$("enroll-form").addEventListener("submit",async event=>{
  event.preventDefault();const button=$("enroll-submit");button.disabled=true;$("enroll-error").hidden=true;
  try{
    const face=state.selected,body={capture_token:face.capture_token,name:$("enroll-name").value.trim(),person_id:$("enroll-target").value||null};
    const imported=face.source==="import";
    if(imported)body.import_id=face.import_id;else body.session_id=face.session;
    const person=await api(imported?"/api/imports/enroll":"/api/enroll","POST",body);
    if(imported){
      face.card.querySelector("button").disabled=true;
      face.card.querySelector("button").textContent="Muestra guardada";
      face.card.querySelector(".import-face-status").textContent=`Guardada: ${person.name||person.id} · ${person.id}`;
      face.card.classList.add("saved");
    }
    $("enroll-dialog").close();toast(`Muestra guardada · ${person.name||person.id}`);await loadPeople();
  }
  catch(e){$("enroll-error").textContent=e.message;$("enroll-error").hidden=false;}
  finally{button.disabled=false;}
});
function updateImportControls() {
  const unavailable=state.status?.state!=="ready";
  $("pick-images").disabled=imports.busy||unavailable;
  $("pick-folder").disabled=imports.busy||unavailable;
  $("clear-import").disabled=imports.busy||!imports.rows.length;
  $("stop-import").hidden=!imports.busy;
  $("stop-import").disabled=imports.cancel;
}
$("open-import").addEventListener("click",()=>{
  $("import-panel").hidden=false;updateImportControls();
  $("import-panel").scrollIntoView({behavior:"auto",block:"start"});
  if(state.status?.state!=="ready")$("import-status").textContent="El motor debe estar listo para analizar imágenes. Revisa el aviso de la parte superior.";
});
$("pick-images").addEventListener("click",()=>$("image-files").click());
$("pick-folder").addEventListener("click",()=>$("image-folder").click());
$("stop-import").addEventListener("click",()=>{
  imports.cancel=true;updateImportControls();
  $("import-status").textContent="Se detendrá la cola cuando termine la imagen actual. Puedes guardar las caras ya detectadas.";
});
for(const id of ["image-files","image-folder"]){
  $(id).addEventListener("change",async event=>{
    const files=[...event.target.files];event.target.value="";
    try{await importImages(files);}catch(error){toast(error.message,true);}
  });
}
async function discardImportRow(row) {
  if(row.importId)await api(`/api/imports/${encodeURIComponent(row.importId)}`,"DELETE");
  row.node.remove();imports.rows=imports.rows.filter(item=>item!==row);updateImportControls();
}
$("clear-import").addEventListener("click",async()=>{
  imports.busy=true;updateImportControls();
  try{
    for(const row of [...imports.rows])await discardImportRow(row);
    $("import-status").textContent="Revisión limpiada. Las personas y muestras que guardaste se conservan.";
  }catch(error){toast(error.message,true);}
  finally{imports.busy=false;updateImportControls();}
});
async function importImages(selected) {
  if(imports.busy||!selected.length)return;
  const files=selected.filter(file=>/\.(jpe?g|png|webp)$/i.test(file.name)||["image/jpeg","image/png","image/webp"].includes(file.type));
  if(!files.length)throw new Error("No hay imágenes compatibles. Selecciona JPG, PNG o WebP.");
  if(files.length+imports.rows.length>50)throw new Error("Puedes revisar hasta 50 imágenes a la vez. Limpia la revisión anterior o selecciona menos archivos.");
  imports.busy=true;imports.cancel=false;updateImportControls();
  let completed=0,errors=0,faces=0;
  const ignored=selected.length-files.length;
  try{
    for(const file of files){
      if(imports.cancel)break;
      const name=file.webkitRelativePath||file.name;
      const node=element("article","import-image"),heading=element("div","import-image-heading");
      const title=element("h3","",name),status=element("p","secondary","Procesando…"),discard=element("button","text-button","Descartar imagen");
      discard.disabled=true;heading.append(title,discard);node.append(heading,status);
      const row={node,importId:null};imports.rows.push(row);$("import-results").append(node);
      discard.addEventListener("click",()=>discardImportRow(row).catch(e=>toast(e.message,true)));
      $("import-status").textContent=`Procesando ${completed+1} de ${files.length}: ${name}`;
      try{
        const maxBytes=state.status?.import_limits?.max_file_bytes||20*1024*1024;
        if(file.size>maxBytes)throw new Error("La imagen supera los 20 MiB permitidos");
        const response=await fetch("/api/imports/analyze",{method:"POST",headers:{"X-Local-App":"1","Content-Type":"application/octet-stream"},body:file,signal:AbortSignal.timeout(120000)});
        const result=await readResponse(response);row.importId=result.import_id;faces+=result.faces.length;
        status.textContent=result.faces.length?`${result.faces.length} caras detectadas. Guarda manualmente las que quieras registrar.`:"No se detectaron caras en esta imagen.";
        if(result.faces.length===result.face_limit)status.textContent+=` Se alcanzó el límite de ${result.face_limit} caras por imagen; puedes ampliarlo en Configuración.`;
        const grid=element("div","import-faces");
        for(const face of result.faces){
          const card=element("div","import-face"),image=element("img","import-thumb");
          image.src=face.thumbnail;image.alt=`Cara ${face.face_number} detectada en ${file.name}`;
          const message=face.suggested_person_id?`Posible coincidencia: ${face.suggested_name||face.suggested_person_id} · Similitud ${face.similarity.toFixed(3)}`:face.reason||"Sin persona asignada";
          const details=element("p","import-face-status",message),save=element("button","button",face.suggested_person_id?"Revisar y añadir":"Guardar cara");
          save.disabled=!face.usable;
          save.addEventListener("click",()=>openImportedFace(row,face,card).catch(e=>toast(e.message,true)));
          card.append(image,element("strong","",`Cara ${face.face_number}`),details,save);grid.append(card);
        }
        node.append(grid);
      }catch(error){errors++;status.textContent=error.name==="TimeoutError"?"Se agotó el tiempo de análisis. Puedes volver a intentar con esta imagen.":error.message;status.classList.add("danger-text");}
      finally{completed++;discard.disabled=false;}
    }
    $("import-status").textContent=`${imports.cancel?"Cola detenida. ":""}${completed} de ${files.length} imágenes procesadas · ${faces} caras · ${errors} errores${ignored?` · ${ignored} archivos no compatibles omitidos`:""}. Selecciona cada cara para guardarla.`;
  }finally{imports.busy=false;updateImportControls();}
}
async function openImportedFace(row,face,card) {
  await loadPeople();
  state.selected={...face,person_id:face.suggested_person_id,source:"import",import_id:row.importId,card};
  showEnrollment(state.selected,`Cara ${face.face_number}`,"Se guardará esta cara de la imagen. Las capturas importadas caducan a los 30 minutos del análisis.");
}
async function openPerson(person) {
  state.person=person;$("person-title").textContent=person.id;$("person-name").value=person.name;$("person-monitored").checked=!!person.monitored;
  await renderSamples();$("person-dialog").showModal();
}
async function renderSamples() {
  const samples=await api(`/api/people/${state.person.id}/samples`),root=$("person-samples");root.replaceChildren();
  if(!samples.length){root.append(element("p","secondary","Todavía no hay muestras. Añádelas desde imágenes o desde la cámara eligiendo este ID."));return;}
  for(const sample of samples){
    const card=element("div","sample"),image=element("img");image.src=`/api/samples/${sample.id}/image`;image.alt="Muestra facial guardada";
    const compatible=!state.status?.model_key || state.status.model_key===sample.model_key;
    card.append(image,element("small",compatible?"":"incompatible",compatible?`Enfoque ${sample.sharpness.toFixed(1)}`:"Pertenece a otro modelo"));
    const button=element("button","text-button danger-text","Eliminar muestra");button.addEventListener("click",async()=>{
      if(!await confirmAction("Eliminar muestra","Se borrará esta foto y su vector facial. El ID de la persona se conserva."))return;
      try{await api(`/api/samples/${sample.id}`,"DELETE");await renderSamples();await loadPeople();toast("Muestra eliminada");}catch(e){toast(e.message,true);}
    });card.append(button);root.append(card);
  }
}
$("person-form").addEventListener("submit",async event=>{
  event.preventDefault();const button=event.submitter;button.disabled=true;
  try{await api(`/api/people/${state.person.id}`,"PATCH",{name:$("person-name").value.trim(),monitored:$("person-monitored").checked});$("person-dialog").close();await loadPeople();toast("Registro actualizado");}
  catch(e){toast(e.message,true);}finally{button.disabled=false;}
});
function confirmAction(title,text) {
  $("confirm-title").textContent=title;$("confirm-text").textContent=text;$("confirm-dialog").showModal();
  return new Promise(resolve=>{confirmResolve=resolve;});
}
$("confirm-ok").addEventListener("click",()=>{$("confirm-dialog").close();confirmResolve?.(true);confirmResolve=null;});
$("confirm-cancel").addEventListener("click",()=>{$("confirm-dialog").close();confirmResolve?.(false);confirmResolve=null;});
$("confirm-dialog").addEventListener("cancel",()=>{confirmResolve?.(false);confirmResolve=null;});
$("delete-person").addEventListener("click",async()=>{
  if(!await confirmAction("Eliminar persona",`Se eliminarán ${state.person.id}, todas sus muestras y todas sus apariciones. Esta acción no puede deshacerse.`))return;
  try{await api(`/api/people/${state.person.id}`,"DELETE");$("person-dialog").close();await loadPeople();toast("Persona y datos eliminados");}catch(e){toast(e.message,true);}
});
async function loadHistory() {
  const pid=$("history-person").value,filter=pid?`&person_id=${encodeURIComponent(pid)}`:"";
  const data=await api(`/api/events?offset=${state.historyOffset}&limit=50${filter}`),body=$("history-body");body.replaceChildren();
  for(const event of data.items){const row=element("tr"),person=element("td");person.append(element("strong","",event.name||event.person_id),element("small","",event.person_id));row.append(person,element("td","",date(event.first_seen)),element("td","",date(event.last_seen)),element("td","",event.observations),element("td","",event.best_score.toFixed(3)));body.append(row);}
  $("history-summary").textContent=`${data.total} apariciones`;
  $("history-empty").hidden=!!data.items.length;
  $("history-prev").disabled=state.historyOffset===0;$("history-next").disabled=state.historyOffset+50>=data.total;
  $("history-page").textContent=`Página ${Math.floor(state.historyOffset/50)+1}`;
  $("export-csv").href="/api/events.csv"+(pid?`?person_id=${encodeURIComponent(pid)}`:"");
}
$("history-person").addEventListener("change",()=>{state.historyOffset=0;loadHistory().catch(e=>toast(e.message,true));});
$("history-prev").addEventListener("click",()=>{state.historyOffset=Math.max(0,state.historyOffset-50);loadHistory().catch(e=>toast(e.message,true));});
$("history-next").addEventListener("click",()=>{state.historyOffset+=50;loadHistory().catch(e=>toast(e.message,true));});
$("clear-history").addEventListener("click",async()=>{
  if(!await confirmAction("Vaciar todo el historial","Se eliminarán todas las apariciones de todas las personas. Se conservarán sus IDs y muestras."))return;
  try{await api("/api/events","DELETE");state.historyOffset=0;await loadHistory();toast("Historial eliminado");}catch(e){toast(e.message,true);}
});
const fields=[
  ["similarity_threshold","Umbral de similitud",.1,.95,.01,"Más alto exige una coincidencia mayor."],
  ["ambiguity_margin","Margen entre personas",0,.5,.01,"Diferencia mínima frente al segundo candidato."],
  ["confirmation_frames","Fotogramas para confirmar",1,20,1,"Coincidencias consecutivas antes de mostrar un nombre."],
  ["analysis_fps","Análisis máximos por segundo",1,30,1,"El vídeo puede seguir a 30 FPS."],
  ["min_face_size","Tamaño mínimo de cara (px)",20,400,1,"Se mide en el fotograma enviado al servidor."],
  ["min_sharpness","Enfoque mínimo",0,1000,1,"Varianza del Laplaciano; aumenta para rechazar desenfoque."],
  ["frame_width","Ancho máximo del envío (px)",320,1920,1,"Más resolución ayuda con caras pequeñas y añade carga."],
  ["event_gap_seconds","Separación entre apariciones (s)",2,3600,1,"Una ausencia mayor abre una nueva aparición."],
  ["retention_days","Conservar historial (días)",1,3650,1,"Los eventos antiguos se borran automáticamente."],
  ["max_faces","Caras máximas por análisis",1,50,1,"Objetivo inicial: probar con 1, 3 y 5 personas."],
  ["max_samples_per_person","Muestras máximas por persona",1,100,1,"Límite de referencia; recomendamos empezar con 5–10."],
  ["track_ttl_seconds","Conservar seguimiento (s)",.2,10,.1,"Tiempo antes de descartar un ID temporal ausente."]
];
function buildSettings() {
  if(!state.status)return;
  const settings=state.status.settings;
  if(!state.settingsBuilt){
    for(const [key,title,min,max,step,help] of fields){const label=element("label","field",title),input=element("input");input.type="number";input.name=key;input.value=settings[key];input.min=min;input.max=max;input.step=step;input.required=true;label.append(input,element("small","",help));$("settings-fields").append(label);}
    state.settingsBuilt=true;
  }
  const root=$("engine-details");root.replaceChildren();
  for(const [key,value] of [["Modelo",settings.model_pack],["Proveedor",state.status.provider||"No disponible"],["Entrada del detector",`${settings.detector_size} × ${settings.detector_size}`],["Umbral del detector",settings.detection_threshold],["Hilos de CPU",settings.inference_threads],["Contrato del modelo",state.status.model_key||"Modelos pendientes de instalar"]]){const row=element("div");row.append(element("dt","",key),element("dd","",String(value)));root.append(row);}
}
$("settings-form").addEventListener("submit",async event=>{
  event.preventDefault();const button=event.submitter;button.disabled=true;
  const settings={...state.status.settings};new FormData(event.target).forEach((value,key)=>settings[key]=Number(value));
  try{await api("/api/settings","PATCH",settings);await refreshStatus();toast("Parámetros guardados y aplicados");}
  catch(e){toast(e.message,true);}finally{button.disabled=false;}
});
showView(location.hash.slice(1)||"live");
refreshStatus();loadPeople().catch(e=>toast(e.message,true));enumerateCameras().catch(()=>{});drawOverlay();
setInterval(()=>{if(!document.hidden)refreshStatus();},5000);
setInterval(()=>{if(state.view==="history"&&!document.hidden)loadHistory().catch(()=>{});},3000);
