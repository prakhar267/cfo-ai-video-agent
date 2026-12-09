/* Builds the one paused GSAP timeline from window.PLAN (written by cfo_agent/video/motion.py).
 * Every element with data-beat="k" is revealed at its scene's k-th beat (beats line up with the
 * narration's sentences), using the effect in data-fx. Seek-safe: no clocks, no randomness. */
(function () {
  const P = window.PLAN, tl = gsap.timeline({ paused: true });
  const $$ = (root, s) => Array.from(root.querySelectorAll(s));
  const money = v => { const a = Math.abs(v), s = v < 0 ? "-" : "";
    return s + (a >= 1e6 ? "$" + +(a / 1e6).toFixed(2) + "M" : a >= 1e3 ? "$" + +(a / 1e3).toFixed(1) + "K" : "$" + Math.round(a).toLocaleString("en-US")); };
  const FMT = { money, smoney: v => (v >= 0 ? "+" : "-") + money(Math.abs(v)), pct: v => +v.toFixed(1) + "%",
    spct: v => (v >= 0 ? "+" : "") + +v.toFixed(1) + "%", int: v => String(Math.round(v)), cents: v => "$" + Math.round(v) };

  function fx(el, t) {
    const f = el.dataset.fx || "up", d = +(el.dataset.delay || 0), at = t + d;
    if (f === "up") tl.fromTo(el, { opacity: 0, y: 44 }, { opacity: 1, y: 0, duration: 0.55, ease: "power3.out" }, at);
    else if (f === "left") tl.fromTo(el, { opacity: 0, x: -70 }, { opacity: 1, x: 0, duration: 0.55, ease: "power3.out" }, at);
    else if (f === "right") tl.fromTo(el, { opacity: 0, x: 90 }, { opacity: 1, x: 0, duration: 0.6, ease: "power3.out" }, at);
    else if (f === "pop") tl.fromTo(el, { opacity: 0, scale: 0.6 }, { opacity: 1, scale: 1, duration: 0.5, ease: "back.out(1.8)" }, at);
    else if (f === "slam") tl.fromTo(el, { opacity: 0, scale: 1.7, filter: "blur(16px)" }, { opacity: 1, scale: 1, filter: "blur(0px)", duration: 0.42, ease: "power4.out" }, at);
    else if (f === "grow") tl.fromTo(el, { scaleX: 0 }, { scaleX: 1, duration: 0.9, ease: "power3.out" }, at);
    else if (f === "growy") tl.fromTo(el, { scaleY: 0 }, { scaleY: 1, duration: 0.8, ease: "power3.out" }, at);
    else if (f === "hl") tl.fromTo(el, { scaleX: 0 }, { scaleX: 1, duration: 0.45, ease: "power2.out" }, at);
    else if (f === "fade") tl.fromTo(el, { opacity: 0 }, { opacity: 1, duration: 0.5, ease: "none" }, at);
    else if (f === "ring") tl.fromTo(el, { opacity: 0, scale: 1.35 }, { opacity: 1, scale: 1, duration: 0.5, ease: "power3.out" }, at);
    else if (f === "draw") tl.fromTo(el, { strokeDashoffset: +el.dataset.len }, { strokeDashoffset: +el.dataset.off, duration: 1.2, ease: "power3.out" }, at);
    else if (f === "pulse") tl.fromTo(el, { scale: 1 }, { scale: 1.06, duration: 0.45, ease: "sine.inOut", yoyo: true, repeat: 5 }, at);
    if (el.dataset.to !== undefined) {  // count-up numbers
      const to = +el.dataset.to, fmt = FMT[el.dataset.fmt || "money"], fin = el.dataset.final, suf = el.dataset.suf || "", o = { v: 0 };
      tl.fromTo(o, { v: 0 }, { v: to, duration: 1.15, ease: "power2.out",
        onUpdate: () => { el.textContent = (o.v === to && fin ? fin : fmt(o.v) + suf); } }, at);
    }
  }

  P.scenes.forEach(sc => {
    const root = document.getElementById(sc.id), inner = root.querySelector(".inner"), drift = root.querySelector(".drift"), cam = root.querySelector(".cam");
    // transition in
    if (sc.tr === "zoom") tl.fromTo(inner, { scale: 1.25, opacity: 0, filter: "blur(18px)" }, { scale: 1, opacity: 1, filter: "blur(0px)", duration: 0.55, ease: "power4.out" }, sc.start);
    else if (sc.tr === "up") tl.fromTo(inner, { yPercent: 100 }, { yPercent: 0, duration: 0.6, ease: "power4.out" }, sc.start);
    else tl.fromTo(inner, { xPercent: 100, filter: "blur(26px)" }, { xPercent: 0, filter: "blur(0px)", duration: 0.55, ease: "power4.out" }, sc.start);
    if (sc.exit !== null) tl.to(inner, { xPercent: -38, opacity: 0, filter: "blur(20px)", duration: 0.5, ease: "power3.in" }, sc.exit);
    tl.fromTo(drift, { scale: 1 }, { scale: 1.035, duration: sc.end - sc.start, ease: "none" }, sc.start);
    const streak = root.querySelector(".streak");
    if (streak) tl.fromTo(streak, { x: 0 }, { x: 2600, duration: 0.55, ease: "power2.inOut" }, sc.start);
    // chapter stinger
    const st = root.querySelector(".sting");
    if (st) {
      $$(st, ".num").forEach(e => tl.fromTo(e, { opacity: 0, y: 30 }, { opacity: 1, y: 0, duration: 0.4, ease: "power3.out" }, sc.start + 0.25));
      $$(st, ".tt span").forEach((e, i) => tl.fromTo(e, { opacity: 0, scale: 1.8, filter: "blur(14px)" }, { opacity: 1, scale: 1, filter: "blur(0px)", duration: 0.4, ease: "power4.out" }, sc.start + 0.4 + i * 0.08));
      $$(st, ".q").forEach(e => tl.fromTo(e, { opacity: 0, y: 26 }, { opacity: 1, y: 0, duration: 0.5, ease: "power3.out" }, sc.start + 0.9));
      tl.to(st, { yPercent: -102, duration: 0.6, ease: "power4.inOut" }, sc.intro - 0.55);
    }
    $$(root, "[data-beat]").forEach(el => {
      const t = sc.beats[Math.min(+el.dataset.beat, sc.beats.length - 1)];
      if (t === null) el.style.display = "none";  // an optional extra the narration never mentions
      else fx(el, t);
    });
    // spotlight: a ring and soft tint on a card, row or bar while the narrator is talking about it
    $$(root, "[data-spot]").forEach(el => {
      const k = +el.dataset.spot, t = sc.beats[k];
      if (t === null || t === undefined) return;
      if (getComputedStyle(el).position === "static") el.style.position = "relative";
      const ring = document.createElement("div");
      ring.className = "spot";
      el.appendChild(ring);
      tl.fromTo(ring, { opacity: 0, scale: 1.08 }, { opacity: 1, scale: 1, duration: 0.35, ease: "power3.out" }, t);
      tl.to(ring, { opacity: 0, duration: 0.45, ease: "power2.in" }, t + (sc.holds[k] || 1.6));
    });
    // punch-in camera on the scene's hero element
    (sc.punch || []).forEach(p => {
      const tg = root.querySelector(p.sel); if (!tg) return;
      const cr = cam.getBoundingClientRect(), r = tg.getBoundingClientRect();
      const ox = r.left - cr.left + r.width / 2, oy = r.top - cr.top + r.height / 2;
      tl.set(cam, { transformOrigin: ox + "px " + oy + "px" }, p.t - 0.01);
      tl.to(cam, { scale: p.z || 1.16, duration: 0.45, ease: "power3.out" }, p.t);
      tl.to(cam, { scale: 1, duration: 0.7, ease: "power2.inOut" }, p.t + (p.hold || 1.9));
    });
  });

  // kinetic captions: chunk pops in, words light up as they are spoken
  P.caps.forEach(c => {
    const el = document.getElementById(c.id), ws = $$(el, ".w");
    tl.fromTo(el, { opacity: 0, y: 24, scale: 0.96 }, { opacity: 1, y: 0, scale: 1, duration: 0.2, ease: "power2.out" }, c.s);
    tl.to(el, { opacity: 0, duration: 0.12, ease: "none" }, c.e);
    ws.forEach((w, i) => {
      const num = w.classList.contains("n");
      tl.set(w, { opacity: 1, color: "#4361ee", backgroundColor: "#eef1ff" }, c.w[i]);
      tl.set(w, { color: num ? "#4361ee" : "#16181d", backgroundColor: "rgba(238,241,255,0)" }, i + 1 < ws.length ? c.w[i + 1] : c.e);
    });
  });

  const av = document.querySelector(".av");
  if (av) {  // presenter badge: fades in, then pulses with every spoken word
    const ring = av.querySelector(".ring"), pic = av.querySelector("img");
    tl.fromTo(av, { opacity: 0, scale: 0.85 }, { opacity: 1, scale: 1, duration: 0.5, ease: "back.out(1.6)" }, 0.2);
    P.caps.forEach(c => c.w.forEach(t => {
      tl.fromTo(ring, { opacity: 0.55, scale: 0.97 }, { opacity: 0, scale: 1.12, duration: 0.42, ease: "power2.out", immediateRender: false }, t);
      tl.fromTo(pic, { scale: 1.045 }, { scale: 1, duration: 0.26, ease: "power2.out", immediateRender: false }, t);
    }));
  }
  tl.fromTo("#prog-i", { scaleX: 0 }, { scaleX: 1, duration: P.total, ease: "none" }, 0);
  // ambient background: slow loops, each repeated just enough to cover the whole video (seek-safe)
  const loop = (sel, from, to, period, yoyo = true, ease = "sine.inOut") => {
    const el = document.querySelector(sel); if (!el) return;
    tl.fromTo(el, from, Object.assign({}, to, { duration: period, ease, yoyo, repeat: Math.ceil(P.total / period) }), 0);
  };
  loop("#b1", { x: 0, y: 0, scale: 1 }, { x: 240, y: 130, scale: 1.12 }, 17);
  loop("#b2", { x: 0, y: 0, scale: 1.05 }, { x: -200, y: 170, scale: 0.95 }, 21);
  loop("#b3", { x: 0, y: 0 }, { x: -280, y: -60 }, 19);
  loop("#b4", { x: 0, y: 0, scale: 0.9 }, { x: -160, y: -120, scale: 1.1 }, 23);
  loop("#paper", { x: 0, y: 0 }, { x: -34, y: -34 }, 9, false, "none");
  loop("#h1", { rotation: 0 }, { rotation: 360 }, 120, false, "none");
  loop("#h2", { rotation: 0 }, { rotation: -360 }, 95, false, "none");
  loop("#trend", { x: 0 }, { x: -640 }, 26, false, "none");
  $$(document, ".mote").forEach((m, k) => {
    loop("#" + m.id, { x: 0, y: 0 }, { x: (k % 2 ? 1 : -1) * (30 + (k * 13) % 50), y: -(70 + (k * 29) % 110) }, 7 + (k * 5) % 8);
  });
  window.__timelines["cfo"] = tl;
})();
