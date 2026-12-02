(() => {
  const state = {
    token: localStorage.getItem("pameran_token") || "",
    user: null,
    summary: null,
    booths: [],
    ranking: null,
    badgesCatalog: [],
    cameraStream: null,
    cameraTimer: null,
    activeSharePayload: null,
  };

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function escapeHtml(text) {
    return String(text ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(message, variant = "info") {
    const box = $("#toast-container");
    const el = document.createElement("div");
    el.className = `toast ${variant === "error" ? "error" : variant === "badge" ? "badge-toast" : ""}`;
    el.textContent = message;
    box.appendChild(el);
    setTimeout(() => el.remove(), 4500);
  }

  async function api(path, options = {}) {
    const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
    if (state.token) {
      headers["Authorization"] = `Bearer ${state.token}`;
    }
    const res = await fetch(path, { ...options, headers });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `Permintaan gagal (${res.status})`);
    }
    return data;
  }

  function openModal(id) {
    $(`#${id}`).classList.remove("hidden");
  }

  function closeModal(id) {
    $(`#${id}`).classList.add("hidden");
    if (id === "modal-scanner") {
      stopCamera();
    }
  }

  function notifyNewBadges(newBadges) {
    if (!Array.isArray(newBadges) || newBadges.length === 0) return;
    newBadges.forEach((b) => {
      showToast(`Lencana Terbuka: ${b.name} (+${b.points} pts)!`, "badge");
    });
  }

  async function loadAll() {
    const [meRes, boothsRes, rankingRes, badgesRes] = await Promise.all([
      api("/api/auth/me"),
      api("/api/booths"),
      api("/api/ranking/global"),
      api("/api/badges"),
    ]);

    state.user = meRes.authenticated ? meRes.user : null;
    state.summary = meRes.authenticated ? meRes.summary : null;
    state.booths = boothsRes.booths || [];
    state.ranking = rankingRes;
    state.badgesCatalog = (state.summary ? state.summary.badges : badgesRes.badges) || [];

    renderAuth();
    renderStats();
    renderGlobalRanking();
    renderBooths();
    renderBadges();
    renderQuickBarcodeChips();
  }

  function renderAuth() {
    const area = $("#auth-area");
    if (!state.user) {
      area.innerHTML = `<button id="btn-open-auth" class="btn btn-secondary" type="button">Masuk / Daftar</button>`;
      $("#btn-open-auth").addEventListener("click", () => openModal("modal-auth"));
      $("#hero-user-status").textContent =
        "Masuk untuk mencatat kunjungan barcode Anda, menulis rating & komentar terverifikasi, serta mengumpulkan reward lencana.";
      return;
    }

    area.innerHTML = `
      <span class="user-pill">${escapeHtml(state.user.full_name)} (@${escapeHtml(state.user.username)})</span>
      <button id="btn-logout" class="btn btn-outline btn-sm" type="button">Keluar</button>
    `;
    $("#btn-logout").addEventListener("click", async () => {
      await api("/api/auth/logout", { method: "POST" }).catch(() => {});
      localStorage.removeItem("pameran_token");
      state.token = "";
      showToast("Anda telah keluar.");
      await loadAll();
    });
    $("#hero-user-status").textContent =
      `Selamat datang, ${state.user.full_name}. Scan barcode di setiap stan untuk membuka akses rating & komentar terverifikasi.`;
  }

  function renderStats() {
    const totalBooths = state.booths.length || 6;
    if (!state.summary) {
      $("#stat-visits").textContent = `0 / ${totalBooths}`;
      $("#stat-badges").textContent = `0 / ${state.badgesCatalog.length || 6}`;
      $("#stat-points").textContent = "0 pts";
      return;
    }
    $("#stat-visits").textContent = `${state.summary.visit_progress.visited} / ${state.summary.visit_progress.total}`;
    $("#stat-badges").textContent = `${state.summary.unlocked_count} / ${state.summary.total_badges}`;
    $("#stat-points").textContent = `${state.summary.total_points} pts`;
  }

  function renderGlobalRanking() {
    const termsEl = $("#global-query-terms");
    const listEl = $("#ranking-list");
    if (!state.ranking) return;

    termsEl.innerHTML = (state.ranking.global_query_terms || [])
      .map(
        (t) =>
          `<span class="term-chip">${escapeHtml(t.term)} (${(t.tfidf_weight * 100).toFixed(0)}%)</span>`
      )
      .join("");

    listEl.innerHTML = (state.ranking.rankings || [])
      .map((item) => {
        const b = item.breakdown;
        return `
        <article class="card rank-card rank-${item.rank}">
          <div class="rank-number">
            <span>#${item.rank}</span>
          </div>
          <div class="rank-main">
            <span class="tag-pill">${escapeHtml(item.category)}</span>
            <h4>${escapeHtml(item.name)}</h4>
            <p class="subtitle">${escapeHtml(item.description)}</p>
            <div class="meta-row">
              <span>Barcode: <code>${escapeHtml(item.barcode)}</code></span>
              <span>Kunjungan Terverifikasi: <strong>${item.visit_count}</strong></span>
              <span>Ulasan: <strong>${item.review_count}</strong> (Avg ${item.avg_rating}★ / Bayes ${item.bayesian_rating}★)</span>
            </div>
            <div style="margin-top:10px; display:flex; gap:8px; flex-wrap:wrap;">
              <button class="btn btn-sm btn-secondary btn-view-booth" data-id="${item.booth_id}" type="button">Detail &amp; Ulasan</button>
              <button class="btn btn-sm btn-outline btn-share-booth" data-id="${item.booth_id}" type="button">Share Peringkat</button>
            </div>
          </div>
          <div class="breakdown-panel">
            <div class="score-total-row">
              <span>Skor Global Algoritma</span>
              <strong>${item.global_score}</strong>
            </div>
            ${miniBar("BM25F (40%)", b.bm25f_norm)}
            ${miniBar("TF-IDF (20%)", b.tfidf_info_norm)}
            ${miniBar("Bayes ★ (25%)", b.bayesian_rating_norm)}
            ${miniBar("Presensi (15%)", b.visit_norm)}
          </div>
        </article>`;
      })
      .join("");

    $$(".btn-view-booth").forEach((btn) =>
      btn.addEventListener("click", () => openBoothDetail(Number(btn.dataset.id)))
    );
    $$(".btn-share-booth").forEach((btn) =>
      btn.addEventListener("click", () => openShareModal("booth_rank", Number(btn.dataset.id)))
    );
  }

  function miniBar(label, pct) {
    const safePct = Math.max(0, Math.min(100, Number(pct) || 0));
    return `
      <div class="mini-bar-row">
        <span>${label}</span>
        <div class="mini-bar-track"><div class="mini-bar-fill" style="width:${safePct}%"></div></div>
        <span>${safePct.toFixed(0)}%</span>
      </div>
    `;
  }

  function renderBooths() {
    const grid = $("#booths-grid");
    grid.innerHTML = state.booths
      .map(
        (b) => `
      <article class="card booth-card">
        <div class="booth-card-top">
          <div>
            <span class="tag-pill">#${b.rank} · ${escapeHtml(b.category)}</span>
            <h4>${escapeHtml(b.name)}</h4>
          </div>
          <span class="visit-badge ${b.visited_by_me ? "visited" : "pending"}">
            ${b.visited_by_me ? "Sudah Tag Barcode" : "Belum Dikunjungi"}
          </span>
        </div>
        <p class="subtitle">${escapeHtml(b.location)} · ${escapeHtml(b.exhibitor)}</p>
        <p style="margin:0; font-size:0.86rem;">${escapeHtml(b.description)}</p>
        <div class="barcode-preview">
          <img src="${b.barcode_svg_url}" alt="Barcode ${escapeHtml(b.barcode)}" loading="lazy" />
        </div>
        <div class="meta-row">
          <span>Skor Global: <strong>${b.global_score}</strong></span>
          <span>Kunjungan: <strong>${b.visit_count}</strong></span>
          <span>Rating: <strong>${b.avg_rating || "-"}★</strong> (${b.review_count})</span>
        </div>
        <div class="booth-actions">
          <button class="btn btn-sm btn-primary btn-quick-scan" data-barcode="${escapeHtml(b.barcode)}" type="button">
            ${b.visited_by_me ? "Terverifikasi" : "Tag Barcode Stan"}
          </button>
          <button class="btn btn-sm btn-secondary btn-open-detail" data-id="${b.booth_id}" type="button">
            Rating &amp; Komentar
          </button>
          <button class="btn btn-sm btn-outline btn-share-booth-card" data-id="${b.booth_id}" type="button">
            Share
          </button>
        </div>
      </article>`
      )
      .join("");

    $$(".btn-quick-scan").forEach((btn) =>
      btn.addEventListener("click", () => performBarcodeCheckin(btn.dataset.barcode))
    );
    $$(".btn-open-detail").forEach((btn) =>
      btn.addEventListener("click", () => openBoothDetail(Number(btn.dataset.id)))
    );
    $$(".btn-share-booth-card").forEach((btn) =>
      btn.addEventListener("click", () => openShareModal("booth_rank", Number(btn.dataset.id)))
    );
  }

  function renderBadges() {
    const grid = $("#badges-grid");
    grid.innerHTML = state.badgesCatalog
      .map(
        (badge) => `
      <article class="card badge-card ${badge.unlocked ? "unlocked" : "locked"}">
        <div class="badge-head">
          <span class="tier-pill tier-${escapeHtml(badge.tier)}">${escapeHtml(badge.tier)} · +${badge.points} pts</span>
          <span style="font-size:0.78rem; color:${badge.unlocked ? "#4ade80" : "#94a3b8"}; font-weight:700;">
            ${badge.unlocked ? "TERBUKA" : "TERKUNCI"}
          </span>
        </div>
        <h4 style="margin:2px 0;">${escapeHtml(badge.name)}</h4>
        <p style="margin:0; font-size:0.84rem; color:var(--muted);">${escapeHtml(badge.description)}</p>
        ${
          badge.awarded_at
            ? `<small style="color:var(--muted);">Diraih: ${escapeHtml(badge.awarded_at)}</small>`
            : ""
        }
      </article>`
      )
      .join("");
  }

  function renderQuickBarcodeChips() {
    const box = $("#quick-barcode-chips");
    box.innerHTML = state.booths
      .map(
        (b) =>
          `<button type="button" class="btn btn-xs btn-outline quick-chip-btn" data-barcode="${escapeHtml(b.barcode)}">${escapeHtml(b.barcode)} (${escapeHtml(b.category)})</button>`
      )
      .join("");
    $$(".quick-chip-btn").forEach((btn) =>
      btn.addEventListener("click", async () => {
        $("#barcode-input").value = btn.dataset.barcode;
        await performBarcodeCheckin(btn.dataset.barcode);
      })
    );
  }

  async function performBarcodeCheckin(barcode) {
    if (!state.user) {
      showToast("Silakan login terlebih dahulu sebelum tag barcode.", "error");
      openModal("modal-auth");
      return;
    }
    try {
      const res = await api("/api/checkins", {
        method: "POST",
        body: JSON.stringify({ barcode }),
      });
      showToast(res.message);
      notifyNewBadges(res.newly_awarded_badges);
      closeModal("modal-scanner");
      await loadAll();
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  function openBoothDetail(boothId) {
    const booth = state.booths.find((b) => b.booth_id === boothId);
    if (!booth) return;

    $("#detail-category").textContent = `#${booth.rank} Global · ${booth.category}`;
    $("#detail-name").textContent = booth.name;

    const myReview =
      state.summary && state.summary.reviews_by_booth
        ? state.summary.reviews_by_booth[String(boothId)]
        : null;
    const initialRating = myReview ? myReview.rating : 5;
    const initialComment = myReview ? myReview.comment : "";

    const fieldContribs = booth.breakdown.bm25f_field_contributions || {};
    const fieldSummary = Object.entries(fieldContribs)
      .map(([k, v]) => `${k}: ${v}`)
      .join(" · ");

    const reviewGateHtml = !state.user
      ? `<div class="card" style="background:var(--surface-2);">
           <p style="margin:0 0 8px;">Masuk dan tag barcode stan ini terlebih dahulu untuk menulis rating &amp; komentar.</p>
           <button id="btn-detail-login" class="btn btn-primary btn-sm" type="button">Masuk Sekarang</button>
         </div>`
      : !booth.visited_by_me
      ? `<div class="card" style="background:var(--surface-2);">
           <p style="margin:0 0 8px;">Anda belum melakukan tag barcode pada stan ini (<code>${escapeHtml(booth.barcode)}</code>).</p>
           <button id="btn-detail-scan" class="btn btn-primary btn-sm" type="button">Tag Barcode Stan Ini Sekarang</button>
         </div>`
      : `<form id="form-review" class="form-stack card" style="background:var(--surface-2);">
           <div style="display:flex; justify-content:space-between; align-items:center;">
             <strong>${myReview ? "Perbarui Rating & Komentar Anda" : "Tulis Rating & Komentar Terverifikasi"}</strong>
             <span class="visit-badge visited">Presensi Terverifikasi</span>
           </div>
           <div>
             <span style="font-size:0.84rem; display:block; margin-bottom:6px;">Pilih Rating:</span>
             <div class="star-picker" id="star-picker">
               ${[1, 2, 3, 4, 5]
                 .map(
                   (n) =>
                     `<button type="button" class="star-btn ${n <= initialRating ? "active" : ""}" data-star="${n}">${n}★</button>`
                 )
                 .join("")}
             </div>
           </div>
           <label>Komentar / Ulasan Pengunjung (dianalisis TF-IDF + BM25F)
             <textarea id="review-comment" rows="3" minlength="5" required placeholder="Tuliskan pengalaman, kualitas demo, atau inovasi yang Anda temui di stan ini...">${escapeHtml(initialComment)}</textarea>
           </label>
           <button class="btn btn-primary" type="submit">Kirim &amp; Perbarui Skor Algoritma</button>
         </form>`;

    const reviewsHtml = (booth.reviews || []).length
      ? booth.reviews
          .map(
            (rv) => `
          <div class="review-item">
            <div class="review-item-head">
              <strong>${escapeHtml(rv.full_name)} (@${escapeHtml(rv.username)})</strong>
              <span style="color:var(--gold); font-weight:700;">${"★".repeat(rv.rating)}${"☆".repeat(5 - rv.rating)}</span>
            </div>
            <p style="margin:0; font-size:0.86rem;">${escapeHtml(rv.comment)}</p>
          </div>`
          )
          .join("")
      : `<p class="subtitle">Belum ada ulasan terverifikasi pada stan ini.</p>`;

    $("#detail-body").innerHTML = `
      <p style="margin-top:0;">${escapeHtml(booth.description)}</p>
      <div class="meta-row" style="margin-bottom:12px;">
        <span>Lokasi: <strong>${escapeHtml(booth.location)}</strong></span>
        <span>Penyelenggara: <strong>${escapeHtml(booth.exhibitor)}</strong></span>
        <span>Skor Algoritma: <strong>${booth.global_score}</strong></span>
      </div>
      <p class="subtitle" style="margin-bottom:12px;">Kontribusi field BM25F: ${escapeHtml(fieldSummary || "-")}</p>
      <div class="barcode-preview" style="margin-bottom:14px;">
        <img src="${booth.barcode_svg_url}" alt="Barcode ${escapeHtml(booth.barcode)}" />
      </div>
      ${reviewGateHtml}
      <h4 style="margin:16px 0 6px;">Ulasan Pengunjung Terverifikasi (${(booth.reviews || []).length})</h4>
      <div class="review-list">${reviewsHtml}</div>
    `;

    openModal("modal-booth");

    if ($("#btn-detail-login")) {
      $("#btn-detail-login").addEventListener("click", () => {
        closeModal("modal-booth");
        openModal("modal-auth");
      });
    }
    if ($("#btn-detail-scan")) {
      $("#btn-detail-scan").addEventListener("click", async () => {
        await performBarcodeCheckin(booth.barcode);
        openBoothDetail(boothId);
      });
    }
    if ($("#form-review")) {
      let chosenRating = initialRating;
      $$("#star-picker .star-btn").forEach((sbtn) => {
        sbtn.addEventListener("click", () => {
          chosenRating = Number(sbtn.dataset.star);
          $$("#star-picker .star-btn").forEach((b) =>
            b.classList.toggle("active", Number(b.dataset.star) <= chosenRating)
          );
        });
      });

      $("#form-review").addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          const comment = $("#review-comment").value;
          const res = await api("/api/reviews", {
            method: "POST",
            body: JSON.stringify({ booth_id: boothId, rating: chosenRating, comment }),
          });
          showToast(res.message);
          notifyNewBadges(res.newly_awarded_badges);
          await loadAll();
          openBoothDetail(boothId);
        } catch (err) {
          showToast(err.message, "error");
        }
      });
    }
  }

  function openShareModal(shareType, targetId = null) {
    let text = "";
    const appUrl = window.location.origin;

    if (shareType === "booth_rank" && targetId) {
      const b = state.booths.find((x) => x.booth_id === targetId);
      if (b) {
        text = `Peringkat #${b.rank} Pameran (Skor Algoritma TF-IDF + BM25F: ${b.global_score}): ${b.name} (${b.category}) — ${b.visit_count} kunjungan terverifikasi & rating ${b.avg_rating || "-"}★. Cek detailnya di ${appUrl}`;
      }
    } else if (shareType === "profile_badges" && state.summary) {
      const unlocked = state.badgesCatalog
        .filter((b) => b.unlocked)
        .map((b) => b.name)
        .join(", ");
      text = `Saya telah mengunjungi ${state.summary.visit_progress.visited}/${state.summary.visit_progress.total} stan di ExpoPresence dan meraih ${state.summary.unlocked_count} lencana (${state.summary.total_points} pts): ${unlocked || "Belum ada lencana"}. ${appUrl}`;
    } else {
      const top3 = (state.ranking?.rankings || [])
        .slice(0, 3)
        .map((r) => `#${r.rank} ${r.name} (${r.global_score})`)
        .join(" | ");
      text = `Top 3 Peringkat Global Pameran (ditentukan algoritma TF-IDF + BM25F): ${top3}. Lihat selengkapnya di ${appUrl}`;
    }

    state.activeSharePayload = { share_type: shareType, target_id: targetId, text };
    $("#share-preview").value = text;
    $("#link-share-wa").href = `https://wa.me/?text=${encodeURIComponent(text)}`;
    $("#link-share-x").href = `https://twitter.com/intent/tweet?text=${encodeURIComponent(text)}`;
    openModal("modal-share");
  }

  async function logShare(channel) {
    if (!state.user || !state.activeSharePayload) return;
    try {
      const res = await api("/api/shares", {
        method: "POST",
        body: JSON.stringify({
          share_type: state.activeSharePayload.share_type,
          target_id: state.activeSharePayload.target_id,
          channel,
        }),
      });
      notifyNewBadges(res.newly_awarded_badges);
      await loadAll();
    } catch (_) {}
  }

  async function toggleCamera() {
    if (state.cameraStream) {
      stopCamera();
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      showToast("Browser tidak mendukung akses kamera. Gunakan input manual atau simulasi cepat.", "error");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
      state.cameraStream = stream;
      const video = $("#scanner-video");
      video.srcObject = stream;
      await video.play();
      $("#camera-box").classList.remove("hidden");
      $("#btn-toggle-camera").textContent = "Matikan Kamera";

      if ("BarcodeDetector" in window) {
        const detector = new window.BarcodeDetector({ formats: ["code_39", "code_128", "qr_code"] });
        state.cameraTimer = setInterval(async () => {
          try {
            const codes = await detector.detect(video);
            if (codes.length > 0 && codes[0].rawValue) {
              const detected = codes[0].rawValue.trim();
              $("#barcode-input").value = detected;
              stopCamera();
              await performBarcodeCheckin(detected);
            }
          } catch (_) {}
        }, 500);
      } else {
        showToast("Kamera aktif, namun BarcodeDetector belum tersedia di browser ini. Ketik kode barcode di bawah.", "info");
      }
    } catch (err) {
      showToast(`Kamera tidak dapat diakses: ${err.message}`, "error");
    }
  }

  function stopCamera() {
    if (state.cameraTimer) {
      clearInterval(state.cameraTimer);
      state.cameraTimer = null;
    }
    if (state.cameraStream) {
      state.cameraStream.getTracks().forEach((t) => t.stop());
      state.cameraStream = null;
    }
    $("#camera-box").classList.add("hidden");
    $("#btn-toggle-camera").textContent = "Aktifkan Kamera Scanner";
  }

  // Event Wiring
  function bindEvents() {
    $$(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        $$(".tab-btn").forEach((b) => b.classList.remove("active"));
        $$(".tab-panel").forEach((p) => p.classList.remove("active"));
        btn.classList.add("active");
        $(`#${btn.dataset.tab}`).classList.add("active");
      });
    });

    $$("[data-close]").forEach((el) => {
      el.addEventListener("click", () => closeModal(el.dataset.close));
    });

    $("#btn-open-scanner").addEventListener("click", () => openModal("modal-scanner"));
    $("#btn-scan-from-tab").addEventListener("click", () => openModal("modal-scanner"));
    $("#btn-toggle-camera").addEventListener("click", toggleCamera);

    $("#btn-share-global").addEventListener("click", () => openShareModal("global_ranking"));
    $("#btn-share-badges").addEventListener("click", () => openShareModal("profile_badges"));

    $("#switch-login").addEventListener("click", () => {
      $("#switch-login").classList.add("active");
      $("#switch-register").classList.remove("active");
      $("#form-login").classList.remove("hidden");
      $("#form-register").classList.add("hidden");
    });
    $("#switch-register").addEventListener("click", () => {
      $("#switch-register").classList.add("active");
      $("#switch-login").classList.remove("active");
      $("#form-register").classList.remove("hidden");
      $("#form-login").classList.add("hidden");
    });

    $("#form-login").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/auth/login", {
          method: "POST",
          body: JSON.stringify({
            username: $("#login-username").value,
            password: $("#login-password").value,
          }),
        });
        state.token = res.token;
        localStorage.setItem("pameran_token", res.token);
        closeModal("modal-auth");
        showToast(`Selamat datang, ${res.user.full_name}!`);
        await loadAll();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    $$(".demo-login-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        $("#login-username").value = btn.dataset.user;
        $("#login-password").value = "pameran123";
        $("#form-login").dispatchEvent(new Event("submit"));
      });
    });

    $("#form-register").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/auth/register", {
          method: "POST",
          body: JSON.stringify({
            full_name: $("#reg-fullname").value,
            username: $("#reg-username").value,
            email: $("#reg-email").value,
            password: $("#reg-password").value,
          }),
        });
        state.token = res.token;
        localStorage.setItem("pameran_token", res.token);
        closeModal("modal-auth");
        showToast(`Akun ${res.user.username} berhasil dibuat!`);
        await loadAll();
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    $("#form-barcode").addEventListener("submit", async (e) => {
      e.preventDefault();
      await performBarcodeCheckin($("#barcode-input").value);
      $("#barcode-input").value = "";
    });

    $("#btn-native-share").addEventListener("click", async () => {
      const text = $("#share-preview").value;
      if (navigator.share) {
        try {
          await navigator.share({
            title: "ExpoPresence — Peringkat & Lencana Pameran",
            text,
            url: window.location.origin,
          });
          await logShare("web_share");
          showToast("Berhasil dibagikan!");
          return;
        } catch (_) {}
      }
      await navigator.clipboard?.writeText(text).catch(() => {});
      await logShare("clipboard");
      showToast("Teks dibagikan / disalin ke clipboard!");
    });

    $("#btn-copy-share").addEventListener("click", async () => {
      const text = $("#share-preview").value;
      await navigator.clipboard?.writeText(text).catch(() => {});
      await logShare("clipboard");
      showToast("Teks berhasil disalin ke clipboard!");
    });

    $("#link-share-wa").addEventListener("click", () => logShare("whatsapp"));
    $("#link-share-x").addEventListener("click", () => logShare("x_twitter"));
  }

  bindEvents();
  loadAll().catch((err) => showToast(err.message, "error"));
})();
