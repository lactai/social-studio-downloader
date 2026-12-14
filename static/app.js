(() => {
  const state = {
    mode: "video",
    videoQuality: "1080",
    audioFormat: "mp3",
    settings: {},
    tasks: new Map(),
    analyzed: null,
    historyFilter: "all",
    historySearch: "",
    ws: null,
  };

  // --- Helpers ---
  const $ = (id) => document.getElementById(id);

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function detectPlatform(url) {
    const u = (url || "").toLowerCase();
    if (u.includes("youtube.com") || u.includes("youtu.be") || u.includes("music.youtube.com")) return "youtube";
    if (u.includes("tiktok.com")) return "tiktok";
    if (u.includes("instagram.com") || u.includes("instagr.am")) return "instagram";
    return u.startsWith("http") ? "other" : "default";
  }

  function platformLabel(p) {
    if (p === "youtube") return "YouTube";
    if (p === "tiktok") return "TikTok";
    if (p === "instagram") return "Instagram";
    return "Web";
  }

  function formatBytes(bytes) {
    if (!bytes || bytes <= 0) return "—";
    const units = ["B", "KB", "MB", "GB"];
    let i = 0;
    let v = bytes;
    while (v >= 1024 && i < units.length - 1) {
      v /= 1024;
      i++;
    }
    return `${v.toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
  }

  function formatDuration(sec) {
    if (!sec || sec <= 0) return "0:00";
    sec = Math.floor(sec);
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
    return `${m}:${String(s).padStart(2, "0")}`;
  }

  function formatSpeed(bps) {
    if (!bps || bps <= 0) return "";
    return `${formatBytes(bps)}/s`;
  }

  function formatNumber(n) {
    if (!n) return "";
    return new Intl.NumberFormat("tr-TR", { notation: "compact" }).format(n);
  }

  function statusLabel(st) {
    const map = {
      queued: "Sırada",
      fetching: "Hazırlanıyor",
      downloading: "İndiriliyor",
      processing: "İşleniyor",
      completed: "Tamamlandı",
      failed: "Hata",
      cancelled: "İptal",
    };
    return map[st] || st;
  }

  function showToast(msg, type = "info") {
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = msg;
    $("toastContainer").appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transform = "translateY(8px)";
      el.style.transition = "all 0.2s";
      setTimeout(() => el.remove(), 220);
    }, 3400);
  }

  async function api(path, options = {}) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `İstek hatası (${res.status})`);
    }
    return data;
  }

  // --- Navigation ---
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tab = btn.dataset.tab;
      document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b === btn));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));
      if (tab === "history") loadHistory();
      if (tab === "settings") loadSettings();
    });
  });

  // --- Platform Reactive UI ---
  const urlInput = $("urlInput");
  const clearUrlBtn = $("clearUrlBtn");
  const detectedBadge = $("detectedPlatformBadge");

  function updateDetectedPlatform() {
    const val = urlInput.value.trim();
    clearUrlBtn.style.display = val ? "grid" : "none";
    const plat = detectPlatform(val);
    document.body.dataset.platform = plat;
    if (val && plat !== "default") {
      detectedBadge.textContent = platformLabel(plat);
      detectedBadge.className = `detected-badge ${plat}`;
    } else {
      detectedBadge.className = "detected-badge hidden";
    }
  }

  urlInput.addEventListener("input", updateDetectedPlatform);
  urlInput.addEventListener("paste", () => {
    setTimeout(() => {
      updateDetectedPlatform();
      if (state.settings.auto_analyze && urlInput.value.trim().startsWith("http")) {
        analyzeCurrentUrl();
      }
    }, 60);
  });
  urlInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") analyzeCurrentUrl();
  });

  clearUrlBtn.addEventListener("click", () => {
    urlInput.value = "";
    state.analyzed = null;
    $("previewCard").classList.add("hidden");
    updateDetectedPlatform();
    urlInput.focus();
  });

  $("pasteBtn").addEventListener("click", async () => {
    try {
      const text = await navigator.clipboard.readText();
      if (text) {
        urlInput.value = text.trim();
        updateDetectedPlatform();
        if (state.settings.auto_analyze && text.trim().startsWith("http")) {
          analyzeCurrentUrl();
        }
      }
    } catch {
      showToast("Pano erişimi reddedildi, Ctrl+V ile yapıştırabilirsiniz.", "err");
    }
  });

  // --- Mode & Format Selection ---
  document.querySelectorAll(".mode-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.mode = btn.dataset.mode;
      document.querySelectorAll(".mode-btn").forEach((b) => b.classList.toggle("active", b === btn));
      $("videoOptions").classList.toggle("hidden", state.mode !== "video");
      $("audioOptions").classList.toggle("hidden", state.mode !== "audio");
    });
  });

  $("videoQualityPills").addEventListener("click", (e) => {
    const pill = e.target.closest(".choice-pill");
    if (!pill) return;
    state.videoQuality = pill.dataset.val;
    $("videoQualityPills").querySelectorAll(".choice-pill").forEach((p) => p.classList.toggle("active", p === pill));
  });

  $("audioFormatPills").addEventListener("click", (e) => {
    const pill = e.target.closest(".choice-pill");
    if (!pill) return;
    state.audioFormat = pill.dataset.val;
    $("audioFormatPills").querySelectorAll(".choice-pill").forEach((p) => p.classList.toggle("active", p === pill));
  });

  // Advanced drawer
  $("toggleAdvancedBtn").addEventListener("click", () => {
    const drawer = $("advancedDrawer");
    const btn = $("toggleAdvancedBtn");
    const isHidden = drawer.classList.toggle("hidden");
    btn.classList.toggle("open", !isHidden);
  });

  // --- Analyze ---
  async function analyzeCurrentUrl() {
    const url = urlInput.value.trim();
    if (!url) {
      showToast("Lütfen önce bir bağlantı yapıştırın.", "err");
      return;
    }
    const btn = $("analyzeBtn");
    btn.disabled = true;
    btn.innerHTML = `<span>Analiz ediliyor...</span>`;
    const preview = $("previewCard");
    preview.classList.remove("hidden");
    preview.innerHTML = `<div class="empty-state-compact">Bağlantı analiz ediliyor, lütfen bekleyin...</div>`;

    try {
      const cookies = $("optCookies").value;
      const info = await api("/api/analyze", {
        method: "POST",
        body: JSON.stringify({ url, cookies_browser: cookies !== "none" ? cookies : null }),
      });
      state.analyzed = info;
      renderPreview(info);
    } catch (err) {
      state.analyzed = null;
      preview.classList.add("hidden");
      showToast(err.message, "err");
    } finally {
      btn.disabled = false;
      btn.innerHTML = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg><span>Analiz Et</span>`;
    }
  }

  function renderPreview(info) {
    const card = $("previewCard");
    card.classList.remove("hidden");

    if (info.is_playlist) {
      const rows = info.entries
        .map(
          (item, i) => `
          <label class="playlist-row">
            <input type="checkbox" class="pl-check" data-idx="${i}" checked />
            <img src="${escapeHtml(item.thumbnail || "")}" alt="" onerror="this.style.visibility='hidden'" />
            <span class="playlist-row-title">${item.index}. ${escapeHtml(item.title)}</span>
            <span class="mono-dim">${formatDuration(item.duration)}</span>
          </label>`
        )
        .join("");

      card.innerHTML = `
        <div class="playlist-header">
          <div>
            <span class="detected-badge ${info.platform}" style="margin-bottom:6px;display:inline-block;">${platformLabel(info.platform)} Oynatma Listesi • ${info.count} video</span>
            <h3>${escapeHtml(info.title)}</h3>
          </div>
          <div style="display:flex;gap:8px;">
            <button class="btn btn-secondary btn-sm" id="plToggleAllBtn">Tümünü Seç/Kaldır</button>
            <button class="btn btn-primary btn-sm" id="plDownloadSelectedBtn">Seçilenleri İndir (${info.entries.length})</button>
          </div>
        </div>
        <div class="playlist-items">${rows}</div>
      `;

      const updateCount = () => {
        const checked = card.querySelectorAll(".pl-check:checked").length;
        $("plDownloadSelectedBtn").textContent = `Seçilenleri İndir (${checked})`;
        $("plDownloadSelectedBtn").disabled = checked === 0;
      };
      card.querySelectorAll(".pl-check").forEach((cb) => cb.addEventListener("change", updateCount));
      $("plToggleAllBtn").addEventListener("click", () => {
        const cbs = [...card.querySelectorAll(".pl-check")];
        const allChecked = cbs.every((c) => c.checked);
        cbs.forEach((c) => (c.checked = !allChecked));
        updateCount();
      });
      $("plDownloadSelectedBtn").addEventListener("click", async () => {
        const selected = [...card.querySelectorAll(".pl-check:checked")].map((cb) => info.entries[Number(cb.dataset.idx)]);
        const opts = buildDownloadPayload("");
        const items = selected.map((e) => ({
          ...opts,
          url: e.url,
          title_hint: e.title,
          thumbnail_hint: e.thumbnail,
          uploader_hint: e.uploader,
          duration_hint: e.duration,
        }));
        try {
          const res = await api("/api/download/batch", { method: "POST", body: JSON.stringify({ items }) });
          showToast(`${res.count} video indirme kuyruğuna eklendi!`, "ok");
        } catch (err) {
          showToast(err.message, "err");
        }
      });
      return;
    }

    const qTags = (info.available_qualities || [])
      .map((q) => `<span class="q-tag">${q.label}${q.estimated_size ? ` • ~${formatBytes(q.estimated_size)}` : ""}</span>`)
      .join("");

    card.innerHTML = `
      <div class="preview-single">
        <div class="preview-thumb-wrap">
          <img src="${escapeHtml(info.thumbnail)}" alt="" />
          <span class="thumb-duration">${formatDuration(info.duration)}</span>
        </div>
        <div class="preview-meta">
          <div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;">
            <span class="detected-badge ${info.platform}">${platformLabel(info.platform)}</span>
            ${info.has_turkish_sub ? `<span class="q-tag">TR Altyazı</span>` : ""}
          </div>
          <h3>${escapeHtml(info.title)}</h3>
          <div class="preview-sub">
            ${info.uploader ? `<span>👤 ${escapeHtml(info.uploader)}</span>` : ""}
            ${info.view_count ? `<span>👁 ${formatNumber(info.view_count)} izlenme</span>` : ""}
            ${info.max_height ? `<span>🎞 Maks ${info.max_height}p</span>` : ""}
          </div>
          <div class="preview-qualities">${qTags || `<span class="q-tag">Otomatik En İyi Kalite</span>`}</div>
        </div>
      </div>
    `;
  }

  $("analyzeBtn").addEventListener("click", analyzeCurrentUrl);

  // --- Download ---
  function buildDownloadPayload(url) {
    const cookies = $("optCookies").value;
    const isAnalyzedSame = state.analyzed && !state.analyzed.is_playlist && state.analyzed.url === url;
    return {
      url,
      mode: state.mode,
      video_quality: state.videoQuality,
      video_format: $("videoFormatSelect").value,
      audio_format: state.audioFormat,
      audio_quality: $("audioQualitySelect").value,
      embed_thumbnail: $("optEmbedThumb").checked,
      embed_metadata: $("optEmbedMeta").checked,
      sponsorblock: $("optSponsorBlock").checked,
      download_subtitles: $("optSubtitles").checked,
      subtitle_langs: $("optSubLangs").value.trim() || "tr,en",
      embed_subtitles: $("optEmbedSubs").checked,
      clip_start: $("clipStart").value.trim() || null,
      clip_end: $("clipEnd").value.trim() || null,
      cookies_browser: cookies !== "none" ? cookies : null,
      title_hint: isAnalyzedSame ? state.analyzed.title : null,
      thumbnail_hint: isAnalyzedSame ? state.analyzed.thumbnail : null,
      uploader_hint: isAnalyzedSame ? state.analyzed.uploader : null,
      duration_hint: isAnalyzedSame ? state.analyzed.duration : null,
    };
  }

  $("downloadBtn").addEventListener("click", async () => {
    const url = urlInput.value.trim();
    if (!url) {
      showToast("Lütfen bir video veya müzik bağlantısı girin.", "err");
      return;
    }
    try {
      const payload = buildDownloadPayload(url);
      await api("/api/download", { method: "POST", body: JSON.stringify(payload) });
      showToast("İndirme kuyruğa eklendi!", "ok");
    } catch (err) {
      showToast(err.message, "err");
    }
  });

  // --- Batch Download ---
  const batchTextarea = $("batchTextarea");
  function parseBatchUrls() {
    return batchTextarea.value
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter((l) => l.startsWith("http://") || l.startsWith("https://"));
  }

  batchTextarea.addEventListener("input", () => {
    const urls = parseBatchUrls();
    $("batchCountLabel").textContent = `${urls.length} geçerli bağlantı`;
  });

  $("batchClearBtn").addEventListener("click", () => {
    batchTextarea.value = "";
    $("batchCountLabel").textContent = "0 geçerli bağlantı";
  });

  $("batchStartBtn").addEventListener("click", async () => {
    const urls = parseBatchUrls();
    if (!urls.length) {
      showToast("En az bir geçerli URL yapıştırın.", "err");
      return;
    }
    const mode = $("batchMode").value;
    const quality = $("batchQuality").value;
    const items = urls.map((url) => ({
      url,
      mode,
      video_quality: quality,
      video_format: "mp4",
      audio_format: "mp3",
      audio_quality: "320",
    }));
    try {
      const res = await api("/api/download/batch", { method: "POST", body: JSON.stringify({ items }) });
      showToast(`${res.count} bağlantı kuyruğa eklendi!`, "ok");
      document.querySelector('.nav-item[data-tab="queue"]').click();
    } catch (err) {
      showToast(err.message, "err");
    }
  });

  // --- Task Rendering ---
  function renderTaskCard(task) {
    const isActive = ["queued", "fetching", "downloading", "processing"].includes(task.status);
    const pct = Math.min(100, Math.max(0, Number(task.progress || 0)));
    const speedStr = task.status === "downloading" && task.speed ? formatSpeed(task.speed) : "";
    const etaStr = task.status === "downloading" && task.eta != null ? `Kalan: ${formatDuration(task.eta)}` : "";
    const sizeStr =
      task.total_bytes > 0
        ? task.status === "completed"
          ? formatBytes(task.total_bytes)
          : `${formatBytes(task.downloaded_bytes)} / ${formatBytes(task.total_bytes)}`
        : "";

    let actionsHtml = "";
    if (isActive) {
      actionsHtml = `<button class="btn btn-danger-ghost btn-sm" data-act="cancel" data-id="${task.id}">İptal</button>`;
    } else if (task.status === "completed") {
      actionsHtml = `
        <button class="btn btn-secondary btn-sm" data-act="reveal" data-path="${escapeHtml(task.file_path)}">Klasörde Göster</button>
        <button class="btn btn-primary btn-sm" data-act="open" data-path="${escapeHtml(task.file_path)}">Aç</button>
        <button class="icon-btn" data-act="remove" data-id="${task.id}" title="Listeden Kaldır">✕</button>
      `;
    } else {
      actionsHtml = `<button class="icon-btn" data-act="remove" data-id="${task.id}" title="Listeden Kaldır">✕</button>`;
    }

    return `
      <div class="task-card" data-task-id="${task.id}">
        <div class="task-thumb">
          ${
            task.thumbnail
              ? `<img src="${escapeHtml(task.thumbnail)}" alt="" />`
              : `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><polygon points="5 3 19 12 5 21 5 3"/></svg>`
          }
        </div>
        <div class="task-body">
          <div class="task-top">
            <span class="detected-badge ${task.platform}">${platformLabel(task.platform)}</span>
            <span class="task-title" title="${escapeHtml(task.title)}">${escapeHtml(task.title)}</span>
            <span class="status-tag status-${task.status}">${statusLabel(task.status)}</span>
          </div>
          <div class="task-meta">
            <span>${escapeHtml(task.format_label)}</span>
            ${sizeStr ? `<span class="mono-dim">${sizeStr}</span>` : ""}
            ${speedStr ? `<span class="mono-bright">${speedStr}</span>` : ""}
            ${etaStr ? `<span class="mono-dim">${etaStr}</span>` : ""}
            <span class="mono-bright" style="margin-left:auto;">${pct.toFixed(1)}%</span>
          </div>
          <div class="progress-track">
            <div class="progress-fill ${task.status}" style="width:${pct}%"></div>
          </div>
          ${task.error_message ? `<div class="task-error" title="${escapeHtml(task.error_message)}">${escapeHtml(task.error_message)}</div>` : ""}
        </div>
        <div class="task-actions">${actionsHtml}</div>
      </div>
    `;
  }

  function renderAllTasks() {
    const tasks = [...state.tasks.values()].sort((a, b) => (b.created_at || "").localeCompare(a.created_at || ""));
    const activeCount = tasks.filter((t) => ["queued", "fetching", "downloading", "processing"].includes(t.status)).length;
    const finishedCount = tasks.length - activeCount;

    const badge = $("queueBadge");
    badge.textContent = activeCount;
    badge.classList.toggle("hidden", activeCount === 0);

    $("clearFinishedMiniBtn").style.display = finishedCount > 0 ? "inline-flex" : "none";

    const miniList = $("miniTaskList");
    const fullList = $("fullTaskList");

    if (!tasks.length) {
      miniList.innerHTML = `<div class="empty-state-compact">Henüz aktif indirme yok. Yukarıya bir bağlantı yapıştırıp hemen başlayın.</div>`;
      fullList.innerHTML = `<div class="empty-state">Kuyrukta herhangi bir indirme bulunmuyor.</div>`;
      return;
    }

    const html = tasks.map(renderTaskCard).join("");
    fullList.innerHTML = html;
    miniList.innerHTML = tasks.slice(0, 5).map(renderTaskCard).join("");
  }

  async function handleTaskListClick(e) {
    const btn = e.target.closest("[data-act]");
    if (!btn) return;
    const act = btn.dataset.act;
    const id = btn.dataset.id;
    const path = btn.dataset.path;
    try {
      if (act === "cancel") {
        await api(`/api/tasks/${id}/cancel`, { method: "POST" });
        showToast("İndirme iptal ediliyor...", "info");
      } else if (act === "remove") {
        await api(`/api/tasks/${id}`, { method: "DELETE" });
      } else if (act === "reveal") {
        await api("/api/open-file", { method: "POST", body: JSON.stringify({ path, reveal: true }) });
      } else if (act === "open") {
        await api("/api/open-file", { method: "POST", body: JSON.stringify({ path, reveal: false }) });
      }
    } catch (err) {
      showToast(err.message, "err");
    }
  }

  $("miniTaskList").addEventListener("click", handleTaskListClick);
  $("fullTaskList").addEventListener("click", handleTaskListClick);

  async function clearFinished() {
    await api("/api/tasks/clear-finished", { method: "POST" });
  }
  $("clearFinishedMiniBtn").addEventListener("click", clearFinished);
  $("clearFinishedQueueBtn").addEventListener("click", clearFinished);

  // --- History ---
  async function loadHistory() {
    try {
      const qs = new URLSearchParams({
        search: state.historySearch,
        platform: state.historyFilter,
      });
      const data = await api(`/api/history?${qs}`);
      const list = $("historyList");
      if (!data.items.length) {
        list.innerHTML = `<div class="empty-state">Kayıtlı indirme geçmişi bulunamadı.</div>`;
        return;
      }
      list.innerHTML = data.items
        .map(
          (item) => `
          <div class="task-card">
            <div class="task-thumb">
              ${
                item.thumbnail
                  ? `<img src="${escapeHtml(item.thumbnail)}" alt="" />`
                  : `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><polygon points="5 3 19 12 5 21 5 3"/></svg>`
              }
            </div>
            <div class="task-body">
              <div class="task-top">
                <span class="detected-badge ${item.platform}">${platformLabel(item.platform)}</span>
                <span class="task-title" title="${escapeHtml(item.title)}">${escapeHtml(item.title)}</span>
                <span class="status-tag status-${item.status}">${statusLabel(item.status)}</span>
              </div>
              <div class="task-meta">
                <span>${escapeHtml(item.format_label)}</span>
                <span class="mono-dim">${formatBytes(item.file_size)}</span>
                ${item.duration ? `<span class="mono-dim">${formatDuration(item.duration)}</span>` : ""}
                <span class="mono-dim">${(item.created_at || "").replace("T", " ")}</span>
              </div>
            </div>
            <div class="task-actions">
              ${
                item.file_exists
                  ? `<button class="btn btn-secondary btn-sm" data-hact="reveal" data-path="${escapeHtml(item.file_path)}">Klasör</button>
                     <button class="btn btn-primary btn-sm" data-hact="open" data-path="${escapeHtml(item.file_path)}">Aç</button>`
                  : `<span class="mono-dim" style="margin-right:6px;">Dosya taşındı</span>`
              }
              <button class="icon-btn" data-hact="del" data-id="${item.id}" title="Geçmişten Sil">✕</button>
            </div>
          </div>`
        )
        .join("");
    } catch (err) {
      showToast(err.message, "err");
    }
  }

  $("historyList").addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-hact]");
    if (!btn) return;
    const act = btn.dataset.hact;
    try {
      if (act === "reveal") {
        await api("/api/open-file", { method: "POST", body: JSON.stringify({ path: btn.dataset.path, reveal: true }) });
      } else if (act === "open") {
        await api("/api/open-file", { method: "POST", body: JSON.stringify({ path: btn.dataset.path, reveal: false }) });
      } else if (act === "del") {
        await api(`/api/history/${btn.dataset.id}`, { method: "DELETE" });
        loadHistory();
        loadStatus();
      }
    } catch (err) {
      showToast(err.message, "err");
    }
  });

  $("historySearch").addEventListener("input", (e) => {
    state.historySearch = e.target.value.trim();
    loadHistory();
  });

  $("historyFilterPills").addEventListener("click", (e) => {
    const pill = e.target.closest(".choice-pill");
    if (!pill) return;
    state.historyFilter = pill.dataset.val;
    $("historyFilterPills").querySelectorAll(".choice-pill").forEach((p) => p.classList.toggle("active", p === pill));
    loadHistory();
  });

  $("clearHistoryBtn").addEventListener("click", async () => {
    if (!confirm("Tüm indirme geçmişi kayıtları silinsin mi? (İndirilen dosyalarınız silinmez.)")) return;
    await api("/api/history", { method: "DELETE" });
    loadHistory();
    loadStatus();
    showToast("Geçmiş temizlendi.", "ok");
  });

  // --- Settings & Status ---
  async function loadStatus() {
    try {
      const s = await api("/api/status");
      const ff = $("ffmpegStatus");
      ff.textContent = s.ffmpeg_available ? "Aktif" : "Eksik";
      ff.className = `pill ${s.ffmpeg_available ? "pill-ok" : "pill-warn"}`;
      $("ytdlpVersion").textContent = s.yt_dlp_version || "—";
      $("totalStats").textContent = `${s.stats.total_downloads} (${formatBytes(s.stats.total_size)})`;
    } catch {}
  }

  async function loadSettings() {
    try {
      const s = await api("/api/settings");
      state.settings = s;
      $("setDownloadDir").value = s.download_dir || "";
      $("setFilenameTemplate").value = s.filename_template || "%(title)s.%(ext)s";
      $("setMaxConcurrent").value = String(s.max_concurrent || 3);
      $("setDefaultVideoQuality").value = s.default_video_quality || "1080";
      $("setCookiesBrowser").value = s.cookies_browser || "none";
      $("setProxy").value = s.proxy || "";
      $("setAutoAnalyze").checked = !!s.auto_analyze;
      $("setEmbedThumb").checked = !!s.embed_thumbnail;
      $("setEmbedMeta").checked = !!s.embed_metadata;
      $("setSponsorBlock").checked = !!s.sponsorblock;

      // Sync downloader defaults
      $("optEmbedThumb").checked = !!s.embed_thumbnail;
      $("optEmbedMeta").checked = !!s.embed_metadata;
      $("optSponsorBlock").checked = !!s.sponsorblock;
      $("optCookies").value = s.cookies_browser || "none";
      state.videoQuality = s.default_video_quality || "1080";
      $("videoQualityPills").querySelectorAll(".choice-pill").forEach((p) => {
        p.classList.toggle("active", p.dataset.val === state.videoQuality);
      });
    } catch {}
  }

  $("saveSettingsBtn").addEventListener("click", async () => {
    try {
      await api("/api/settings", {
        method: "PUT",
        body: JSON.stringify({
          download_dir: $("setDownloadDir").value.trim(),
          filename_template: $("setFilenameTemplate").value.trim() || "%(title)s.%(ext)s",
          max_concurrent: Number($("setMaxConcurrent").value),
          default_video_quality: $("setDefaultVideoQuality").value,
          cookies_browser: $("setCookiesBrowser").value,
          proxy: $("setProxy").value.trim(),
          auto_analyze: $("setAutoAnalyze").checked,
          embed_thumbnail: $("setEmbedThumb").checked,
          embed_metadata: $("setEmbedMeta").checked,
          sponsorblock: $("setSponsorBlock").checked,
        }),
      });
      await loadSettings();
      showToast("Ayarlar başarıyla kaydedildi!", "ok");
    } catch (err) {
      showToast(err.message, "err");
    }
  });

  $("pickFolderBtn").addEventListener("click", async () => {
    try {
      const res = await api("/api/pick-folder", { method: "POST" });
      if (res.folder) {
        $("setDownloadDir").value = res.folder;
        showToast("İndirme klasörü güncellendi.", "ok");
      }
    } catch (err) {
      showToast(err.message, "err");
    }
  });

  $("openDownloadsDirBtn").addEventListener("click", async () => {
    try {
      await api("/api/open-file", { method: "POST", body: JSON.stringify({ reveal: false }) });
    } catch (err) {
      showToast(err.message, "err");
    }
  });

  $("updateYtdlpBtn").addEventListener("click", async () => {
    const btn = $("updateYtdlpBtn");
    btn.disabled = true;
    btn.textContent = "Güncelleniyor...";
    try {
      await api("/api/update-ytdlp", { method: "POST" });
      showToast("yt-dlp güncellendi! Yeni sürümün etkinleşmesi için uygulamayı yeniden başlatın.", "ok");
    } catch (err) {
      showToast(err.message, "err");
    } finally {
      btn.disabled = false;
      btn.textContent = "yt-dlp Motorunu Güncelle";
    }
  });

  // --- WebSocket Connection ---
  function connectWS() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws`);
    state.ws = ws;

    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === "init") {
          state.tasks.clear();
          (msg.data.tasks || []).forEach((t) => state.tasks.set(t.id, t));
          renderAllTasks();
        } else if (msg.type === "task_update") {
          const prev = state.tasks.get(msg.data.id);
          state.tasks.set(msg.data.id, msg.data);
          renderAllTasks();
          if (prev && prev.status !== "completed" && msg.data.status === "completed") {
            showToast(`Tamamlandı: ${msg.data.title}`, "ok");
            loadStatus();
          } else if (prev && prev.status !== "failed" && msg.data.status === "failed") {
            showToast(`İndirme hatası: ${msg.data.error_message || msg.data.title}`, "err");
          }
        } else if (msg.type === "task_removed") {
          state.tasks.delete(msg.data.id);
          renderAllTasks();
        } else if (msg.type === "tasks_cleared") {
          (msg.data.ids || []).forEach((id) => state.tasks.delete(id));
          renderAllTasks();
        } else if (msg.type === "history_updated") {
          loadStatus();
          if ($("tab-history").classList.contains("active")) loadHistory();
        }
      } catch {}
    };

    ws.onclose = () => {
      setTimeout(connectWS, 1500);
    };
  }

  // --- Init ---
  loadSettings();
  loadStatus();
  connectWS();
})();
