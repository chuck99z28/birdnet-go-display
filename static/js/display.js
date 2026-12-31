(function () {
  var soundOn = localStorage.getItem("bgd-sound") === "on";
  var snapshot = null;
  var overlayOpen = false;
  var overlayToken = 0;
  var audioCtx = null;
  var analyser = null;
  var rafId = 0;
  var clipSource = null;
  var clipGraphReady = false;
  var clipObjectUrl = "";
  var failedSongFile = "";

  var els = {
    title: document.getElementById("display-title"),
    counts: document.getElementById("counts"),
    sound: document.getElementById("sound-toggle"),
    clock: document.getElementById("clock"),
    date: document.getElementById("date"),
    status: document.getElementById("status-line"),
    recent: document.getElementById("recent-grid"),
    credit: document.getElementById("credit"),
    overlay: document.getElementById("overlay"),
    overlayClose: document.getElementById("overlay-close"),
    overlayPhoto: document.getElementById("overlay-photo"),
    overlayName: document.getElementById("overlay-name"),
    overlaySci: document.getElementById("overlay-sci"),
    overlayMeta: document.getElementById("overlay-meta"),
    overlayPhotoCredit: document.getElementById("overlay-photo-credit"),
    overlayClipStatus: document.getElementById("overlay-clip-status"),
    storedSpec: document.getElementById("stored-spec"),
    clipPlayer: document.getElementById("clip-player"),
    songPlayer: document.getElementById("song-player"),
    canvas: document.getElementById("analyzer"),
    display: document.getElementById("display"),
  };

  function url(path) {
    return window.displayUrl ? window.displayUrl(path) : path;
  }

  function callTypePhrase(callType) {
    var lowered = String(callType || "").toLowerCase();
    if (!lowered) return "";
    if (lowered.indexOf("alarm") !== -1 || lowered.indexOf("alert") !== -1) return "alarm call";
    if (lowered.indexOf("flight") !== -1) return "flight call";
    if (lowered.indexOf("song") !== -1) return "song";
    if (lowered.indexOf("call") !== -1) return "call";
    return "";
  }

  function nowPlayingText(playing) {
    if (!playing) return "";
    if (playing.now_playing) return playing.now_playing;
    var phrase = callTypePhrase(playing.call_type || (playing.clip && playing.clip.call_type) || "");
    if (playing.common_name && phrase) return playing.common_name + ", " + phrase;
    return playing.common_name || "";
  }

  function updateSoundPill() {
    var playing = snapshot && snapshot.playback && snapshot.playback.playing;
    var label = soundOn ? "Sound on" : "Sound off";
    var nowPlaying = nowPlayingText(playing);
    els.sound.textContent = nowPlaying ? label + " · " + nowPlaying : label;
    els.sound.setAttribute("aria-pressed", soundOn ? "true" : "false");
    els.sound.classList.toggle("on", soundOn);
  }

  function setSound(on) {
    soundOn = on;
    localStorage.setItem("bgd-sound", on ? "on" : "off");
    updateSoundPill();
    els.songPlayer.muted = !on;
    if (!on) els.songPlayer.pause();
    else maybePlaySong();
  }

  function tickClock(clock24) {
    var now = new Date();
    var hours = now.getHours();
    var minutes = String(now.getMinutes()).padStart(2, "0");
    if (clock24) {
      els.clock.textContent = String(hours).padStart(2, "0") + ":" + minutes;
    } else {
      var suffix = hours >= 12 ? "PM" : "AM";
      var h12 = hours % 12 || 12;
      els.clock.textContent = h12 + ":" + minutes + " " + suffix;
    }
    els.date.textContent = now.toLocaleDateString(undefined, {
      weekday: "long",
      month: "long",
      day: "numeric",
    });
  }

  function formatStamp(iso, clock24) {
    var date = new Date(iso);
    return date.toLocaleTimeString(undefined, {
      hour: "numeric",
      minute: "2-digit",
      hour12: !clock24,
    });
  }

  function formatSince(value) {
    var text = String(value || "").trim();
    var match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(text);
    if (!match) return text;
    var date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
    if (isNaN(date.getTime())) return text;
    return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }

  function visibleSource(label) {
    var text = String(label || "").trim();
    if (!text || text.toLowerCase() === "unknown source") return "";
    return text;
  }

  function cardHtml(card, clock24) {
    var highlight = card.highlight || "";
    var tags = [];
    if (card.is_alarm) tags.push('<span class="tag alarm">Alarm</span>');
    else if (card.is_playing) tags.push('<span class="tag playing">♫ Playing</span>');
    else if (card.is_now) tags.push('<span class="tag now">● Now</span>');
    if (card.is_new) tags.push('<span class="tag special">First time!</span>');
    if (card.is_rare) tags.push('<span class="tag special">Rare</span>');
    if (snapshot && snapshot.call_type_enabled && card.call_type) {
      tags.push('<span class="tag">' + escapeHtml(card.call_type) + "</span>");
    }
    var source = visibleSource(card.source_label);
    var pinned = Boolean(card.is_new || card.is_rare);
    var clearBtn = pinned
      ? '<button class="card-clear" type="button" data-sci="' +
        escapeHtml(card.scientific_name) +
        '" aria-label="Clear ' + escapeHtml(card.common_name) + '">Clear</button>'
      : "";
    return (
      '<article class="bird-card ' + highlight + (pinned ? " pinned" : "") +
      '" data-id="' + escapeHtml(card.detection_id) +
      '" data-sci="' + escapeHtml(card.scientific_name) + '">' +
      '<div class="photo-wrap">' +
      '<img src="' + url(card.photo_url) + '" alt="' + escapeHtml(card.common_name) +
      (card.photo_credit ? " — " + escapeHtml(card.photo_credit) : "") + '" />' +
      '<div class="tags">' + tags.join("") + "</div>" +
      clearBtn +
      "</div>" +
      '<div class="card-body">' +
      "<h3>" + escapeHtml(card.common_name) + "</h3>" +
      '<p class="sci">' + escapeHtml(card.scientific_name) + "</p>" +
      '<div class="stats">' +
      "<span>Today " + card.today_count + " · All " + card.all_time_count + "</span>" +
      "<span>Conf " + Math.round((card.confidence || 0) * 100) + "%</span>" +
      "<span>" + formatStamp(card.timestamp, clock24) +
      (source ? " · " + escapeHtml(source) : "") + "</span>" +
      "<span>Since " + escapeHtml(formatSince(card.first_seen)) + "</span>" +
      "</div>" +
      "</div></article>"
    );
  }

  function render(data) {
    snapshot = data;
    var layout = data.layout || {};
    els.title.textContent = data.title || "birdnet-go-display";
    els.counts.textContent =
      (data.species_today || 0) + " species · " + (data.detections_today || 0) + " detections today";
    document.documentElement.style.setProperty("--font-scale", String(layout.font_scale || 1));
    document.documentElement.dataset.density = layout.density || "comfortable";
    document.documentElement.dataset.tileSize = layout.tile_size || "large";
    if (layout.columns) {
      els.recent.style.setProperty("--cols", String(layout.columns));
    } else {
      els.recent.style.removeProperty("--cols");
    }
    els.recent.innerHTML = (data.recent || []).map(function (card) {
      return cardHtml(card, layout.clock_24h);
    }).join("") || '<p class="empty">Waiting for detections…</p>';
    var playing = data.playback && data.playback.playing;
    updateCredit(playing);
    updateSoundPill();
    if (data.demo_mode) {
      els.status.textContent = "Demo Mode · fictional sample detections";
    } else if (!data.connected) {
      els.status.textContent = data.last_error || "Waiting for BirdNET-Go…";
    } else {
      els.status.textContent = "";
    }
    tickClock(layout.clock_24h);
    maybePlaySong();
  }

  function updateCredit(playing) {
    if (playing && failedSongFile && playing.clip && playing.clip.filename === failedSongFile) {
      els.credit.textContent = "No clip";
      els.credit.classList.add("no-clip");
      return;
    }
    els.credit.classList.remove("no-clip");
    if (!playing) {
      els.credit.textContent = "Reference songs appear here with recordist attribution.";
      return;
    }
    var nowPlaying = nowPlayingText(playing);
    els.credit.textContent = nowPlaying
      ? nowPlaying + " · " + playing.attribution
      : playing.attribution;
  }

  function clearSongPlayer() {
    els.songPlayer.pause();
    els.songPlayer.removeAttribute("src");
    els.songPlayer.load();
  }

  function maybePlaySong() {
    if (!snapshot || overlayOpen || !soundOn) return;
    var playing = snapshot.playback && snapshot.playback.playing;
    if (!playing || snapshot.playback.paused_for_clip) {
      els.songPlayer.pause();
      return;
    }
    if (failedSongFile && playing.clip && playing.clip.filename === failedSongFile) {
      clearSongPlayer();
      updateCredit(playing);
      return;
    }
    if (failedSongFile && playing.clip && playing.clip.filename !== failedSongFile) {
      failedSongFile = "";
    }
    var next = url(playing.url);
    if (els.songPlayer.src.indexOf(playing.clip.filename) === -1) {
      els.songPlayer.src = next;
    }
    els.songPlayer.volume = snapshot.volume == null ? 0.6 : snapshot.volume;
    els.songPlayer.play().catch(function () {});
  }

  function findCard(detectionId) {
    if (!snapshot) return null;
    var all = snapshot.recent || [];
    for (var i = 0; i < all.length; i++) {
      if (String(all[i].detection_id) === String(detectionId)) return all[i];
    }
    return null;
  }

  function revokeClipUrl() {
    if (clipObjectUrl) {
      URL.revokeObjectURL(clipObjectUrl);
      clipObjectUrl = "";
    }
  }

  function clearClipPlayer() {
    els.clipPlayer.pause();
    els.clipPlayer.removeAttribute("src");
    els.clipPlayer.load();
    revokeClipUrl();
  }

  function clearAnalyzerCanvas() {
    var canvas = els.canvas;
    var ctx = canvas.getContext("2d");
    ctx.fillStyle = "#0b1220";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
  }

  function setOverlayMediaVisible(visible) {
    els.canvas.hidden = !visible;
    els.canvas.classList.toggle("hidden", !visible);
    els.storedSpec.hidden = !visible;
    els.storedSpec.classList.toggle("hidden", !visible);
    if (!visible) {
      els.storedSpec.removeAttribute("src");
    }
  }

  function hideClipStatus() {
    els.overlayClipStatus.textContent = "";
    els.overlayClipStatus.hidden = true;
    els.overlayClipStatus.classList.add("hidden");
    els.clipPlayer.hidden = false;
    els.clipPlayer.classList.remove("hidden");
    els.clipPlayer.setAttribute("controls", "");
    setOverlayMediaVisible(true);
  }

  function showNoClip() {
    clearClipPlayer();
    stopAnalyzer();
    clearAnalyzerCanvas();
    setOverlayMediaVisible(false);
    els.clipPlayer.hidden = true;
    els.clipPlayer.classList.add("hidden");
    els.clipPlayer.removeAttribute("controls");
    els.overlayClipStatus.textContent = "No clip";
    els.overlayClipStatus.hidden = false;
    els.overlayClipStatus.classList.remove("hidden");
  }

  function playClipBlob(blob, token) {
    if (!overlayOpen || token !== overlayToken) return;
    hideClipStatus();
    setOverlayMediaVisible(true);
    clipObjectUrl = URL.createObjectURL(blob);
    els.clipPlayer.src = clipObjectUrl;
    els.clipPlayer.play().catch(function () {});
    startAnalyzer();
  }

  function openOverlay(card) {
    overlayOpen = true;
    overlayToken += 1;
    var token = overlayToken;
    els.songPlayer.pause();
    fetch(url("api/playback/pause"), { method: "POST" }).catch(function () {});
    els.overlay.classList.remove("hidden");
    els.overlayPhoto.src = url(card.photo_url);
    els.overlayName.textContent = card.common_name;
    els.overlaySci.textContent = card.scientific_name;
    els.overlayPhotoCredit.textContent = card.photo_credit || "";
    fetch(url("api/photo-meta/" + encodeURIComponent(card.scientific_name)))
      .then(function (res) { return res.ok ? res.json() : null; })
      .then(function (meta) {
        if (!overlayOpen || token !== overlayToken || !meta) return;
        els.overlayPhotoCredit.textContent = meta.attribution || "";
      })
      .catch(function () {});
    var clock24 = snapshot && snapshot.layout && snapshot.layout.clock_24h;
    var overlaySource = visibleSource(card.source_label);
    els.overlayMeta.textContent =
      (overlaySource ? overlaySource + " · " : "") +
      "Conf " + Math.round(card.confidence * 100) + "% · " +
      formatStamp(card.timestamp, clock24) + " · Today " + card.today_count +
      " · All " + card.all_time_count + " · First " + card.first_seen +
      (card.call_type ? " · " + card.call_type : "");
    clearClipPlayer();
    hideClipStatus();
    stopAnalyzer();
    clearAnalyzerCanvas();
    setOverlayMediaVisible(false);
    els.storedSpec.src = url("api/spectrograms/" + encodeURIComponent(card.detection_id));
    var clipUrl = url("api/clips/" + encodeURIComponent(card.detection_id));
    fetch(clipUrl).then(function (res) {
      if (!overlayOpen || token !== overlayToken) return null;
      if (!res.ok) {
        showNoClip();
        return null;
      }
      return res.blob();
    }).then(function (blob) {
      if (!blob) return;
      playClipBlob(blob, token);
    }).catch(function () {
      if (overlayOpen && token === overlayToken) showNoClip();
    });
  }

  function closeOverlay() {
    overlayOpen = false;
    overlayToken += 1;
    els.overlay.classList.add("hidden");
    els.overlayPhotoCredit.textContent = "";
    clearClipPlayer();
    hideClipStatus();
    stopAnalyzer();
    fetch(url("api/playback/resume"), { method: "POST" }).catch(function () {});
    maybePlaySong();
  }

  function startAnalyzer() {
    stopAnalyzer();
    var Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    audioCtx = audioCtx || new Ctx();
    if (audioCtx.state === "suspended") audioCtx.resume();
    analyser = audioCtx.createAnalyser();
    analyser.fftSize = 2048;
    try {
      if (!clipGraphReady) {
        clipSource = audioCtx.createMediaElementSource(els.clipPlayer);
        clipGraphReady = true;
      }
      clipSource.connect(analyser);
      analyser.connect(audioCtx.destination);
    } catch (err) {
      analyser = null;
      return;
    }
    drawAnalyzer();
  }

  function stopAnalyzer() {
    if (rafId) cancelAnimationFrame(rafId);
    rafId = 0;
  }

  function drawAnalyzer() {
    if (!analyser) return;
    var canvas = els.canvas;
    var ctx = canvas.getContext("2d");
    var freq = new Uint8Array(analyser.frequencyBinCount);
    var wave = new Uint8Array(analyser.fftSize);
    function frame() {
      analyser.getByteFrequencyData(freq);
      analyser.getByteTimeDomainData(wave);
      ctx.fillStyle = "#0b1220";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      var barWidth = canvas.width / 128;
      for (var i = 0; i < 128; i++) {
        var h = (freq[i] / 255) * (canvas.height * 0.55);
        ctx.fillStyle = "#38bdf8";
        ctx.fillRect(i * barWidth, canvas.height * 0.55 - h, barWidth - 1, h);
      }
      ctx.beginPath();
      ctx.strokeStyle = "#f8fafc";
      for (var x = 0; x < wave.length; x++) {
        var y = canvas.height * 0.78 + ((wave[x] - 128) / 128) * 36;
        if (x === 0) ctx.moveTo(0, y);
        else ctx.lineTo((x / wave.length) * canvas.width, y);
      }
      ctx.stroke();
      var duration = els.clipPlayer.duration || 1;
      var playhead = (els.clipPlayer.currentTime / duration) * canvas.width;
      ctx.fillStyle = "#f59e0b";
      ctx.fillRect(playhead, 0, 2, canvas.height);
      rafId = requestAnimationFrame(frame);
    }
    frame();
  }

  function escapeHtml(value) {
    return String(value || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  els.sound.addEventListener("click", function () {
    setSound(!soundOn);
  });
  els.overlayClose.addEventListener("click", closeOverlay);
  els.clipPlayer.addEventListener("ended", function () {
    fetch(url("api/playback/resume"), { method: "POST" }).catch(function () {});
  });
  els.clipPlayer.addEventListener("error", function () {
    if (!overlayOpen) return;
    if (!els.clipPlayer.getAttribute("src")) return;
    showNoClip();
  });
  els.songPlayer.addEventListener("error", function () {
    if (!els.songPlayer.getAttribute("src")) return;
    var playing = snapshot && snapshot.playback && snapshot.playback.playing;
    if (playing && playing.clip) failedSongFile = playing.clip.filename;
    clearSongPlayer();
    if (playing) updateCredit(playing);
  });
  document.addEventListener("click", function (event) {
    var clearBtn = event.target.closest(".card-clear");
    if (clearBtn) {
      event.preventDefault();
      event.stopPropagation();
      var scientific = clearBtn.getAttribute("data-sci");
      fetch(url("api/special/clear"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scientific_name: scientific }),
      }).then(function () { return fetch(url("api/display")); })
        .then(function (res) { return res.json(); })
        .then(render);
      return;
    }
    var card = event.target.closest(".bird-card");
    if (!card) return;
    var found = findCard(card.getAttribute("data-id"));
    if (found) openOverlay(found);
  });

  setSound(soundOn);
  setInterval(function () {
    tickClock(snapshot && snapshot.layout && snapshot.layout.clock_24h);
  }, 1000);

  fetch(url("api/display")).then(function (res) { return res.json(); }).then(render);
  var source = new EventSource(url("api/events"));
  source.onmessage = function (event) {
    try { render(JSON.parse(event.data)); } catch (err) {}
  };
})();
