// Kidoo Class — client. Hands-free listening, plays Miss Lily / Pip lines, shows pictures and grown-up screens.
(() => {
  const dummy = () => document.createElement("div");
  const $ = (id) => document.getElementById(id) || dummy();
  const screens = ["setup", "practice", "done", "parent"];
  const show = (id) => screens.forEach((s) => $(s).classList.toggle("hidden", s !== id));
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch {} },
  };

  let password = store.get("kidoo_pw") || "";
  let minutes = Number(store.get("kidoo_min")) || 20;
  let sessionId = null, typing = false, busy = false, ended = false;
  let timerHandle = null, secondsLeft = 0;

  // ---------------- Profiles (kept on this phone only; the nickname is never sent to the server) ----------------
  const AVATARS = ["🦁", "🐼", "🦊", "🐸", "🐨", "🦄", "🐬", "🚀", "🦖", "🐝", "🐯", "🌈"];
  const STICKERS = ["🌟", "🦖", "🚀", "🌈", "🦄", "🐬", "🍦", "🎈", "🏆", "🐝", "🦋", "🍩", "🐢", "⚽", "🎨", "🐙",
                    "🦁", "🐧", "🌻", "🍉", "🎸", "🛴", "🐨", "🦘", "🌙", "🍪", "🐳", "🎂", "🧩", "🚂"];
  const loadProfiles = () => { try { return JSON.parse(store.get("kidoo_profiles") || "[]"); } catch { return []; } };
  const saveProfiles = () => store.set("kidoo_profiles", JSON.stringify(profiles));
  let profiles = loadProfiles();
  if (!store.get("kidoo_mig_hf")) {                     // hands-free is now the default for everyone
    profiles.forEach((p) => (p.talkMode = "handsfree")); saveProfiles(); store.set("kidoo_mig_hf", "1");
  }
  let currentId = store.get("kidoo_current") || (profiles[0] && profiles[0].id) || null;
  const current = () => profiles.find((p) => p.id === currentId) || null;
  let editing = null, form = {};

  function renderProfiles() {
    const box = $("profiles"); box.innerHTML = "";
    profiles.forEach((p) => {
      const b = document.createElement("button");
      b.className = "profile" + (p.id === currentId ? " selected" : "");
      b.innerHTML = `<span class="av"></span><span class="nm"></span><br><span class="small"></span><span class="edit">✏️</span>`;
      b.querySelector(".av").textContent = p.avatar;
      b.querySelector(".nm").textContent = p.nick || "Child";
      b.querySelector(".small").textContent = `${p.age} yrs · ${p.gender} · ${p.talkMode === "handsfree" ? "hands-free" : "tap"} · ${(p.stickers || []).length}⭐`;
      b.onclick = (e) => {
        if (e.target.classList.contains("edit")) return openForm(p);
        currentId = p.id; store.set("kidoo_current", currentId); renderProfiles(); refreshStart();
      };
      box.appendChild(b);
    });
    if (!profiles.length) openForm(null);
  }

  function choose(groupId, val, cb) {
    document.querySelectorAll(`#${groupId} .choice`).forEach((b) => {
      b.classList.toggle("selected", b.dataset.val === String(val));
      b.onclick = () => { cb(b.dataset.val); choose(groupId, b.dataset.val, cb); };
    });
  }
  function openForm(p) {
    editing = p;
    form = p ? { talkMode: "handsfree", ...p } : { nick: "", age: 5, gender: "", talkMode: "handsfree", email: "", keepReports: false, avatar: AVATARS[profiles.length % AVATARS.length] };
    $("pf-email").value = form.email || "";
    $("pf-keep").checked = !!form.keepReports;
    $("pf-saved-wrap").classList.toggle("hidden", !(p && (p.reports || []).length));
    $("pf-saved-n").textContent = p ? (p.reports || []).length : 0;
    $("pf-saved").onclick = () => p && openSaved(p);
    $("pf-saved-del").onclick = () => { if (p) { p.reports = []; saveProfiles(); $("pf-saved-wrap").classList.add("hidden"); } };
    $("profile-form").classList.remove("hidden");
    $("pf-delete").classList.toggle("hidden", !p);
    $("pf-nick").value = form.nick;
    choose("pf-ages", form.age, (v) => (form.age = Number(v)));
    choose("pf-genders", form.gender, (v) => (form.gender = v));
    choose("pf-modes", form.talkMode, (v) => (form.talkMode = v));
    const av = $("pf-avatars"); av.innerHTML = "";
    AVATARS.forEach((a) => {
      const b = document.createElement("button"); b.textContent = a;
      b.className = a === form.avatar ? "selected" : "";
      b.onclick = () => { form.avatar = a; av.querySelectorAll("button").forEach((x) => x.classList.toggle("selected", x === b)); };
      av.appendChild(b);
    });
  }
  $("add-profile").onclick = () => openForm(null);
  $("pf-cancel").onclick = () => { if (profiles.length) $("profile-form").classList.add("hidden"); };
  $("pf-save").onclick = () => {
    form.nick = $("pf-nick").value.trim().slice(0, 15);
    form.email = $("pf-email").value.trim().slice(0, 120);
    form.keepReports = $("pf-keep").checked;
    if (!form.keepReports) form.reports = [];          // turning it off deletes saved reports
    if (!form.gender) { $("setup-msg").textContent = "Please choose boy or girl."; return; }
    $("setup-msg").textContent = "";
    if (editing) Object.assign(editing, form);
    else {
      const p = { ...form, id: "p" + Date.now(), stickers: [], history: [] };
      profiles.push(p); currentId = p.id; store.set("kidoo_current", currentId);
    }
    saveProfiles(); $("profile-form").classList.add("hidden"); renderProfiles(); refreshStart();
  };
  $("pf-delete").onclick = () => {
    if (!editing || !confirmDelete()) return;
    profiles = profiles.filter((p) => p !== editing); saveProfiles();
    currentId = profiles[0] ? profiles[0].id : null; store.set("kidoo_current", currentId || "");
    $("profile-form").classList.add("hidden"); renderProfiles(); refreshStart();
  };
  let deleteArmed = false;
  function confirmDelete() {           // tap twice to delete (no pop-up dialogs)
    if (deleteArmed) { deleteArmed = false; return true; }
    deleteArmed = true; $("pf-delete").textContent = "Tap again to delete";
    setTimeout(() => { deleteArmed = false; $("pf-delete").textContent = "Delete this child"; }, 3000);
    return false;
  }

  // ---------------- Setup ----------------
  $("pw").value = password;
  const refreshStart = () => { $("start").disabled = !($("pw").value && current()); };
  document.querySelectorAll("#mins .choice").forEach((b) => {
    b.classList.toggle("selected", Number(b.dataset.min) === minutes);
    b.onclick = () => {
      minutes = Number(b.dataset.min);
      document.querySelectorAll("#mins .choice").forEach((x) => x.classList.toggle("selected", x === b));
    };
  });
  $("pw").oninput = refreshStart;
  $("typing").checked = false;   // Chrome can restore a ticked box; voice is always the default
  renderProfiles(); refreshStart();
  fetch("/api/config").then((r) => r.json()).then((c) => {
    if (c.text_test_mode) $("typing-wrap").classList.remove("hidden");
    if (c.warnings && c.warnings.length) { $("server-warn").textContent = "⚠️ " + c.warnings.join(" "); $("server-warn").classList.remove("hidden"); }
  }).catch(() => {});

  async function api(path, opts = {}) {
    const res = await fetch(path, { ...opts, headers: { ...(opts.headers || {}), "X-App-Password": password } });
    if (!res.ok) {
      let msg = res.status === 401 ? "Wrong password." : "Something went wrong (" + res.status + ").";
      try { const j = await res.json(); if (j.detail && res.status !== 401) msg = j.detail; } catch {}
      throw new Error(msg);
    }
    return res.json();
  }

  $("start").onclick = async () => {
    password = $("pw").value.trim();
    typing = $("typing").checked;
    $("setup-msg").textContent = "";
    $("start").disabled = true;
    try {
      getAudioCtx();                       // unlock audio on this tap
      try { await ensureMic(); } catch (e) { if (!typing) throw e; }
      const prof = current();
      talkMode = prof.talkMode === "tap" ? "tap" : "handsfree";
      ambient = null;
      const amb = stream ? measureAmbient() : Promise.resolve();   // room noise, while the server gets ready
      const data = await api("/api/start", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ age: prof.age, minutes, gender: prof.gender, hour: new Date().getHours(), history: (prof.history || []).slice(-6) }),
      });
      store.set("kidoo_pw", password); store.set("kidoo_min", String(minutes));
      $("pip").classList.toggle("boy", prof.gender === "boy");
      sessionId = data.session_id; ended = false; autoListen = talkMode === "handsfree";
      await amb;
      kidTurns = 0; waits = []; discarded = 0; cues = { your_turn: null, fillers: [] }; takeCues(data.cues);
      $("type-form").classList.toggle("hidden", !typing);
      $("listen").classList.toggle("hidden", !stream);
      $("pause").classList.toggle("hidden", talkMode !== "handsfree");
      $("picture").classList.add("hidden");
      $("heard").textContent = "";
      show("practice");
      startTimer(data.seconds_left);
      await handleResponse(data);
    } catch (e) {
      $("setup-msg").textContent = e.message;
    } finally { refreshStart(); }
  };

  // ---------------- Timer & grown-up controls ----------------
  function startTimer(sec) {
    secondsLeft = sec; clearInterval(timerHandle);
    const tick = () => {
      const m = Math.floor(secondsLeft / 60), s = secondsLeft % 60;
      $("timer").textContent = `${m}:${String(s).padStart(2, "0")}`;
      secondsLeft = Math.max(0, secondsLeft - 1);
    };
    tick(); timerHandle = setInterval(tick, 1000);
  }
  let holdTimer = null;
  const exitBtn = $("grownup-exit");
  exitBtn.onpointerdown = () => { holdTimer = setTimeout(endSession, 1500); };
  exitBtn.onpointerup = exitBtn.onpointerleave = () => clearTimeout(holdTimer);

  $("pause").onclick = () => {          // hands-free only: pause / resume automatic listening
    autoListen = !autoListen;
    $("pause").textContent = autoListen ? "⏸" : "▶";
    if (!autoListen) { cancelListening(); setStatus("idle", "Paused. Tap 🎤 to talk."); }
    else if (!busy && !playing) openWindow(false);
  };

  async function endSession() {
    clearInterval(timerHandle); cancelListening(); stopPlayback(); ended = true;
    let summary = null;
    if (sessionId) {
      const f = new FormData(); f.append("session_id", sessionId);
      try { summary = (await api("/api/end", { method: "POST", body: f })).summary; } catch {}
    }
    sessionId = null;
    if (summary) showDone(summary); else show("setup");
  }

  // ---------------- Audio ----------------
  let audioCtx = null;
  function getAudioCtx() {
    if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    if (audioCtx.state === "suspended") audioCtx.resume();
    return audioCtx;
  }
  let stream = null;
  async function ensureMic() {
    if (stream) return;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch (e) { logError("microphone: " + (e && e.name)); throw new Error("Please allow the microphone, then press Start again."); }
  }

  // Room noise: measured once when the session starts (quiet part of 0.6 s), then slowly adjusted while nobody talks.
  // (Before, each listening window measured its first 0.3 s — a child who started talking at once was taken as "noise".)
  let ambient = null, discarded = 0;
  function measureAmbient() {
    return new Promise((resolve) => {
      try {
        const ctx = getAudioCtx(), src = ctx.createMediaStreamSource(stream), an = ctx.createAnalyser();
        an.fftSize = 1024; src.connect(an);
        const buf = new Float32Array(an.fftSize), vals = [];
        const t = setInterval(() => {
          an.getFloatTimeDomainData(buf);
          let sum = 0; for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
          vals.push(Math.sqrt(sum / buf.length));
          if (vals.length >= 12) {
            clearInterval(t); try { src.disconnect(); } catch {}
            vals.sort((a, b) => a - b);
            ambient = Math.min(0.03, Math.max(0.004, vals[Math.floor(vals.length * 0.3)]));
            resolve();
          }
        }, 50);
      } catch { ambient = 0.01; resolve(); }
    });
  }

  // Ready-made sounds from the server: "Your turn!" and little "Ooh!" / "Mm-hm!" fillers.
  let cues = { your_turn: null, fillers: [] };
  function takeCues(c) {
    if (!c) return;
    if (c.your_turn) cues.your_turn = c.your_turn;
    if (c.fillers) cues.fillers = c.fillers;
  }
  function playClip(b64) {
    return new Promise((resolve) => {
      if (!b64) return resolve();
      const a = new Audio("data:audio/mpeg;base64," + b64);
      a.onended = a.onerror = () => resolve();
      a.play().catch(() => resolve());
    });
  }
  async function sayYourTurn() {
    if (!cues.your_turn) return;
    showLine({ speaker: "teacher", text: "Your turn!" });
    $("teacher").classList.add("talking");
    await playClip(cues.your_turn);
    $("teacher").classList.remove("talking");
  }

  // ---------------- Listening ----------------
  // Tap mode:       the child taps 🎤 to talk and taps again when finished (a long pause also finishes).
  //                 Tapping while Miss Lily or Pip is talking stops them and starts listening.
  // Hands-free:     listens by itself after each line; talking over Miss Lily/Pip interrupts them.
  let talkMode = "tap", autoListen = false, kidTurns = 0, waits = [];
  const isLittle = () => ((current() || {}).age || 7) <= 5;
  const SILENCE_MS = () => (talkMode === "tap" ? 3500 : (isLittle() ? 2300 : 1800));
  const NUDGE_MS = 6000, GIVE_UP_MS = 14000, MAX_MS = 30000, MIN_SPEECH_MS = 250;   // short "yes" / "bye" count
  let win = null;        // the current listening window
  let listening = false;

  function pickType() {
    return ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"]
      .find((t) => window.MediaRecorder && MediaRecorder.isTypeSupported(t)) || "";
  }
  function setStatus(mode, text) {
    const b = $("listen");
    b.classList.remove("on", "hearing", "idle");
    if (mode && mode !== "busy") b.classList.add(mode);
    b.disabled = mode === "busy" && !playing;
    $("status").textContent = text;
  }

  // Open a listening window. duringPlayback=true → only listen for the child talking over the characters.
  function openWindow(duringPlayback) {
    if (ended || !sessionId || !stream || listening) return;
    listening = true;
    const ctx = getAudioCtx();
    const src = ctx.createMediaStreamSource(stream);
    const analyser = ctx.createAnalyser(); analyser.fftSize = 1024;
    src.connect(analyser);
    const buf = new Float32Array(analyser.fftSize);
    const chunks = [], type = pickType();
    const rec = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    rec.start(250);
    const w = { rec, chunks, src, duringPlayback, t0: performance.now(), speaking: false,
                speechStart: 0, lastLoud: 0, loudFrames: 0, speechFrames: 0, nudged: false };
    win = w;
    if (ambient === null) ambient = 0.01;
    if (!duringPlayback) { setStatus("on", talkMode === "tap" ? "I'm listening… tap 🎤 when you're done" : "I'm listening…");
                           $("practice").classList.add("kid-turn"); }

    w.timer = setInterval(() => {
      analyser.getFloatTimeDomainData(buf);
      let sum = 0; for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
      const rms = Math.sqrt(sum / buf.length), now = performance.now();
      // A bit stricter while the phone is talking, so its own voice doesn't count as the child.
      const thr = w.duringPlayback ? Math.max(0.045, ambient * 3) : Math.max(0.022, ambient * 2.5);
      const loud = rms > thr;
      if (loud) { w.loudFrames++; w.lastLoud = now; if (w.speaking) w.speechFrames++; }
      else {
        w.loudFrames = 0;
        if (!w.speaking && !w.duringPlayback) ambient = Math.min(0.03, ambient * 0.98 + rms * 0.02);   // slow follow
      }
      if (!w.speaking && w.loudFrames >= (w.duringPlayback ? 4 : 3)) {
        w.speaking = true; w.speechStart = now; w.speechFrames = w.loudFrames;
        if (w.duringPlayback) { w.duringPlayback = false; stopPlayback(); }   // child talked over them
        setStatus("hearing", "I'm listening…");
      }
      if (w.duringPlayback) return;
      if (w.speaking && now - w.lastLoud > SILENCE_MS()) return closeWindow(true);
      if (now - w.t0 > MAX_MS) return closeWindow(w.speaking);
      if (!w.speaking && talkMode === "handsfree") {
        if (now - w.t0 > NUDGE_MS && !w.nudged) { w.nudged = true; nudge(); }
        if (now - w.t0 > GIVE_UP_MS) return closeWindow(false);
      }
    }, 50);
  }

  async function nudge() {               // 6 s of silence: Miss Lily says "Your turn!"
    if (!win || win.speaking) return;
    const w = win; w.duringPlayback = true;          // don't count her voice as the child
    await sayYourTurn();
    if (win === w && !w.speaking) { w.duringPlayback = false; w.t0 = performance.now() - NUDGE_MS; }
  }

  function closeWindow(send) {
    const w = win; if (!w) return;
    clearInterval(w.timer); try { w.src.disconnect(); } catch {}
    win = null; listening = false; $("practice").classList.remove("kid-turn");
    const spokenMs = w.speaking ? (w.speechFrames * 50) : 0;
    w.rec.onstop = () => {
      if (send && spokenMs >= MIN_SPEECH_MS) {
        sendAudio(new Blob(w.chunks, { type: w.rec.mimeType || "audio/webm" }), w.rec.mimeType);
      } else if (!ended && !playing) {
        if (send && w.speaking) discarded++;
        if (send && autoListen) openWindow(false);                 // too short / just a noise: keep listening
        else setStatus("idle", "Tap 🎤 when you want to talk.");
      }
    };
    try { w.rec.stop(); } catch {}
  }
  function cancelListening() {
    const w = win; if (!w) return;
    clearInterval(w.timer); try { w.src.disconnect(); } catch {}
    win = null; listening = false; $("practice").classList.remove("kid-turn");
    w.rec.onstop = null; try { w.rec.stop(); } catch {}
  }

  // 🎤 button
  $("listen").onclick = () => {
    if (busy && !playing) return;
    getAudioCtx();
    if (playing) { stopPlayback(); cancelListening(); openWindow(false); return; }   // tap to interrupt
    if (listening && win && !win.duringPlayback) {                                    // tap to finish
      win.speaking = true; win.speechFrames = Math.max(win.speechFrames, MIN_SPEECH_MS / 50);
      return closeWindow(true);
    }
    openWindow(false);
  };

  async function sendAudio(blob, mime) {
    const ext = (mime || "").includes("mp4") ? "m4a" : (mime || "").includes("ogg") ? "ogg" : "webm";
    kidTurns++;
    const sentAt = performance.now();
    setBusy(true);
    const f0 = cues.fillers[Math.floor(Math.random() * cues.fillers.length)];
    if (f0) { const who = f0.speaker === "pip" ? "pip" : "teacher"; $(who).classList.add("talking");
              playClip(f0.audio).then(() => $(who).classList.remove("talking")); }   // "Ooh!" while we wait
    try {
      const f = new FormData(); f.append("session_id", sessionId); f.append("audio", blob, "speech." + ext);
      const data = await api("/api/turn", { method: "POST", body: f });
      waits.push({ total: Math.round(performance.now() - sentAt), ...(data.timing || {}) });
      $("heard").textContent = data.heard ? `“${data.heard}”` : "";
      await handleResponse(data);
    } catch (e) { logError("turn failed: " + e.message); showLine({ speaker: "teacher", text: e.message }); setBusy(false); setStatus("idle", "Tap 🎤 to try again."); }
  }

  // Typed turns (grown-up test mode)
  $("type-form").onsubmit = async (e) => {
    e.preventDefault();
    const text = $("type-text").value.trim();
    if (!text || busy || !sessionId) return;
    $("type-text").value = ""; kidTurns++;
    const sentAt = performance.now();
    setBusy(true);
    try {
      const data = await api("/api/turn_text", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId, text }),
      });
      waits.push({ total: Math.round(performance.now() - sentAt), ...(data.timing || {}) });
      $("heard").textContent = `“${text}”`;
      await handleResponse(data);
    } catch (err) { logError("typed turn failed: " + err.message); showLine({ speaker: "teacher", text: err.message }); setBusy(false); }
  };

  function setBusy(b) {
    busy = b; $("type-send").disabled = b;
    if (b) setStatus("busy", "Thinking…");
  }

  // ---------------- Playing the lines ----------------
  let playing = false, currentAudio = null, stopCurrent = null, interrupted = false;
  function stopPlayback() {
    interrupted = true;
    if (currentAudio) { try { currentAudio.pause(); } catch {} }
    if (stopCurrent) stopCurrent();
  }

  async function handleResponse(data) {
    takeCues(data.cues);
    setBusy(true);
    playing = true; interrupted = false;
    setStatus("busy", talkMode === "tap" ? "Listen… (tap 🎤 to talk now)" : "Listen…");
    $("listen").disabled = false;
    showChoices(false);
    const sid = data.session_id;
    const later = data.lines.map((l) => l.voice_id && !l.audio
      ? api("/api/voice", { method: "POST", headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ session_id: sid, voice_id: l.voice_id }) })
          .then((v) => v.audio).catch((e) => { logError("voice: " + e.message); return null; })
      : Promise.resolve(l.audio));
    if (talkMode === "handsfree" && autoListen && !typing && !data.ended) openWindow(true);   // child may talk over
    for (let i = 0; i < data.lines.length; i++) {
      const l = data.lines[i];
      if (interrupted) break;
      if (!l.audio && l.voice_id) l.audio = await later[i];
      if (l.picture) showPicture(l.picture);
      if (l.event === "clap") await clap();
      if (l.event === "sticker") pendingSticker = STICKERS[Math.floor(Math.random() * STICKERS.length)];
      await playLine(l);
    }
    playing = false;
    setBusy(false);
    if (data.ended) {
      cancelListening();
      ended = true; clearInterval(timerHandle);
      const sum = data.summary || {}; sessionId = null;
      if (sum.end_reason === "parent_needed") {
        const said = sum.child_said || [];
        $("parent-said").textContent = said.length ? "Last thing they said: “" + said[said.length - 1] + "”" : "";
        show("parent");
      } else showDone(sum);
      return;
    }
    if (data.choices) showChoices(true);        // "keep going?" → 👍 / 🛑 buttons (talking works too)
    if (interrupted) return;                    // the child already took over; a window is open
    if (win && win.duringPlayback) cancelListening();   // nothing said over them: start fresh (no echo in the clip)
    if (typing) { setStatus("idle", "Type, or tap 🎤 to talk"); return; }
    if (kidTurns < 3) await sayYourTurn();      // teach the rhythm at the start
    if (talkMode === "handsfree" && autoListen) openWindow(false);
    else {
      setStatus("idle", "Your turn! Tap 🎤 to talk.");
      const turnAt = kidTurns;
      setTimeout(() => { if (!ended && !busy && !listening && kidTurns === turnAt && kidTurns >= 3) sayYourTurn(); }, 8000);
    }
  }

  function showChoices(on) { $("choices").classList.toggle("hidden", !on); }
  async function sendChoice(c) {
    if (!sessionId || busy) return;
    showChoices(false); cancelListening(); kidTurns++;
    const sentAt = performance.now();
    setBusy(true);
    try {
      const data = await api("/api/choice", { method: "POST", headers: { "Content-Type": "application/json" },
                                              body: JSON.stringify({ session_id: sessionId, choice: c }) });
      waits.push({ total: Math.round(performance.now() - sentAt), ...(data.timing || {}) });
      $("heard").textContent = c === "continue" ? "👍" : "🛑";
      await handleResponse(data);
    } catch (e) { logError("choice failed: " + e.message); setBusy(false); setStatus("idle", "Tap 🎤 to try again."); }
  }
  $("choice-go").onclick = () => sendChoice("continue");
  $("choice-stop").onclick = () => sendChoice("stop");

  function showLine(l) {
    const pip = l.speaker === "pip";
    $("bubble").classList.toggle("pip", pip);
    $("bubble-name").textContent = pip ? "Pip" : "Miss Lily";
    $("bubble-text").textContent = l.text;
  }

  function playLine(l) {
    showLine(l);
    const who = l.speaker === "pip" ? "pip" : "teacher";
    $(who).classList.add("talking");
    return new Promise((resolve) => {
      let done = false;
      const finish = () => { if (done) return; done = true; $(who).classList.remove("talking"); currentAudio = null; stopCurrent = null; resolve(); };
      stopCurrent = finish;
      if (!l.audio) { setTimeout(finish, 1200 + l.text.length * 50); return; }
      const a = new Audio("data:audio/mpeg;base64," + l.audio);
      currentAudio = a;
      a.onended = a.onerror = finish;
      a.play().catch(finish);
    });
  }

  let pendingSticker = null;
  let picTimer = null;
  function showPicture(p) {
    $("pic-emoji").textContent = p.emoji; $("pic-label").textContent = p.label;
    const el = $("picture"); el.classList.remove("hidden");
    el.style.animation = "none"; void el.offsetWidth; el.style.animation = "";
    clearTimeout(picTimer); picTimer = setTimeout(() => el.classList.add("hidden"), 12000);
  }

  function clap() {
    return new Promise((resolve) => {
      try {
        const ctx = getAudioCtx(), claps = 16;
        for (let i = 0; i < claps; i++) {
          const t = ctx.currentTime + i * 0.1 + Math.random() * 0.05;
          const b = ctx.createBuffer(1, ctx.sampleRate * 0.05, ctx.sampleRate), d = b.getChannelData(0);
          for (let j = 0; j < d.length; j++) d[j] = (Math.random() * 2 - 1) * Math.exp(-j / (d.length / 6));
          const s = ctx.createBufferSource(); s.buffer = b;
          const f = ctx.createBiquadFilter(); f.type = "bandpass"; f.frequency.value = 1500 + Math.random() * 800;
          const g = ctx.createGain(); g.gain.value = 0.6;
          s.connect(f).connect(g).connect(ctx.destination); s.start(t);
        }
        $("teacher").classList.add("cheer"); $("pip").classList.add("cheer");
        setTimeout(() => { $("teacher").classList.remove("cheer"); $("pip").classList.remove("cheer"); resolve(); }, claps * 100 + 400);
      } catch { resolve(); }
    });
  }

  // ---------------- Grown-up screens ----------------
  let reportText = "", reportForEmail = "";
  function showDone(sum) {
    const prof = current();
    const sk = sum.skills || {};
    // Numbers + stickers stay on this phone (no words). Reports only if the parent turned "Keep reports" on.
    if (prof && sum.conversation && sum.conversation.length > 3) {
      if (pendingSticker) prof.stickers = [...(prof.stickers || []), pendingSticker];
      prof.history = [...(prof.history || []), {
        d: new Date().toISOString().slice(0, 10), q: sk.asked_question || 0, f: sk.full_answer || 0,
        s: sk.started_conversation || 0, r: sk.reacted_to_pip || 0, t: sum.talks || 0,
      }].slice(-30);
    }
    $("sticker-new").textContent = pendingSticker || "⭐";
    $("sticker-new").classList.toggle("hidden", !pendingSticker);
    pendingSticker = null;
    const book = (prof && prof.stickers) || [];
    $("sticker-count").textContent = book.length ? `Sticker collection: ${book.length}` : "";
    $("sticker-book").textContent = book.join(" ");

    $("sk-started").textContent = sk.started_conversation || 0;
    $("sk-asked").textContent = sk.asked_question || 0;
    $("sk-full").textContent = sk.full_answer || 0;
    $("sk-react").textContent = sk.reacted_to_pip || 0;
    $("sk-talks").textContent = sum.talks || 0;
    const sup = sum.support || [];
    $("sum-support").innerHTML = "";
    (sup.length ? sup : [{ step: "No practice steps finished yet", label: "" }]).forEach((x) => {
      const li = document.createElement("li"); li.textContent = x.label ? `${cap(x.step)}: ${x.label}` : x.step; $("sum-support").appendChild(li);
    });
    const an = sum.analysis || {};
    $("an-strengths").textContent = an.strengths || "—";
    $("an-help").textContent = an.needed_help || "—";
    $("an-trend").textContent = an.trend || "—";
    $("an-goal").textContent = an.next_goal || "—";
    $("sum-mission").textContent = sum.mission || "—";
    $("sum-tip").textContent = sum.home_tip || "—";

    const hist = (prof && prof.history) || [];
    $("progress-wrap").classList.toggle("hidden", hist.length < 1);
    const rows = hist.slice(-6).map((h) => `<tr><td>${h.d.slice(5)}</td><td>${h.q}</td><td>${h.f}</td><td>${h.r}</td><td>${h.t}</td></tr>`).join("");
    $("progress").innerHTML = `<tr><th>Date</th><th>❓</th><th>🗣️</th><th>👂</th><th>🎤</th></tr>` + rows;

    $("sum-conv").innerHTML = "";
    (sum.conversation || []).forEach((t) => { const p = document.createElement("p"); p.textContent = t; $("sum-conv").appendChild(p); });
    const t = sum.timing || {};
    const avgWait = waits.length ? (waits.reduce((a, w) => a + w.total, 0) / waits.length / 1000).toFixed(1) : null;
    $("sum-timing").textContent = avgWait
      ? `Speed: average wait ${avgWait}s after the child finished` +
        (t.turns ? ` (hearing ${(t.stt_ms / 1000).toFixed(1)}s · thinking ${(t.ai_ms / 1000).toFixed(1)}s · voice ${(t.voice_ms / 1000).toFixed(1)}s · internet ≈${Math.max(0, avgWait - (t.stt_ms + t.ai_ms + t.voice_ms) / 1000).toFixed(1)}s; slowest ${(t.slowest_ms / 1000).toFixed(1)}s)` : "")
      : "";
    const m = sum.models || {};
    $("sum-models").textContent = (Object.keys(m).length ? "AI: " + Object.entries(m).map(([k, v]) => `${k} ×${v}`).join(", ") : "") +
      ` · Too-short sounds ignored by the phone: ${discarded} · Nothing heard by the server: ${sum.stt_empty || 0}`;
    const errs = [...(sum.errors || []), ...clientErrors.slice(-10)];
    $("sum-errors").innerHTML = "";
    (errs.length ? errs : ["No errors"]).forEach((e) => { const li = document.createElement("li"); li.textContent = e; $("sum-errors").appendChild(li); });
    clientErrors = [];

    reportText = buildReport(sum, prof, sup, an, errs);
    // Email links on Android break when they are long, so the email gets the short part;
    // the whole report (with the conversation) is copied, ready to paste, or sent with "Share…".
    const cut = reportText.indexOf("--- The whole conversation ---");
    reportForEmail = (cut > 0 ? reportText.slice(0, cut) : reportText).slice(0, 1700) +
      "\n(The whole conversation is too long for an email link. To send it too, use “📤 Share…” in the app.)\n";
    if (prof && prof.keepReports) {
      prof.reports = [...(prof.reports || []), { d: new Date().toLocaleString(), text: reportText }].slice(-20);
    }
    if (prof) saveProfiles();
    $("kept-note").classList.toggle("hidden", !(prof && prof.keepReports));
    $("send-email").textContent = prof && prof.email ? "📧 Email report" : "📧 Email report (add email in profile)";
    $("copy-msg").textContent = "";
    show("done");
  }

  const cap = (x) => (x ? x[0].toUpperCase() + x.slice(1) : x);
  function buildReport(sum, prof, sup, an, errs) {
    const sk = sum.skills || {};
    const who = prof && prof.nick ? prof.nick : "your child";
    const L = [];
    L.push(`Kidoo Class — practice report for ${who} — ${new Date().toLocaleDateString()}`);
    L.push("This report was sent once from Kidoo Class. Kidoo does not keep a copy.");
    L.push("");
    L.push("--- Skills today ---");
    L.push(`Started a conversation: ${sk.started_conversation || 0}`);
    L.push(`Asked Pip a question: ${sk.asked_question || 0}`);
    L.push(`Full answers: ${sk.full_answer || 0}`);
    L.push(`Listened & reacted to Pip: ${sk.reacted_to_pip || 0}`);
    L.push(`Talks to the class: ${sum.talks || 0}`);
    L.push("");
    L.push("--- How much help was needed ---");
    (sup.length ? sup : [{ step: "no practice steps finished", label: "" }]).forEach((x) => L.push(`• ${cap(x.step)}${x.label ? ": " + x.label : ""}`));
    L.push("");
    L.push("--- Analysis ---");
    L.push(`Strengths: ${an.strengths || "—"}`);
    L.push(`Where help was needed: ${an.needed_help || "—"}`);
    L.push(`Compared with earlier sessions: ${an.trend || "—"}`);
    L.push(`Goal for next time: ${an.next_goal || "—"}`);
    L.push("");
    L.push(`Real-life mission: ${sum.mission || "—"}`);
    L.push(`Tip for home: ${sum.home_tip || "—"}`);
    L.push("");
    L.push("--- The whole conversation ---");
    (sum.conversation || []).forEach((t) => L.push(t));
    L.push("");
    L.push("--- Diagnostics ---");
    L.push($("sum-timing").textContent || "");
    L.push($("sum-models").textContent || "");
    if (sum.phone_hour !== undefined && sum.phone_hour !== null) L.push(`Phone time at start: ${sum.phone_hour}:00`);
    errs.forEach((e) => L.push("• " + e));
    L.push("");
    L.push("How Kidoo teaches: social-skills training (explain → model → practise → feedback → real-life practice), inspired by Hanen's Observe-Wait-Listen and least-to-most prompting. Not a therapy or diagnostic tool.");
    return L.join("\n");
  }

  $("send-email").onclick = async () => {
    const prof = current();
    const to = prof && prof.email ? encodeURIComponent(prof.email) : "";
    const subject = encodeURIComponent(`Kidoo Class report — ${new Date().toLocaleDateString()}`);
    let copied = false;
    try { await navigator.clipboard.writeText(reportText); copied = true; } catch {}
    const a = document.createElement("a");          // a real link opens the email app more reliably than location.href
    a.href = `mailto:${to}?subject=${subject}&body=${encodeURIComponent(reportForEmail)}`;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => {
      if (document.visibilityState === "visible") {
        $("copy-msg").textContent = "Email app didn't open? Tap “📤 Share…” and choose Gmail." +
          (copied ? " (The whole report is also copied — you can paste it into an email.)" : "");
      }
    }, 2500);
  };
  $("send-share").onclick = async () => {
    try {
      if (navigator.share) await navigator.share({ title: "Kidoo Class report", text: reportText });
      else { await navigator.clipboard.writeText(reportText); $("copy-msg").textContent = "Copied ✓ — paste it into an email"; }
    } catch (e) { if (e && e.name !== "AbortError") logError("share failed: " + e.message); }
  };
  $("copy-conv").onclick = async () => {
    try { await navigator.clipboard.writeText(reportText); $("copy-msg").textContent = "Copied ✓"; }
    catch { $("copy-msg").textContent = "Couldn't copy — use Share…"; }
  };

  // Saved reports (only when the parent chose "Keep reports on this phone")
  function openSaved(prof) {
    const list = $("saved-list"); list.innerHTML = "";
    $("saved-view").classList.add("hidden");
    (prof.reports || []).slice().reverse().forEach((r) => {
      const b = document.createElement("button"); b.className = "tiny-btn"; b.textContent = "📄 " + r.d;
      b.onclick = () => { $("saved-view").textContent = r.text; $("saved-view").classList.remove("hidden"); };
      list.appendChild(b);
    });
    if (!(prof.reports || []).length) list.textContent = "No saved reports.";
    show("saved");
  }
  $("saved-back").onclick = () => show("setup");

  // Errors on the phone: shown in Diagnostics and sent to the server log (no child words).
  let clientErrors = [];
  function logError(msg) {
    msg = String(msg).slice(0, 200);
    clientErrors.push("phone: " + msg);
    try {
      fetch("/api/client_log", { method: "POST", headers: { "Content-Type": "application/json", "X-App-Password": password },
        body: JSON.stringify({ message: msg, session_id: sessionId }) }).catch(() => {});
    } catch {}
  }
  window.addEventListener("error", (e) => logError(`${e.message} (${(e.filename || "").split("/").pop()}:${e.lineno})`));
  window.addEventListener("unhandledrejection", (e) => logError("promise: " + ((e.reason && e.reason.message) || e.reason)));

  $("again").onclick = () => { renderProfiles(); show("setup"); };
  $("parent-ok").onclick = () => show("setup");

  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
  show("setup");
})();
