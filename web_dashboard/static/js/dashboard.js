// Smart City Streetlight Dimming Matrix Dashboard
let ws = null;
let currentOverride = null;
let isUserDraggingSlider = false;
let currentClockMode = "manual";

function initWebSocket() {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const wsUrl = `${protocol}//${window.location.host}/ws`;
  
  ws = new WebSocket(wsUrl);
  
  ws.onopen = () => {
    console.log("[WebSocket] Connected to Edge Node Telemetry");
  };
  
  ws.onmessage = (event) => {
    try {
      const data = JSON.parse(event.data);
      updateDashboard(data);
    } catch (err) {
      console.error("[WebSocket] Parse Error:", err);
    }
  };
  
  ws.onclose = () => {
    console.warn("[WebSocket] Disconnected. Reconnecting in 2s...");
    setTimeout(initWebSocket, 2000);
  };
}

function updateDashboard(data) {
  // 1. Update FPS & System & Stream Source
  if (data.fps !== undefined) {
    document.getElementById("fps-counter").innerText = data.fps.toFixed(1);
  }
  if (data.backend) {
    document.getElementById("backend-label").innerText = `Orin Nano: ${data.backend.toUpperCase()}`;
  }
  if (data.stream_type) {
    const srcBadge = document.getElementById("active-source-badge");
    if (srcBadge) {
      srcBadge.innerText = `Source: ${data.stream_type.toUpperCase()}`;
    }
    updateSourceButtonStyles(data.stream_type);
  }

  // 2. Update Day / Night Astronomical Clock
  if (data.clock) {
    const clock = data.clock;
    currentClockMode = clock.clock_mode || "manual";
    const timeDisplay = document.getElementById("clock-time-display");
    const phasePill = document.getElementById("clock-phase-pill");
    const statusDesc = document.getElementById("clock-status-desc");
    const syncBtn = document.getElementById("btn-sync-wallclock");

    if (timeDisplay) timeDisplay.innerText = clock.current_time;
    if (statusDesc) statusDesc.innerText = clock.status_text;

    if (phasePill) {
      if (clock.is_day) {
        phasePill.className = "clock-phase-badge phase-day";
        phasePill.innerText = "☀️ DAY (LIGHTS OFF)";
      } else {
        phasePill.className = "clock-phase-badge";
        phasePill.innerText = "🌙 NIGHT (AUTOMATION ON)";
      }
    }

    if (syncBtn) {
      syncBtn.classList.toggle("active", currentClockMode === "system");
      syncBtn.innerText = currentClockMode === "system" ? "⏱️ Real Clock (Active)" : "⏱️ Real Wall-Clock";
    }

    // Update time slider if user is not actively dragging it
    const slider = document.getElementById("time-slider");
    if (slider && !isUserDraggingSlider && clock.current_time) {
      const parts = clock.current_time.split(":");
      const mins = parseInt(parts[0], 10) * 60 + parseInt(parts[1], 10);
      slider.value = mins;
    }
  }

  // 3. Update Streetlight Poles Matrix Grid
  const poles = data.poles || {};
  const dimmings = data.dimmings || {};
  const gridContainer = document.getElementById("poles-grid");
  
  let gridHtml = "";
  for (let i = 1; i <= 6; i++) {
    const pid = `pole_0${i}`;
    const pInfo = poles[pid] || {};
    const dim = dimmings[pid] !== undefined ? dimmings[pid] : 15.0;
    const state = pInfo.state || "STANDBY";
    const trigger = pInfo.trigger || "standby";

    // Dynamic light pool styling: calculate glow radius & intensity
    const intensityNorm = Math.max(0, dim / 100.0);
    const glowRadius = Math.round(dim < 1 ? 0 : 8 + intensityNorm * 38);
    const glowAlpha = (0.15 + intensityNorm * 0.8).toFixed(2);
    const poolBg = dim < 1 ? "rgba(30, 41, 59, 0.4)" : `rgba(251, 191, 36, ${intensityNorm * 0.45 + 0.1})`;
    const glowColor = dim < 1 ? "transparent" : `rgba(251, 191, 36, ${glowAlpha})`;

    gridHtml += `
      <div class="pole-card">
        <span class="pole-header">Pole #${i}</span>
        <div class="pole-light-pool" style="box-shadow: 0 0 ${glowRadius}px ${glowColor}; background: ${poolBg};">
          <span class="pole-dim-val">${Math.round(dim)}%</span>
        </div>
        <span class="pole-state-tag state-${state}">${state}</span>
      </div>
    `;
  }
  gridContainer.innerHTML = gridHtml;

  // 4. Update Energy Analytics
  const energy = data.energy || {};
  if (energy.savings_percent_vs_hps !== undefined) {
    const pct = energy.savings_percent_vs_hps.toFixed(1);
    document.getElementById("savings-percent-hps").innerText = `${pct}%`;
    document.getElementById("savings-bar-hps").style.width = `${pct}%`;
  }
  if (energy.instant_smart_watts !== undefined) {
    document.getElementById("instant-power-smart").innerText = `${Math.round(energy.instant_smart_watts)} W`;
  }
  if (energy.instant_baseline_hps_watts !== undefined) {
    document.getElementById("instant-power-hps").innerText = `${Math.round(energy.instant_baseline_hps_watts)} W`;
  }
  if (energy.cum_kwh_saved_vs_hps !== undefined) {
    document.getElementById("cum-kwh-saved").innerText = energy.cum_kwh_saved_vs_hps.toFixed(4);
  }
  if (energy.co2_avoided_kg !== undefined) {
    document.getElementById("cum-co2-saved").innerText = energy.co2_avoided_kg.toFixed(4);
  }

  // 5. Update Detected Active Tracks
  const tracks = data.tracks || [];
  document.getElementById("active-tracks-badge").innerText = `${tracks.length} Road Users Active`;

  const tbody = document.getElementById("tracks-table-body");
  if (tracks.length === 0) {
    tbody.innerHTML = `<tr><td colspan="5" class="empty-state">No road users currently in matrix corridor.</td></tr>`;
  } else {
    tbody.innerHTML = tracks.map(t => `
      <tr>
        <td>#${t.track_id}</td>
        <td><strong>${t.class_name.toUpperCase()}</strong></td>
        <td>${t.direction}</td>
        <td>${t.speed_kmh} km/h</td>
        <td>Active</td>
      </tr>
    `).join("");
  }
}

