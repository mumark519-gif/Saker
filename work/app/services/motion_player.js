(function () {
  "use strict";
  var film = window.SAKER_MOTION;
  var SIZES = { "16:9": [1280, 720], "9:16": [720, 1280], "1:1": [1080, 1080] };
  var W = SIZES[film.size][0], H = SIZES[film.size][1];
  var dark = film.theme !== "light";
  var canvas = document.getElementById("film");
  canvas.width = W; canvas.height = H;
  var ctx = canvas.getContext("2d");
  var FONT = 'system-ui, -apple-system, "Segoe UI", Roboto, "Noto Sans", "DejaVu Sans", sans-serif';
  var TRANSITION = 0.6;

  var starts = [], total = 0;
  film.scenes.forEach(function (s) { starts.push(total); total += s.duration; });

  // Pictures load once; the film waits for them before playing or saving.
  var images = {};
  var waiting = [];
  film.scenes.forEach(function (s) {
    s.elements.forEach(function (e) {
      if (e.type !== "image" || images[e.src]) return;
      var img = new Image();
      img.crossOrigin = "anonymous";
      images[e.src] = img;
      waiting.push(new Promise(function (done) {
        img.onload = done;
        img.onerror = function () {  // no CORS: load it plainly (the canvas can't be read then, so saving uses screenshots)
          if (img.crossOrigin) { img.crossOrigin = null; img.removeAttribute("crossorigin"); img.src = e.src; } else done();
        };
        setTimeout(done, 8000);
      }));
      img.src = e.src;
    });
  });

  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
  function easeOut(p) { return 1 - Math.pow(1 - p, 3); }
  function easeBack(p) { var c = 1.7; return 1 + (c + 1) * Math.pow(p - 1, 3) + c * Math.pow(p - 1, 2); }
  function easeInOut(p) { return p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2; }

  function paintBackground(bg) {
    var fallback = dark ? "#262624" : "#faf9f5";
    if (Array.isArray(bg)) {
      var g = ctx.createLinearGradient(0, 0, W, H);
      bg.forEach(function (c, i) { g.addColorStop(bg.length === 1 ? 0 : i / (bg.length - 1), c); });
      ctx.fillStyle = g;
    } else {
      ctx.fillStyle = bg || fallback;
    }
    ctx.fillRect(0, 0, W, H);
  }

  function wrap(text, width) {
    var out = [];
    String(text).split("\n").forEach(function (para) {
      var line = "";
      para.split(/\s+/).forEach(function (word) {
        var test = line ? line + " " + word : word;
        if (line && ctx.measureText(test).width > width) { out.push(line); line = word; } else { line = test; }
      });
      out.push(line);
    });
    return out;
  }

  function number(v) {
    var abs = Math.abs(v);
    var digits = abs >= 100 || Number.isInteger(v) ? 0 : 1;
    return v.toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: 0 });
  }

  function roundRect(x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }

  function drawElement(e, t, sceneLength) {
    var lt = t - e.at;
    if (lt < 0) return;
    var p = clamp(lt / 0.7, 0, 1);
    var alpha = 1, dx = 0, dy = 0, scale = 1, reveal = 1;
    var enter = e.enter;
    if (enter === "fade") alpha = easeOut(p);
    else if (enter === "rise") { alpha = easeOut(p); dy = (1 - easeOut(p)) * H * 0.05; }
    else if (enter === "pop") { alpha = clamp(p * 2, 0, 1); scale = 0.6 + 0.4 * easeBack(p); }
    else if (enter === "slide-left") { alpha = easeOut(p); dx = (1 - easeOut(p)) * W * 0.12; }
    else if (enter === "slide-right") { alpha = easeOut(p); dx = -(1 - easeOut(p)) * W * 0.12; }
    else if (enter === "draw") reveal = easeInOut(clamp(lt / 1.2, 0, 1));
    var end = e.until != null ? e.until : null;
    if (end != null && t > end) {
      alpha *= clamp(1 - (t - end) / 0.4, 0, 1);
      if (alpha <= 0) return;
    }
    var x = e.x * W + dx, y = e.y * H + dy;
    ctx.save();
    ctx.globalAlpha *= alpha;
    if (scale !== 1) { ctx.translate(x, y); ctx.scale(scale, scale); ctx.translate(-x, -y); }
    ctx.fillStyle = e.color; ctx.strokeStyle = e.color;

    if (e.type === "title" || e.type === "text" || e.type === "caption" || e.type === "emoji") {
      var px = Math.round(e.size * H);
      var weight = e.type === "title" ? 700 : e.type === "caption" ? 600 : 450;
      ctx.font = weight + " " + px + "px " + FONT;
      ctx.textAlign = e.align; ctx.textBaseline = "middle";
      var text = e.text;
      if (enter === "type") text = text.slice(0, Math.floor(clamp(lt / Math.max(0.6, text.length * 0.045), 0, 1) * text.length));
      var lines = wrap(text, e.w * W);
      var lineH = px * (e.type === "title" ? 1.12 : 1.35);
      var top = y - (lines.length - 1) * lineH / 2;
      if (e.type === "caption" && e.text) {
        var widest = 0;
        wrap(e.text, e.w * W).forEach(function (l) { widest = Math.max(widest, ctx.measureText(l).width); });
        var padX = px * 0.7, padY = px * 0.45;
        var left = e.align === "center" ? x - widest / 2 : e.align === "right" ? x - widest : x;
        ctx.save();
        ctx.fillStyle = dark ? "rgba(20,20,19,0.72)" : "rgba(255,255,255,0.86)";
        roundRect(left - padX, top - lineH / 2 - padY * 0.4, widest + padX * 2, lines.length * lineH + padY * 0.8, px * 0.5);
        ctx.fill();
        ctx.restore();
      }
      if (e.type === "title") { ctx.shadowColor = "rgba(0,0,0,0.18)"; ctx.shadowBlur = px * 0.25; }
      lines.forEach(function (line, i) { ctx.fillText(line, x, top + i * lineH); });
    } else if (e.type === "shape") {
      var w = e.w * W, h = e.h * H;
      ctx.lineWidth = Math.max(3, H * 0.006); ctx.lineCap = "round";
      if (e.shape === "line") {
        ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + w * reveal, y + h * reveal); ctx.stroke();
      } else if (e.shape === "circle") {
        ctx.beginPath(); ctx.arc(x, y, w / 2, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * reveal);
        if (e.fill && reveal >= 1) ctx.fill(); else ctx.stroke();
      } else {
        roundRect(x - w / 2, y - h / 2, w * (e.fill ? reveal : 1), h, Math.min(w, h) * 0.12);
        if (e.fill) ctx.fill(); else ctx.stroke();
      }
    } else if (e.type === "image") {
      var img = images[e.src];
      if (img && img.complete && img.naturalWidth) {
        var iw = e.w * W, ih = e.h * H;
        var zoom = e.zoom ? 1 + 0.08 * clamp(t / sceneLength, 0, 1) : 1;
        var ratio = Math.max(iw / img.naturalWidth, ih / img.naturalHeight) * zoom;
        var sw = iw / ratio, sh = ih / ratio;
        ctx.save();
        roundRect(x - iw / 2, y - ih / 2, iw, ih, Math.min(iw, ih) * 0.04);
        ctx.clip();
        ctx.drawImage(img, (img.naturalWidth - sw) / 2, (img.naturalHeight - sh) / 2, sw, sh, x - iw / 2, y - ih / 2, iw, ih);
        ctx.restore();
      }
    } else if (e.type === "counter") {
      var cp = Math.round(e.size * H);
      ctx.font = "700 " + cp + "px " + FONT; ctx.textAlign = "center"; ctx.textBaseline = "middle";
      var shown = e.value * easeOut(clamp(lt / 1.4, 0, 1));
      ctx.fillText(e.prefix + number(shown) + e.suffix, x, y);
    } else if (e.type === "bars") {
      var bw = e.w * W, bh = e.h * H, n = e.items.length;
      var max = Math.max.apply(null, e.items.map(function (i) { return i.value; })) || 1;
      var gap = bw / n * 0.28, colW = bw / n - gap;
      var base = y + bh / 2, left0 = x - bw / 2;
      var labelPx = Math.round(H * 0.028);
      ctx.font = "500 " + labelPx + "px " + FONT; ctx.textAlign = "center";
      e.items.forEach(function (item, i) {
        var grow = easeOut(clamp((lt - i * 0.12) / 0.9, 0, 1));
        var hh = (item.value / max) * bh * grow;
        var bx = left0 + i * (colW + gap) + gap / 2;
        ctx.fillStyle = e.color;
        roundRect(bx, base - hh, colW, Math.max(hh, 0.01), Math.min(colW * 0.18, 10));
        ctx.fill();
        ctx.fillStyle = dark ? "#b9b6ae" : "#6b6963";
        ctx.textBaseline = "top"; ctx.fillText(item.label, bx + colW / 2, base + labelPx * 0.5);
        if (grow > 0.6) {
          ctx.globalAlpha = alpha * clamp((grow - 0.6) / 0.4, 0, 1);
          ctx.fillStyle = dark ? "#f2f0ea" : "#1f1e1d";
          ctx.textBaseline = "bottom"; ctx.fillText(number(item.value), bx + colW / 2, base - hh - labelPx * 0.3);
          ctx.globalAlpha = alpha;
        }
      });
    }
    ctx.restore();
  }

  function drawScene(index, t) {
    var s = film.scenes[index];
    paintBackground(s.background);
    s.elements.forEach(function (e) { drawElement(e, t, s.duration); });
  }

  function sceneAt(t) {
    for (var i = film.scenes.length - 1; i >= 0; i--) if (t >= starts[i]) return i;
    return 0;
  }

  function draw(t) {
    t = clamp(t, 0, Math.max(0, total - 1e-4));
    var i = sceneAt(t), local = t - starts[i];
    var s = film.scenes[i];
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.globalAlpha = 1;
    if (i > 0 && local < TRANSITION && s.transition !== "none") {
      var p = easeInOut(local / TRANSITION);
      var prev = film.scenes[i - 1];
      drawScene(i - 1, prev.duration);  // the previous scene, held on its last frame
      ctx.save();
      if (s.transition === "fade") ctx.globalAlpha = p;
      else if (s.transition === "slide") ctx.translate((1 - p) * W, 0);
      else if (s.transition === "zoom") { ctx.globalAlpha = p; var z = 0.9 + 0.1 * p; ctx.translate(W / 2, H / 2); ctx.scale(z, z); ctx.translate(-W / 2, -H / 2); }
      drawScene(i, local);
      ctx.restore();
    } else {
      drawScene(i, local);
    }
  }

  // ------------------------------------------------------------------ player
  var playBtn = document.getElementById("play"), seek = document.getElementById("seek"), time = document.getElementById("time");
  var PLAY = '<svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><path d="M7 4.5v15l13-7.5z"/></svg>';
  var PAUSE = '<svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4.5" width="4" height="15" rx="1"/><rect x="14" y="4.5" width="4" height="15" rx="1"/></svg>';
  var REPLAY = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/></svg>';
  var position = 0, playing = false, last = 0;
  seek.max = String(total);

  function clock(s) { s = Math.max(0, s); return Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0"); }
  function show() {
    draw(position);
    seek.value = String(position);
    time.textContent = clock(position) + " / " + clock(total);
    var done = position >= total - 1e-3;
    playBtn.innerHTML = playing ? PAUSE : done ? REPLAY : PLAY;
    playBtn.setAttribute("aria-label", playing ? "Pause" : done ? "Replay" : "Play");
  }
  function frame(now) {
    if (!playing) return;
    position = Math.min(total, position + (now - last) / 1000);
    last = now;
    if (position >= total) playing = false;
    show();
    if (playing) requestAnimationFrame(frame);
  }
  function play() {
    if (position >= total - 1e-3) position = 0;
    playing = true; last = performance.now(); show(); requestAnimationFrame(frame);
  }
  function pause() { playing = false; show(); }
  function toggle() { if (playing) pause(); else play(); }

  playBtn.addEventListener("click", toggle);
  canvas.addEventListener("click", toggle);
  seek.addEventListener("input", function () { position = parseFloat(seek.value) || 0; playing = false; show(); });
  document.getElementById("full").addEventListener("click", function () {
    var stage = document.querySelector(".mv");
    if (document.fullscreenElement) document.exitFullscreen(); else if (stage.requestFullscreen) stage.requestFullscreen().catch(function () {});
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === " " || e.key === "k") { e.preventDefault(); toggle(); }
    else if (e.key === "ArrowRight") { position = Math.min(total, position + 2); show(); }
    else if (e.key === "ArrowLeft") { position = Math.max(0, position - 2); show(); }
  });

  // Fit the whole frame in the window (a tall 9:16 film included), never cropped.
  var stage = canvas.parentElement;
  function fit() {
    var pad = document.body.classList.contains("export") ? 0 : 32;
    var box = stage.getBoundingClientRect();
    var scale = Math.min((box.width - pad) / W, (box.height - pad) / H);
    if (!(scale > 0)) return;
    canvas.style.width = Math.floor(W * scale) + "px";
    canvas.style.height = Math.floor(H * scale) + "px";
  }
  if (window.ResizeObserver) new ResizeObserver(fit).observe(stage); else window.addEventListener("resize", fit);
  fit();

  var ready = Promise.all(waiting);
  window.sakerMotion = {
    duration: total,
    size: [W, H],
    ready: function () { return ready.then(function () { return true; }); },
    draw: function (t) { playing = false; draw(t); },
    jpeg: function (t) {
      draw(t);
      try { return canvas.toDataURL("image/jpeg", 0.92); } catch (err) { return null; }
    }
  };
  show();
  ready.then(function () { if (!document.body.classList.contains("export")) play(); else show(); });
})();
