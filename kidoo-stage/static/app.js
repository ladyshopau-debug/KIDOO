// Kidoo Stage — client. Push-to-talk, plays the coach/friend lines, shows grown-up screens.
(() => {
  const $ = (id) => document.getElementById(id);
  const screens = ["setup", "practice", "done", "parent"];
  const show = (id) => screens.forEach((s) => $(s).classList.toggle("hidden", s !== id));

  // Light per-device memory for the grown-up's choices (may be unavailable).
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch {} },
  };

  let password = store.get("kidoo_pw") || "";
  let age = Number(store.get("kidoo_age")) || 0;
  let sessionId = null;
  let busy = false;
  let timerHandle = null;
  let secondsLeft = 0;

  // ---------- Setup ----------
  $("pw").value = password;
  const refreshStart = () => { $("start").disabled = !($("pw").value && age); };
  document.querySelectorAll(".age").forEach((b) => {
    if (Number(b.dataset.age) === age) b.classList.add("selected");
    b.onclick = () => {
      age = Number(b.dataset.age);
      document.querySelectorAll(".age").forEach((x) => x.classList.toggle("selected", x === b));
      refreshStart();
    };
  });
  $("pw").oninput = refreshStart;
  refreshStart();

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
    $("setup-msg").textContent = "";
    $("start").disabled = true;
    try {
      await ensureMic();
      const data = await api("/api/start", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ age }),
      });
      store.set("kidoo_pw", password);
      store.set("kidoo_age", String(age));
      sessionId = data.session_id;
      show("practice");
      startTimer(data.seconds_left);
      await handleResponse(data);
    } catch (e) {
      $("setup-msg").textContent = e.message;
    } finally {
      refreshStart();
    }
  };

  // ---------- Timer & grown-up exit (press and hold 1.5 s) ----------
  function startTimer(sec) {
    secondsLeft = sec;
    clearInterval(timerHandle);
    const tick = () => {
      const m = Math.floor(secondsLeft / 60), s = secondsLeft % 60;
      $("timer").textContent = `${m}:${String(s).padStart(2, "0")}`;
      secondsLeft = Math.max(0, secondsLeft - 1);
    };
    tick();
    timerHandle = setInterval(tick, 1000);
  }

  let holdTimer = null;
  const exitBtn = $("grownup-exit");
  exitBtn.onpointerdown = () => { holdTimer = setTimeout(endSession, 1500); };
  exitBtn.onpointerup = exitBtn.onpointerleave = () => clearTimeout(holdTimer);

  async function endSession() {
    clearInterval(timerHandle);
    if (sessionId) {
      const f = new FormData(); f.append("session_id", sessionId);
      api("/api/end", { method: "POST", body: f }).catch(() => {});
    }
    sessionId = null;
    show("setup");
  }

  // ---------- Microphone (push-to-talk) ----------
  let stream = null, recorder = null, chunks = [], recStart = 0;

  async function ensureMic() {
    if (stream) return;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    } catch {
      throw new Error("Please allow the microphone. (Open the app from its own link, not inside the Hugging Face page.)");
    }
  }

  const mic = $("mic");
  const pickType = () => ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"]
    .find((t) => window.MediaRecorder && MediaRecorder.isTypeSupported(t)) || "";

  mic.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    if (busy || !stream) return;
    chunks = [];
    const type = pickType();
    recorder = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
    recorder.ondataavailable = (ev) => ev.data.size && chunks.push(ev.data);
    recorder.onstop = onRecorded;
    recorder.start();
    recStart = Date.now();
    mic.classList.add("recording");
    $("mic-hint").textContent = "I'm listening…";
    // safety stop after 45 seconds
    setTimeout(() => recorder && recorder.state === "recording" && recorder.stop(), 45000);
  });
  const stopRec = () => {
    if (recorder && recorder.state === "recording") recorder.stop();
    mic.classList.remove("recording");
  };
  mic.addEventListener("pointerup", stopRec);
  mic.addEventListener("pointerleave", stopRec);
  mic.addEventListener("pointercancel", stopRec);
  mic.addEventListener("contextmenu", (e) => e.preventDefault());

  async function onRecorded() {
    const duration = Date.now() - recStart;
    if (duration < 700) {
      $("mic-hint").textContent = "Keep holding while you talk!";
      return;
    }
    const type = recorder.mimeType || "audio/webm";
    const ext = type.includes("mp4") ? "m4a" : type.includes("ogg") ? "ogg" : "webm";
    const blob = new Blob(chunks, { type });
    chunks = [];
    setBusy(true, "🦉 Thinking…");
    try {
      const f = new FormData();
      f.append("session_id", sessionId);
      f.append("audio", blob, "speech." + ext);
      const data = await api("/api/turn", { method: "POST", body: f });
      $("heard").textContent = data.heard ? `“${data.heard}”` : "";
      await handleResponse(data);
    } catch (e) {
      $("bubble").textContent = e.message;
      setBusy(false);
    }
  }

  function setBusy(b, hint) {
    busy = b;
    mic.disabled = b;
    $("mic-hint").textContent = hint || (b ? "Listen…" : "Hold to talk");
  }

  // ---------- Playing the lines ----------
  async function handleResponse(data) {
    setBusy(true, "Listen…");
    for (const l of data.lines) {
      if (l.event === "clap") await clap();
      await playLine(l);
    }
    if (data.ended) {
      clearInterval(timerHandle);
      const sum = data.summary || {};
      sessionId = null;
      if (sum.end_reason === "parent_needed") {
        $("parent-said").textContent = sum.child_said && sum.child_said.length
          ? "Last thing they said: “" + sum.child_said[sum.child_said.length - 1] + "”" : "";
        show("parent");
      } else {
        $("sum-topic").textContent = sum.topic || "—";
        $("sum-said").innerHTML = "";
        (sum.child_said || []).forEach((t) => { const li = document.createElement("li"); li.textContent = t; $("sum-said").appendChild(li); });
        $("sum-mission").textContent = sum.mission || "—";
        show("done");
      }
      setBusy(false);
      return;
    }
    setBusy(false);
  }

  function playLine(l) {
    const isFriend = l.speaker === "friend";
    $("bubble").textContent = (isFriend ? "🐰 " : "") + l.text;
    $("bubble").classList.toggle("friend", isFriend);
    $("hoot").classList.toggle("talking", !isFriend);
    $("pip").classList.toggle("bounce", isFriend);
    const done = () => { $("hoot").classList.remove("talking"); $("pip").classList.remove("bounce"); };
    if (!l.audio) {
      return new Promise((r) => setTimeout(() => { done(); r(); }, 1200 + l.text.length * 45));
    }
    return new Promise((resolve) => {
      const a = new Audio("data:audio/mpeg;base64," + l.audio);
      a.onended = () => { done(); resolve(); };
      a.onerror = () => { done(); resolve(); };
      a.play().catch(() => { done(); resolve(); });
    });
  }

  // Applause made with Web Audio (no sound files needed).
  function clap() {
    return new Promise((resolve) => {
      try {
        const ctx = new (window.AudioContext || window.webkitAudioContext)();
        const claps = 14;
        for (let i = 0; i < claps; i++) {
          const t = ctx.currentTime + i * 0.11 + Math.random() * 0.05;
          const buf = ctx.createBuffer(1, ctx.sampleRate * 0.05, ctx.sampleRate);
          const d = buf.getChannelData(0);
          for (let j = 0; j < d.length; j++) d[j] = (Math.random() * 2 - 1) * Math.exp(-j / (d.length / 6));
          const src = ctx.createBufferSource(); src.buffer = buf;
          const f = ctx.createBiquadFilter(); f.type = "bandpass"; f.frequency.value = 1500 + Math.random() * 800;
          const g = ctx.createGain(); g.gain.value = 0.6;
          src.connect(f).connect(g).connect(ctx.destination); src.start(t);
        }
        document.querySelectorAll(".animal").forEach((a) => a.classList.add("bounce"));
        setTimeout(() => {
          document.querySelectorAll(".animal").forEach((a) => a.classList.remove("bounce"));
          ctx.close(); resolve();
        }, claps * 110 + 400);
      } catch { resolve(); }
    });
  }

  $("again").onclick = () => show("setup");
  $("parent-ok").onclick = () => show("setup");

  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
  show("setup");
})();
