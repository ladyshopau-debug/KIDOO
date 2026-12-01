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
  let minutes = Number(store.get("kidoo_min")) || 15;
  let sessionId = null, typing = false, handsFree = true, busy = false, ended = false;
  let timerHandle = null, secondsLeft = 0;

  // ---------------- Profiles (kept on this phone only; the nickname is never sent to the server) ----------------
  const AVATARS = ["🦁", "🐼", "🦊", "🐸", "🐨", "🦄", "🐬", "🚀", "🦖", "🐝", "🐯", "🌈"];
  const STICKERS = ["🌟", "🦖", "🚀", "🌈", "🦄", "🐬", "🍦", "🎈", "🏆", "🐝", "🦋", "🍩", "🐢", "⚽", "🎨", "🐙",
                    "🦁", "🐧", "🌻", "🍉", "🎸", "🛴", "🐨", "🦘", "🌙", "🍪", "🐳", "🎂", "🧩", "🚂"];
  const loadProfiles = () => { try { return JSON.parse(store.get("kidoo_profiles") || "[]"); } catch { return []; } };
  const saveProfiles = () => store.set("kidoo_profiles", JSON.stringify(profiles));
  let profiles = loadProfiles();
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
      b.querySelector(".small").textContent = `${p.age} yrs · ${p.gender} · ${(p.stickers || []).length} stickers`;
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
    form = p ? { ...p } : { nick: "", age: 5, gender: "", avatar: AVATARS[profiles.length % AVATARS.length] };
    $("profile-form").classList.remove("hidden");
    $("pf-delete").classList.toggle("hidden", !p);
    $("pf-nick").value = form.nick;
    choose("pf-ages", form.age, (v) => (form.age = Number(v)));
    choose("pf-genders", form.gender, (v) => (form.gender = v));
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
  renderProfiles(); refreshStart();
  fetch("/api/config").then((r) => r.json()).then((c) => {
    if (c.text_test_mode) $("typing-wrap").classList.remove("hidden");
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
      if (!typing) await ensureMic();
      const prof = current();
      const data = await api("/api/start", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ age: prof.age, minutes, gender: prof.gender }),
      });
      store.set("kidoo_pw", password); store.set("kidoo_min", String(minutes));
      $("pip").classList.toggle("boy", prof.gender === "boy");
      sessionId = data.session_id; ended = false; handsFree = true;
      $("type-form").classList.toggle("hidden", !typing);
      $("listen").classList.toggle("hidden", typing);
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

  $("pause").onclick = () => {
    handsFree = !handsFree;
    $("pause").textContent = handsFree ? "⏸" : "▶";
    if (!handsFree) { stopListening(false); setStatus("idle", "Paused. Tap the ear to talk."); }
    else if (!busy) startListening();
  };

  async function endSession() {
    clearInterval(timerHandle); stopListening(false); ended = true;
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
    } catch { throw new Error("Please allow the microphone, then press Start again."); }
  }

  // ---------------- Hands-free listening (voice activity detection) ----------------
  // Starts after the characters finish talking. Recording stops by itself after a pause.
  const SILENCE_MS = () => ((current() || {}).age <= 5 ? 1700 : 1300);   // little kids pause more mid-sentence
  const NO_SPEECH_MS = 12000;                          // nobody talked → go idle (tap the ear)
  const MAX_MS = 30000;
  let rec = null, chunks = [], vadTimer = null, listening = false;

  function pickType() {
    return ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"]
      .find((t) => window.MediaRecorder && MediaRecorder.isTypeSupported(t)) || "";
  }

  function setStatus(mode, text) {
    const b = $("listen");
    b.classList.remove("on", "hearing", "idle");
    if (mode) b.classList.add(mode);
    b.disabled = mode === "busy";
    $("status").textContent = text;
  }

  function startListening() {
    if (typing || ended || !sessionId || !stream || listening) return;
    listening = true; chunks = [];
    const ctx = getAudioCtx();
    const src = ctx.createMediaStreamSource(stream);
    const analyser = ctx.createAnalyser(); analyser.fftSize = 1024;
    src.connect(analyser);
    const buf = new Float32Array(analyser.fftSize);
    const type = pickType();
    rec = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    rec.start(250);
    setStatus("on", "I'm listening…");

    const t0 = performance.now();
    let floor = 0.01, calibrated = false, speaking = false, speechStart = 0, lastLoud = 0, loudFrames = 0;
    vadTimer = setInterval(() => {
      analyser.getFloatTimeDomainData(buf);
      let sum = 0; for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
      const rms = Math.sqrt(sum / buf.length), now = performance.now();
      if (!calibrated) {                                   // learn the room noise for 300 ms
        floor = Math.max(floor, rms);
        if (now - t0 > 300) calibrated = true;
        return;
      }
      const loud = rms > Math.max(0.02, floor * 2.5);
      if (loud) { loudFrames++; lastLoud = now; } else loudFrames = 0;
      if (!speaking && loudFrames >= 3) {                  // ~150 ms of voice = speech started
        speaking = true; speechStart = now; setStatus("hearing", "I'm listening…");
      }
      if (speaking && now - lastLoud > SILENCE_MS()) return finish(true);
      if (!speaking && now - t0 > NO_SPEECH_MS) return finish(false);
      if (now - t0 > MAX_MS) return finish(speaking);
    }, 50);

    function finish(send) {
      clearInterval(vadTimer); src.disconnect();
      stopListening(send, speaking ? performance.now() - speechStart : 0);
    }
  }

  function stopListening(send, spokenMs = 0) {
    clearInterval(vadTimer);
    if (!listening) return;
    listening = false;
    const r = rec; rec = null;
    if (!r) return;
    r.onstop = () => {
      if (send && spokenMs > 400) sendAudio(new Blob(chunks, { type: r.mimeType || "audio/webm" }), r.mimeType);
      else if (!ended) setStatus("idle", "Tap the ear when you want to talk.");
    };
    try { r.stop(); } catch {}
  }

  // The ear button: tap to talk when idle, tap to finish while listening.
  $("listen").onclick = () => {
    if (busy || typing) return;
    getAudioCtx();
    if (listening) stopListening(true, 1000);
    else startListening();
  };

  async function sendAudio(blob, mime) {
    const ext = (mime || "").includes("mp4") ? "m4a" : (mime || "").includes("ogg") ? "ogg" : "webm";
    setBusy(true);
    try {
      const f = new FormData(); f.append("session_id", sessionId); f.append("audio", blob, "speech." + ext);
      const data = await api("/api/turn", { method: "POST", body: f });
      $("heard").textContent = data.heard ? `“${data.heard}”` : "";
      await handleResponse(data);
    } catch (e) { showLine({ speaker: "teacher", text: e.message }); setBusy(false); setStatus("idle", "Tap the ear to try again."); }
  }

  // Typed turns (grown-up test mode)
  $("type-form").onsubmit = async (e) => {
    e.preventDefault();
    const text = $("type-text").value.trim();
    if (!text || busy || !sessionId) return;
    $("type-text").value = "";
    setBusy(true);
    try {
      const data = await api("/api/turn_text", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId, text }),
      });
      $("heard").textContent = `“${text}”`;
      await handleResponse(data);
    } catch (err) { showLine({ speaker: "teacher", text: err.message }); setBusy(false); }
  };

  function setBusy(b) {
    busy = b; $("type-send").disabled = b;
    if (b) setStatus("busy", "Thinking…");
  }

  // ---------------- Playing the lines ----------------
  async function handleResponse(data) {
    setBusy(true);
    setStatus("busy", "Listen…");
    for (const l of data.lines) {
      if (l.picture) showPicture(l.picture);
      if (l.event === "clap") await clap();
      if (l.event === "sticker") pendingSticker = STICKERS[Math.floor(Math.random() * STICKERS.length)];
      await playLine(l);
    }
    setBusy(false);
    if (data.ended) {
      ended = true; clearInterval(timerHandle);
      const sum = data.summary || {}; sessionId = null;
      if (sum.end_reason === "parent_needed") {
        const said = sum.child_said || [];
        $("parent-said").textContent = said.length ? "Last thing they said: “" + said[said.length - 1] + "”" : "";
        show("parent");
      } else showDone(sum);
      return;
    }
    if (typing) { $("status").textContent = "Type the child's answer"; return; }
    if (handsFree) setTimeout(startListening, 350);   // small gap so we don't hear the app's own voice
    else setStatus("idle", "Tap the ear when you want to talk.");
  }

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
    const done = () => $(who).classList.remove("talking");
    if (!l.audio) return new Promise((r) => setTimeout(() => { done(); r(); }, 1200 + l.text.length * 50));
    return new Promise((resolve) => {
      const a = new Audio("data:audio/mpeg;base64," + l.audio);
      a.onended = a.onerror = () => { done(); resolve(); };
      a.play().catch(() => { done(); resolve(); });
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
  function showDone(sum) {
    const prof = current();
    const sk = sum.skills || {};
    // keep only numbers + stickers on this phone
    if (prof && sum.conversation && sum.conversation.length > 3) {
      if (pendingSticker) prof.stickers = [...(prof.stickers || []), pendingSticker];
      prof.history = [...(prof.history || []), {
        d: new Date().toISOString().slice(0, 10), q: sk.asked_question || 0, f: sk.full_answer || 0,
        s: sk.started_conversation || 0, r: sk.reacted_to_pip || 0, t: sum.talks || 0,
      }].slice(-30);
      saveProfiles();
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
    $("sum-topic").textContent = sum.topic || "—";
    $("sum-mission").textContent = sum.mission || "—";
    $("sum-tip").textContent = sum.home_tip || "—";

    const hist = (prof && prof.history) || [];
    $("progress-wrap").classList.toggle("hidden", hist.length < 1);
    const rows = hist.slice(-6).map((h) => `<tr><td>${h.d.slice(5)}</td><td>${h.q}</td><td>${h.f}</td><td>${h.r}</td><td>${h.t}</td></tr>`).join("");
    $("progress").innerHTML = `<tr><th>Date</th><th>❓</th><th>🗣️</th><th>👂</th><th>🎤</th></tr>` + rows;

    $("sum-conv").innerHTML = "";
    (sum.conversation || []).forEach((t) => { const p = document.createElement("p"); p.textContent = t; $("sum-conv").appendChild(p); });
    const m = sum.models || {};
    $("sum-models").textContent = Object.keys(m).length ? "AI: " + Object.entries(m).map(([k, v]) => `${k} ×${v}`).join(", ") : "";
    $("copy-msg").textContent = "";
    show("done");
  }
  $("copy-conv").onclick = async () => {
    const text = Array.from($("sum-conv").children).map((p) => p.textContent).join("\n") + "\n\n" + $("sum-models").textContent;
    try { await navigator.clipboard.writeText(text); $("copy-msg").textContent = "Copied ✓"; }
    catch {
      const r = document.createRange(); r.selectNodeContents($("sum-conv"));
      const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(r);
      $("copy-msg").textContent = "Selected — press copy";
    }
  };
  $("again").onclick = () => { renderProfiles(); show("setup"); };
  $("parent-ok").onclick = () => show("setup");

  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
  show("setup");
})();
