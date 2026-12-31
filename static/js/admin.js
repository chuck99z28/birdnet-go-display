(function () {
  function url(path) {
    return window.displayUrl ? window.displayUrl(path) : path;
  }

  var form = document.getElementById("admin-form");
  var fields = [
    "birdnet_url", "song_cooldown_seconds", "song_gap_seconds", "song_max_queue",
    "song_expiry_seconds", "song_max_seconds", "quiet_hours_start", "quiet_hours_end",
    "volume", "confidence_floor", "display_title", "layout_columns", "layout_density",
    "tile_size", "max_recent_cards", "font_scale", "new_window_hours", "now_window_seconds",
    "rare_return_months",
    "cache_max_mb", "default_source_name", "call_type_model_url",
  ];
  var checks = ["demo_mode", "clock_24h", "call_type_enabled", "match_song_to_call_type"];
  var pollTimer = 0;

  function namesToText(map) {
    return Object.keys(map || {}).map(function (key) {
      return key + "=" + map[key];
    }).join("\n");
  }

  function setConfidence(value) {
    var number = Number(value);
    if (!isFinite(number)) number = 0.45;
    number = Math.min(0.9, Math.max(0.2, number));
    document.getElementById("call_type_min_confidence").value = String(number);
    document.getElementById("call_type_min_confidence_number").value = number.toFixed(2);
  }

  function renderCallType(payload) {
    document.getElementById("call-type-notice").textContent = payload.license_notice || "";
    var ct = payload.call_type || {};
    var runtime = ct.runtime_available ? "available" : "not installed";
    document.getElementById("call-type-status").textContent =
      "Runtime " + runtime + " · model " + (ct.model_status || (ct.model_present ? "present" : "Not downloaded"));
    document.getElementById("call-type-index").textContent =
      (ct.species_indexed || 0) + " species indexed · " +
      (ct.reference_count || 0) + " reference embeddings" +
      (ct.index_state && ct.index_state !== "idle" ? " · index " + ct.index_state : "");
    document.getElementById("call-type-error").textContent = ct.last_error
      ? "Last error: " + ct.last_error
      : "";
    document.getElementById("call-type-xc-note").textContent = ct.xenocanto_note || "";
    var busy = ct.model_state === "downloading" || ct.index_state === "building";
    if (busy && !pollTimer) {
      pollTimer = window.setInterval(refreshStatus, 2000);
    }
    if (!busy && pollTimer) {
      window.clearInterval(pollTimer);
      pollTimer = 0;
    }
  }

  function refreshStatus() {
    fetch(url("api/admin/config")).then(function (res) { return res.json(); }).then(renderCallType);
  }

  function load() {
    fetch(url("api/admin/config")).then(function (res) { return res.json(); }).then(function (payload) {
      var config = payload.config || {};
      fields.forEach(function (name) {
        var el = document.getElementById(name);
        if (el) el.value = config[name] == null ? "" : config[name];
      });
      checks.forEach(function (name) {
        var el = document.getElementById(name);
        if (el) el.checked = Boolean(config[name]);
      });
      setConfidence(config.call_type_min_confidence == null ? 0.45 : config.call_type_min_confidence);
      document.getElementById("mic_friendly_names").value = namesToText(config.mic_friendly_names);
      document.getElementById("birdnet_api_value").value = "";
      document.getElementById("xenocanto_api_value").value = "";
      document.getElementById("birdnet_api_value").placeholder = config.birdnet_api_token_set
        ? "Token saved · leave blank to keep"
        : "Optional";
      document.getElementById("xenocanto_api_value").placeholder = config.xenocanto_api_key_set
        ? "Key saved · leave blank to keep"
        : "Optional · Wikimedia Commons works without a key";
      document.getElementById("birdnet-api-status").textContent = config.birdnet_api_token_set
        ? "saved"
        : "not set";
      document.getElementById("xenocanto-api-status").textContent = config.xenocanto_api_key_set
        ? "saved"
        : "not set";
      var disk = payload.disk || {};
      document.getElementById("disk-usage").textContent =
        "Cache " + Math.round((disk.cache_bytes || 0) / 1048576) + " MB · photos " +
        Math.round((disk.photo_bytes || 0) / 1048576) + " MB · cap " + (disk.cache_max_mb || 0) + " MB";
      var songs = payload.songs || {};
      var counts = songs.call_type_counts || {};
      document.getElementById("song-status").textContent =
        (songs.clip_count || 0) + " clips · " + (songs.species_count || 0) + " species in the library" +
        " · Song " + (counts.Song || 0) +
        " · Call " + (counts.Call || 0) +
        " · Alarm " + (counts.Alarm || 0) +
        " · Flight Call " + (counts["Flight Call"] || 0) +
        " · untyped " + (counts.untyped || 0);
      renderCallType(payload);
    });
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var body = {};
    fields.forEach(function (name) {
      var el = document.getElementById(name);
      body[name] = el.type === "number" ? Number(el.value) : el.value;
    });
    checks.forEach(function (name) {
      body[name] = document.getElementById(name).checked;
    });
    body.call_type_min_confidence = Number(document.getElementById("call_type_min_confidence").value);
    body.mic_friendly_names = document.getElementById("mic_friendly_names").value;
    var token = document.getElementById("birdnet_api_value").value;
    var key = document.getElementById("xenocanto_api_value").value;
    if (token) body.birdnet_api_token = token;
    if (key) body.xenocanto_api_key = key;
    fetch(url("api/admin/config"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then(function (res) { return res.json(); }).then(function () {
      document.getElementById("save-result").textContent = "Saved.";
      load();
    });
  });

  document.getElementById("call_type_min_confidence").addEventListener("input", function (event) {
    setConfidence(event.target.value);
  });
  document.getElementById("call_type_min_confidence_number").addEventListener("input", function (event) {
    setConfidence(event.target.value);
  });

  document.getElementById("test-connection").addEventListener("click", function () {
    fetch(url("api/admin/test-connection"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        birdnet_url: document.getElementById("birdnet_url").value,
        birdnet_api_token: document.getElementById("birdnet_api_value").value,
      }),
    }).then(function (res) { return res.json(); }).then(function (result) {
      document.getElementById("test-result").textContent = result.ok
        ? "Connected via " + result.path
        : "Could not reach BirdNET-Go: " + (result.detail || "unknown error");
    });
  });

  document.getElementById("clear-cache").addEventListener("click", function () {
    fetch(url("api/admin/cache/clear"), { method: "POST" }).then(load);
  });
  document.querySelectorAll(".secret-toggle").forEach(function (button) {
    button.addEventListener("click", function () {
      var field = document.getElementById(button.getAttribute("data-target"));
      if (!field) return;
      var visible = field.classList.toggle("is-visible");
      button.textContent = visible ? "Hide" : "Show";
    });
  });
  document.getElementById("clear-birdnet-api").addEventListener("click", function () {
    fetch(url("api/admin/config"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ clear_birdnet_api_token: true }),
    }).then(function () {
      document.getElementById("save-result").textContent = "Cleared saved token.";
      load();
    });
  });
  document.getElementById("clear-xenocanto-api").addEventListener("click", function () {
    fetch(url("api/admin/config"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ clear_xenocanto_api_key: true }),
    }).then(function () {
      document.getElementById("save-result").textContent = "Cleared saved key.";
      load();
    });
  });
  document.getElementById("refresh-songs").addEventListener("click", function () {
    document.getElementById("song-status").textContent = "Refreshing…";
    fetch(url("api/admin/songs/refresh"), { method: "POST" }).then(load);
  });
  document.getElementById("rebuild-call-type").addEventListener("click", function () {
    document.getElementById("call-type-index").textContent = "Rebuilding Call Type index…";
    fetch(url("api/admin/call-type/rebuild"), { method: "POST" }).then(function (res) {
      return res.json();
    }).then(function (payload) {
      renderCallType({ call_type: payload.call_type || {}, license_notice: document.getElementById("call-type-notice").textContent });
    });
  });

  load();
})();