// ==============================================================================
// Day / Night Astronomical Clock Controls
// ==============================================================================

function onTimeSliderChange(val) {
  isUserDraggingSlider = true;
  const totalMins = parseInt(val, 10);
  const hours = Math.floor(totalMins / 60);
  const mins = totalMins % 60;
  const timeStr = `${String(hours).padStart(2, '0')}:${String(mins).padStart(2, '0')}`;
  
  document.getElementById("clock-time-display").innerText = timeStr;
  sendClockUpdate("manual", timeStr);
  
  clearTimeout(window.sliderTimeout);
  window.sliderTimeout = setTimeout(() => {
    isUserDraggingSlider = false;
  }, 1000);
}

function setPresetTime(timeStr) {
  isUserDraggingSlider = false;
  document.getElementById("clock-time-display").innerText = timeStr;
  sendClockUpdate("manual", timeStr);
}

function toggleClockMode() {
  const newMode = currentClockMode === "system" ? "manual" : "system";
  sendClockUpdate(newMode, null);
}

function sendClockUpdate(mode, timeStr) {
  const payload = { action: "set_clock", mode: mode, time: timeStr };
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(payload));
  } else {
    fetch("/api/clock", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: mode, time: timeStr })
    });
  }
}

// ==============================================================================
// Real-Time Video Input Controls
// ==============================================================================

function switchVideoSource(streamType, param) {
  console.log(`[Video] Switching source to: ${streamType}`, param);
  const payload = { action: "switch_source", stream_type: streamType, param: param };
  
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(payload));
  } else {
    fetch("/api/video_source", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
  }
  
  updateSourceButtonStyles(streamType);
  
  // Reload video stream tag smoothly
  setTimeout(() => {
    const vImg = document.getElementById("video-stream");
    if (vImg) vImg.src = "/video_feed?t=" + new Date().getTime();
  }, 300);
}

