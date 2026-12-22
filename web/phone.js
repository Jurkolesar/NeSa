(() => {
  'use strict';
  const worker = document.body.classList.contains('worker');
  const person = worker ? new URLSearchParams(location.search).get('person') : 'MANAGER';
  const identity = () => worker ? person : (window.sessionPerson || 'MANAGER');
  const token = worker && new URLSearchParams(location.hash.slice(1)).get('token');
  if (worker && location.hash) history.replaceState(null, '', location.pathname + location.search);

  const panel = document.createElement('dialog');
  panel.className = 'phone-panel';
  panel.lang = worker ? 'sk' : 'en';
  const label = (office, field) => worker ? field : office;
  panel.setAttribute('aria-labelledby','phone-title');
  document.body.append(panel);
  const get = id => document.getElementById('phone-' + id);
  const set = (id,value) => { get(id).textContent = value; };
  const button = (action,label,style='') =>
    `<button type="button" class="phone-button ${style}" data-phone="${action}">${label}</button>`;
  const show = (title,content) => {
    panel.innerHTML = `<h2 id="phone-title"></h2>${content}`;
    set('title',title);
    if (!panel.open) panel.showModal();
  };
  const seen = new Set();
  const pending = [];
  let active, context, ringtone, sdk, inviting, starting;

  async function request(path, body, options={}) {
    const headers = new Headers(options.headers);
    if (worker) headers.set('Authorization',`Worker ${token}`);
    else if (document.body.classList.contains('crew')) headers.set('X-View-As', identity());
    if (body) headers.set('Content-Type','application/json');
    const res = await fetch(path,{...options,headers, method:body?'POST':'GET',
      credentials:worker?'omit':'same-origin', redirect:'error', cache:'no-store',
      body:body && JSON.stringify(body)});
    if (!res.ok) {
      const error = new Error(res.status===503 ? label('Calling is unavailable.','Služba hovorov nie je dostupná.') :
        res.status===401 || res.status===403 ? label('Access denied. Sign in again.','Prístup bol zamietnutý. Vyžiadajte si novú pozvánku.') :
        label(`Request failed (${res.status}). Check the work order.`,`Požiadavka zlyhala (${res.status}). Skontrolujte stav zákazky.`));
      error.status = res.status;
      throw error;
    }
    return options.stream ? res : res.json();
  }

  // Load the exact npm UMD build only when someone accepts a call.
  function livekit() {
    if (sdk) return sdk;
    sdk = new Promise((resolve,reject)=>{
      const script = document.createElement('script');
      script.src = 'https://cdn.jsdelivr.net/npm/livekit-client@2.26.3/dist/livekit-client.umd.js';
      script.integrity = 'sha384-g+JnYDMRw2v8aUuqGfwPsYxX6Zm+G0OyBebeLZJV60vNdvpbiNvrywpMOVpM5j0b';
      script.crossOrigin = 'anonymous';
      script.referrerPolicy = 'no-referrer';
      script.onload = () => resolve(window.LivekitClient);
      script.onerror = () => {
        sdk = null;
        reject(Error(label('Could not load LiveKit.','Nepodarilo sa načítať LiveKit.')));
      };
      document.head.append(script);
    });
    return sdk;
  }

  function tone() {
    if (context?.state !== 'running') return;
    for (const delay of [0,.3]) {
      const osc = context.createOscillator(), volume = context.createGain();
      const start = context.currentTime + delay;
      osc.frequency.value = delay ? 740 : 554;
      volume.gain.setValueAtTime(.08,start);
      volume.gain.exponentialRampToValueAtTime(.001,start+.25);
      osc.connect(volume).connect(context.destination);
      osc.start(start);
      osc.stop(start+.26);
    }
  }
  async function enableSound() {
    context ??= new AudioContext();
    await context.resume();
    tone();
    document.querySelectorAll('[data-phone="sound"]').forEach(b=>b.hidden=true);
  }
  function stopRing() {
    clearInterval(ringtone);
    navigator.vibrate?.(0);
  }

  function nextCall() {
    if (active) return;
    while (pending.length) {
      const event = pending.shift();
      const remaining = Date.parse(event.expires_at) - Date.now();
      if (!(remaining>0)) continue;
      const call = active = {event, audio:new Map(), abort:new AbortController()};
      if (event.auto) {
        accept(call);
        break;
      }
      show(event.caller_name || 'Elostirion',`<div class="phone-label phone-ring">${label('Incoming call','Prichádzajúci hovor')}</div>
        <p id="phone-topic"></p>
        <p>${label('Answering turns on your microphone.','Prijatím zapnete mikrofón a zadnú kameru.')}</p>
        <div class="phone-actions">${button('dismiss',label('Decline','Odmietnuť'))}${button('accept',label('Answer','Prijať'),'phone-accept')}</div>`);
      const topics = {manager:'Manager',dispatch:'Dispečing',field:'Terénny asistent',weather:'Upozornenie na počasie'};
      set('topic',[topics[event.kind],event.work_order_id].filter(Boolean).join(' · '));
      const ring = () => { tone(); navigator.vibrate?.([240,150,240]); };
      ring();
      ringtone = setInterval(ring,2400);
      call.timeout = setTimeout(()=>finish(call,label('Missed call','Zmeškaný hovor')),remaining);
      break;
    }
  }

  window.phoneEvent = event => {
    const who = identity();
    if (event?.type!=='incoming_call' || event.person_id!==who || !event.call_id) return;
    if (worker && (!token || event.kind==='manager')) return;
    if (!worker && who==='MANAGER' && event.kind!=='manager') return;
    if (!worker && who!=='MANAGER' && !['field','dispatch','weather'].includes(event.kind)) return;
    if (seen.has(event.call_id) || !(Date.parse(event.expires_at)>Date.now())) return;
    // The office page ignores a manager call that started before this tab.
    if (!worker && who==='MANAGER' && event.timestamp && Date.parse(event.timestamp)<performance.timeOrigin-1000) return;
    seen.add(event.call_id);
    pending.push(event);
    nextCall();
  };

  function detach(call,track) {
    const audio = call.audio.get(track);
    if (!audio) return;
    track.detach(audio);
    audio.remove();
    call.audio.delete(track);
  }
  function finish(call,message,failed=false) {
    if (!call || active!==call) return;
    active = null;
    clearInterval(call.frames);
    clearTimeout(call.timeout);
    call.abort.abort();
    stopRing();
    for (const track of call.audio.keys()) detach(call,track);
    call.video?.detach();
    call.room?.disconnect(true);
    panel.close();
    panel.replaceChildren();
    if (failed && !pending.length) {
      show(label('Connection failed','Spojenie zlyhalo'),`<p role="alert" id="phone-failure"></p>
        <div class="phone-actions">${button('dismiss',label('Close','Zavrieť'))}</div>`);
      set('failure',message);
      return;
    }
    if (message) {
      if (worker) set('state',message);
      else notify(message);
    }
    nextCall();
  }

  async function accept(call) {
    clearTimeout(call.timeout);
    stopRing();
    const e = call.event;
    if (!(Date.parse(e.expires_at)>Date.now())) return finish(call,label('Call expired.','Platnosť hovoru vypršala.'));
    show(e.caller_name,`<p id="phone-status" role="status">${label('Connecting…','Pripájam…')}</p>
      <video id="phone-camera" muted autoplay playsinline hidden></video>
      <div class="phone-actions" id="phone-actions">${button('end',label('End call','Ukončiť'),'phone-end')}</div>
      <p id="phone-result" role="status"></p>`);
    try {
      const [LK,access] = await Promise.all([livekit(),
        request(`/call_token?call_id=${encodeURIComponent(e.call_id)}`,null,{signal:call.abort.signal})]);
      if (active!==call) return;
      if (access.room!==e.room || access.person_id!==identity()) throw Error(label('Incorrect room.','Nesprávna miestnosť hovoru.'));
      const room = call.room = new LK.Room();
      const playback = (allowed=room.canPlaybackAudio) => {
        if (active!==call) return;
        const play = panel.querySelector('[data-phone="play"]');
        if (!allowed && !play) get('actions').insertAdjacentHTML('afterbegin',button('play',label('Enable audio','Zapnúť zvuk')));
        if (allowed) play?.remove();
      };
      room.on(LK.RoomEvent.TrackSubscribed,track=>{
        if (active!==call || track.kind!==LK.Track.Kind.Audio) return;
        const audio = track.attach();
        call.audio.set(track,audio);
        panel.append(audio);
        audio.play().catch(()=>playback(false));
      });
      room.on(LK.RoomEvent.TrackUnsubscribed,track=>detach(call,track));
      room.on(LK.RoomEvent.AudioPlaybackStatusChanged,playback);
      room.on(LK.RoomEvent.Disconnected,()=>{
        if (call.connected) finish(call,label('Call ended.','Hovor sa skončil.'));
        else finish(call,label('Check your network and LiveKit access.','Médiá sa nepripojili. Skontrolujte sieť a prístup k LiveKit.'),true);
      });
      room.on(LK.RoomEvent.Reconnecting,()=>{ if (active===call) set('status',label('Reconnecting…','Obnovujem spojenie…')); });
      room.on(LK.RoomEvent.Reconnected,()=>{ if (active===call) set('status',label('In call','Hovor prebieha')); });
      await room.connect(access.url,access.token);
      if (active!==call) return room.disconnect(true);
      const microphone = await room.localParticipant.setMicrophoneEnabled(true);
      if (active!==call) {
        microphone?.track?.stop();
        return room.disconnect(true);
      }
      get('actions').insertAdjacentHTML('afterbegin',button('mute',label('Mute','Stíšiť mikrofón')));
      call.connected = true;
      set('status',label('In call','Hovor prebieha'));
      playback();
      if (worker || (e.kind==='field' && identity()!=='MANAGER')) {
        try {
          const camera = await room.localParticipant.setCameraEnabled(true,{facingMode:'environment'});
          if (active!==call) {
            camera?.track?.stop();
            return room.disconnect(true);
          }
          call.video = camera.track;
          call.video.attach(get('camera'));
          get('camera').hidden = false;
          if (e.kind==='field' && worker) get('actions').insertAdjacentHTML('afterbegin',button('photo','Odoslať detail','phone-accept'));
          if (e.kind==='field') armWatch(call);
        } catch {
          if (active===call) set('result',label('Camera is off. The call continues with audio.','Kamera nie je dostupná. Hovor pokračuje iba so zvukom.'));
        }
      }
    } catch (err) {
      finish(call,err.status ? err.message : label('Check your network and microphone permissions.','Hovor sa nepodarilo spojiť. Skontrolujte sieť a povolenie mikrofónu.'),true);
    }
  }

  function armWatch(call) {
    const tick = () => sample(call).catch(err => {
      if (active!==call || err.name==='AbortError') return;
      if (err.status===403 || err.status===503) clearInterval(call.frames);
      if (get('result')) set('result', err.message);
    });
    call.frames = setInterval(tick, 8000);
    setTimeout(tick, 1500);
  }

  async function sample(call) {
    if (active!==call || call.event.kind!=='field') return;
    const video = get('camera');
    if (!video?.videoWidth || video.readyState<2) return;
    const canvas = document.createElement('canvas');
    const scale = Math.min(1, 960/Math.max(video.videoWidth, video.videoHeight));
    canvas.width = Math.round(video.videoWidth*scale);
    canvas.height = Math.round(video.videoHeight*scale);
    canvas.getContext('2d').drawImage(video,0,0,canvas.width,canvas.height);
    const {call_id,work_order_id} = call.event;
    const result = await request('/live_frame',{call_id,work_order_id,image:canvas.toDataURL('image/jpeg',.8).split(',')[1]},
      {signal:call.abort.signal});
    if (active!==call) return;
    const sentence = result.observation || result.defect || 'Unclear';
    set('result', worker
      ? `${sentence} Nie každé políčko. Snímka neschvaľuje prácu.`
      : `${sentence} Sampled every few seconds, not every frame. This does not approve the climb.`);
  }

  async function snapshot(call) {
    const video = get('camera');
    if (!video.videoWidth || video.readyState<2) throw Error('Počkajte na obraz z kamery.');
    const canvas = document.createElement('canvas');
    const scale = Math.min(1,1600/Math.max(video.videoWidth,video.videoHeight));
    canvas.width = Math.round(video.videoWidth*scale);
    canvas.height = Math.round(video.videoHeight*scale);
    canvas.getContext('2d').drawImage(video,0,0,canvas.width,canvas.height);
    set('result','Odosielam snímku…');
    const {call_id,work_order_id} = call.event;
    const result = await request('/closeup',{call_id,work_order_id,image:canvas.toDataURL('image/jpeg',.87).split(',')[1]},
      {signal:call.abort.signal});
    if (active!==call) return;
    const verdict = result.confirms_defect==null ? 'Neurčité' : result.confirms_defect ? 'Porucha potvrdená' : 'Porucha nepotvrdená';
    set('result',`${verdict} · ${result.observation} ${result.needs_review?'Potrebná kontrola.':''} Snímka nenahrádza bezpečnostnú kontrolu.`);
  }

  // Office controls are regenerated with the dashboard. Keep the call itself
  // outside <main> so an SSE refresh cannot tear down connected media.
  const selectedPeople = new Map();
  document.addEventListener('change',event=>{
    const group = event.target.closest('.phone-tools');
    if (group && event.target.tagName==='SELECT') selectedPeople.set(group.dataset.order,event.target.value);
  });
  function technicians(selected) {
    return data.technicians.map(t=>`<option value="${esc(t.id)}" ${selected===t.id?'selected':''}>${esc(t.name)} · ${esc(t.id)}</option>`).join('');
  }
  window.phoneControls = () => !data.calls_enabled ?
    '<section class="phone-tools panel muted">Calling is not configured on this server.</section>' :
    `<section class="phone-tools panel">
    ${button('manager','Call manager','phone-accept')}
    ${context?.state==='running'?'':button('sound','Enable ringtone')}
    ${data.technicians.length ? `<select aria-label="Technician to invite">${technicians(selectedPeople.get(undefined))}</select>${button('invite','Create invitation')}`:''}
    </section>`;
  window.phoneOrder = o => {
    if (!data.calls_enabled || !['approved','in_progress'].includes(o.status) || o.weather_stop) return '';
    const dispatch = o.status==='approved' && o.dispatch?.dispatch!=='accepted' && data.technicians.length;
    const field = o.technician_id && (data.demo || o.dispatch?.dispatch==='accepted');
    if (!dispatch && !field) return '';
    return `<div class="phone-tools" data-order="${esc(o.id)}">
      ${dispatch ? `<select aria-label="Technician to dispatch">${technicians(o.dispatch?.next_technician_id || selectedPeople.get(o.id) || o.technician_id)}</select>${button('dispatch','Dispatch call')}`:''}
      ${field ? button('field',`Field call · ${esc(o.technician_id)}`):''}
    </div>`;
  };

  async function invite(person_id) {
    if (inviting) return;
    inviting = true;
    try {
      const access = await request('/worker_access',{person_id});
      if (active) return notify('Try inviting again after the call.');
      const url = new URL('/worker.html',location.origin);
      url.searchParams.set('person',person_id);
      url.hash = new URLSearchParams({token:access.token}).toString();
      show('Private invitation',`<p id="phone-expiry"></p>
        <input readonly aria-label="Technician link" id="phone-link">
        <div class="phone-actions">${button('dismiss','Close')}${button('copy','Copy link','phone-accept')}</div>`);
      get('link').value = url.href;
      set('expiry',`For ${person_id} only · Expires at ${new Date(access.expires_at).toLocaleTimeString()}`);
    } finally { inviting = false; }
  }
  async function startLine() {
    if (starting || active) return notify('End the current call first.');
    const place = data?.place;
    if (!place?.work_order_id) return notify('No active job.');
    starting = true;
    try {
      const event = await request('/calls',{kind:'field',person_id:identity(),work_order_id:place.work_order_id},
        {headers:{'Idempotency-Key':crypto.randomUUID()}});
      window.phoneEvent({...event,type:'incoming_call',auto:true});
    } finally { starting = false; }
  }
  async function start(kind,group) {
    if (starting || active) return notify('End the current call first.');
    const work_order_id = group.dataset.order || null;
    const person_id = kind==='manager' ? 'MANAGER' : kind==='field' ?
      data.orders.find(o=>o.id===work_order_id)?.technician_id : group.querySelector('select').value;
    if (!person_id) return notify('Select a technician.');
    starting = true;
    try {
      const event = await request('/calls',{kind,person_id,work_order_id},
        {headers:{'Idempotency-Key':crypto.randomUUID()}});
      if (kind==='manager') {
        if (!active && seen.has(event.call_id)) notify('Call already handled. Wait for the invitation to expire.');
        window.phoneEvent({...event,type:'incoming_call'});
      }
      else notify(`Calling · ${person_id}`);
    } finally { starting = false; }
  }

  function dismiss() {
    if (active) finish(active,label('Call ended.','Hovor sa skončil.'));
    else { panel.close(); panel.replaceChildren(); }
  }
  panel.addEventListener('cancel',event=>{ event.preventDefault(); dismiss(); });
  document.addEventListener('click',async event=>{
    const target = event.target.closest('[data-phone]');
    if (!target || target.disabled) return;
    const action = target.dataset.phone;
    const group = target.closest('.phone-tools');
    const call = active;
    target.disabled = true;
    try {
      if (action==='sound') await enableSound();
      if (action==='accept' && call) await accept(call);
      if (action==='end' || action==='dismiss') dismiss();
      if (action==='play') {
        const playback = Array.from(call.audio.values(),audio=>audio.play());
        await Promise.all([call.room.startAudio(),...playback]);
        target.remove();
      }
      if (action==='mute') {
        const local = call.room.localParticipant;
        await local.setMicrophoneEnabled(!local.isMicrophoneEnabled);
        target.textContent = local.isMicrophoneEnabled ? label('Mute','Stíšiť mikrofón') : label('Unmute','Zapnúť mikrofón');
      }
      if (action==='photo' && call?.event.kind==='field') await snapshot(call);
      if (!worker && action==='line') await startLine();
      if (!worker && action==='invite') await invite(group.querySelector('select').value);
      if (!worker && ['manager','dispatch','field'].includes(action)) await start(action,group);
      if (!worker && action==='copy') {
        get('link').select();
        await navigator.clipboard.writeText(get('link').value);
        target.textContent = 'Copied';
      }
    } catch (err) {
      if (err.name==='AbortError') return;
      if (call && active===call && get('result')) set('result',err.message);
      else if (worker) set('state',err.message);
      else if (get('link')) set('expiry','Copy the selected link manually.');
      else notify(err.message);
    } finally { target.disabled = false; }
  });

  let listening;
  async function listen() {
    if (!person || !token) return set('state','Otvorte súkromný odkaz z pozvánky od dispečera.');
    const controller = listening = new AbortController();
    let lastId = '', once = false;
    while (!controller.signal.aborted) {
      try {
        const res = await request(once?'/events?once=true':'/events',null,{
          stream:true,signal:controller.signal,headers:lastId ? {'Last-Event-ID':lastId} : {}
        });
        set('state','Čakám na prichádzajúci hovor');
        const reader = res.body.getReader(), decoder = new TextDecoder();
        let buffer = '';
        for (;;) {
          const {done,value} = await reader.read();
          if (done) break;
          buffer += decoder.decode(value,{stream:true});
          const lines = buffer.split('\n');
          buffer = lines.pop();
          for (const line of lines) {
            if (!line.startsWith('data:')) continue;
            const event = JSON.parse(line.slice(5));
            window.phoneEvent(event);
            if (event.id) lastId = String(event.id);
          }
        }
      } catch (err) {
        if (controller.signal.aborted) return;
        if ([401,403].includes(err.status)) return set('state',err.message);
        set('state','Obnovujem spojenie…');
      }
      once = true;
      await new Promise(resolve=>setTimeout(resolve,2000));
    }
  }
  if (worker) {
    set('person',person || 'Technik');
    document.querySelector('[data-phone="sound"]').hidden = !token || !person;
    listen();
  }
  window.addEventListener('pagehide',()=>{
    listening?.abort();
    pending.length = 0;
    dismiss();
    context?.close();
    context = null;
  });
  window.addEventListener('pageshow',event=>{ if (event.persisted && worker) listen(); });
})();