function updateSourceButtonStyles(activeType) {
  const map = {
    "synthetic": "btn-src-synthetic",
    "usb": "btn-src-usb",
    "webcam": "btn-src-usb",
    "file": "btn-src-night1",
    "video": "btn-src-night1",
    "rtsp": "btn-src-rtsp",
    "csi": "btn-src-csi"
  };
  ["btn-src-synthetic", "btn-src-usb", "btn-src-night1", "btn-src-night2", "btn-src-rtsp", "btn-src-csi"].forEach(id => {
    const btn = document.getElementById(id);
    if (btn) btn.classList.remove("active");
  });
  const activeBtnId = map[activeType];
  if (activeBtnId) {
    const btn = document.getElementById(activeBtnId);
    if (btn) btn.classList.add("active");
  }
}

function toggleRtspInput() {
  const container = document.getElementById("rtsp-input-container");
  if (container) {
    container.style.display = container.style.display === "none" ? "flex" : "none";
  }
}

function applyCustomRtsp() {
  const input = document.getElementById("rtsp-custom-url");
  if (input && input.value.trim() !== "") {
    switchVideoSource("rtsp", input.value.trim());
  }
}

// ==============================================================================
// Video File Upload Handling
// ==============================================================================

function triggerVideoUpload() {
  const fileInput = document.getElementById("video-file-input");
  if (fileInput) {
    fileInput.value = ""; // Reset to allow re-uploading same file
    fileInput.click();
  }
}

async function handleVideoUpload(event) {
  const file = event.target.files[0];
  if (!file) return;

  const statusDiv = document.getElementById("upload-status");
  if (statusDiv) {
    statusDiv.style.display = "flex";
    statusDiv.style.color = "#34d399";
    statusDiv.innerHTML = `⏳ Uploading video "${file.name}" (${(file.size / (1024 * 1024)).toFixed(1)} MB)... Please wait.`;
  }

  const formData = new FormData();
  formData.append("file", file);

  try {
    const res = await fetch("/api/upload_video", {
      method: "POST",
      body: formData
    });
    const result = await res.json();
    
    if (result.status === "ok") {
      if (statusDiv) {
        statusDiv.innerHTML = `✅ Successfully uploaded: <strong>${file.name}</strong> - Running YOLO Detection!`;
        setTimeout(() => {
          statusDiv.style.display = "none";
        }, 5000);
      }
      updateSourceButtonStyles("file");
      
      // Smoothly refresh the live video element
      setTimeout(() => {
        const vImg = document.getElementById("video-stream");
        if (vImg) vImg.src = "/video_feed?t=" + new Date().getTime();
      }, 400);
    } else {
      if (statusDiv) {
        statusDiv.style.color = "#f43f5e";
        statusDiv.innerHTML = `❌ Upload failed: ${result.message || "Unknown error"}`;
      }
    }
  } catch (err) {
    console.error("Video upload error:", err);
    if (statusDiv) {
      statusDiv.style.color = "#f43f5e";
      statusDiv.innerHTML = `❌ Network error uploading video: ${err.message}`;
    }
  }
}

// ==============================================================================
// SCADA Manual Overrides
// ==============================================================================

function setOverride(level) {
  currentOverride = level;
  
  document.getElementById("btn-auto").classList.toggle("active", level === null);
  document.getElementById("btn-emergency").classList.toggle("active", level === 100);
  document.getElementById("btn-standby").classList.toggle("active", level === 15);
  
  const statusBadge = document.getElementById("matrix-mode-badge");
  const overrideVal = document.getElementById("override-val");
  
  if (level === null) {
    statusBadge.innerText = "AI Autonomous Mode";
    statusBadge.style.color = "var(--accent-emerald)";
    overrideVal.innerText = "Auto";
  } else {
    statusBadge.innerText = `MANUAL OVERRIDE: ${level}%`;
    statusBadge.style.color = "var(--accent-amber)";
    overrideVal.innerText = `${level}%`;
    document.getElementById("override-slider").value = level;
  }

  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ action: "set_override", level: level }));
  } else {
    fetch("/api/override", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ level: level })
    });
  }
}

function onSliderChange(value) {
  setOverride(parseFloat(value));
}

// Initialize on page load
document.addEventListener("DOMContentLoaded", () => {
  initWebSocket();
});
