// Copyright (c) 2026, Herdem
// License: GNU General Public License v3. See license.txt
//
// Shared renderer for the "Canli Durma Panosu": shows every workstation that
// currently has an open Downtime Entry as an image card, together with the stop
// time and a live "down for" counter.
//
// Used by:
//   * the Desk page              (herdem_manufacturing/page/durma-panosu)
//   * the full-screen web page   (www/downtime-dashboard.html)
//
// Exposes window.herdem_downtime.mount(container, { data, fullscreenButton }).

(function () {
	"use strict";

	var API = "/api/method/herdem_manufacturing.api.get_active_downtimes";
	var STYLE_ID = "herdem-downtime-styles";
	var TICK_MS = 1000; // live duration refresh
	var POLL_MS = 30000; // re-read the Downtime Entry table

	var CSS = [
		".hdt-wrap{--hdt-bg:#0b1220;--hdt-panel:#111b30;--hdt-card:#16213c;--hdt-border:#26365a;",
		"--hdt-text:#e8eefb;--hdt-muted:#93a6c8;--hdt-red:#ef4444;--hdt-amber:#f59e0b;",
		"--hdt-green:#22c55e;background:var(--hdt-bg);color:var(--hdt-text);",
		"font-family:Inter,'Segoe UI',Roboto,system-ui,-apple-system,sans-serif;",
		"min-height:100%;display:flex;flex-direction:column;padding:18px 20px 8px;box-sizing:border-box;}",
		".hdt-wrap.hdt-desk{background:var(--hdt-bg);border-radius:12px;min-height:640px;}",
		".hdt-topbar{display:flex;align-items:center;gap:16px;flex-wrap:wrap;margin-bottom:16px;}",
		".hdt-title{font-size:22px;font-weight:700;letter-spacing:.3px;display:flex;align-items:center;gap:10px;}",
		".hdt-dot{width:11px;height:11px;border-radius:50%;background:var(--hdt-red);",
		"box-shadow:0 0 0 0 rgba(239,68,68,.7);animation:hdt-pulse 1.8s infinite;}",
		"@keyframes hdt-pulse{0%{box-shadow:0 0 0 0 rgba(239,68,68,.6)}70%{box-shadow:0 0 0 12px rgba(239,68,68,0)}100%{box-shadow:0 0 0 0 rgba(239,68,68,0)}}",
		".hdt-summary{display:flex;align-items:center;gap:10px;background:var(--hdt-panel);",
		"border:1px solid var(--hdt-border);border-radius:999px;padding:7px 16px;font-size:15px;}",
		".hdt-summary b{color:var(--hdt-red);font-size:19px;margin-right:2px;}",
		".hdt-spacer{flex:1 1 auto;}",
		".hdt-clock{font-variant-numeric:tabular-nums;font-size:20px;font-weight:600;letter-spacing:.5px;}",
		".hdt-updated{font-size:12px;color:var(--hdt-muted);text-align:right;line-height:1.3;}",
		".hdt-btn{background:transparent;border:1px solid var(--hdt-border);color:var(--hdt-text);",
		"border-radius:8px;padding:7px 12px;cursor:pointer;font-size:13px;}",
		".hdt-btn:hover{background:var(--hdt-panel);}",
		".hdt-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(310px,1fr));gap:16px;",
		"padding-bottom:16px;}",
		".hdt-card{background:var(--hdt-card);border:1px solid var(--hdt-border);border-left:5px solid var(--hdt-red);",
		"border-radius:14px;overflow:hidden;display:flex;flex-direction:column;",
		"box-shadow:0 8px 24px rgba(0,0,0,.28);}",
		".hdt-card-img{height:150px;background:#0a1223;display:flex;align-items:center;justify-content:center;",
		"border-bottom:1px solid var(--hdt-border);overflow:hidden;}",
		".hdt-card-img img{max-width:100%;max-height:100%;object-fit:contain;display:block;}",
		".hdt-card-img .hdt-placeholder{color:#3d4f75;font-size:52px;line-height:1;}",
		".hdt-card-body{padding:14px 16px 16px;display:flex;flex-direction:column;gap:8px;}",
		".hdt-ws{font-size:18px;font-weight:700;line-height:1.25;}",
		".hdt-timer{font-variant-numeric:tabular-nums;font-size:30px;font-weight:800;color:var(--hdt-red);",
		"letter-spacing:.5px;line-height:1.05;}",
		".hdt-timer small{font-size:12px;font-weight:600;color:var(--hdt-muted);display:block;",
		"letter-spacing:.4px;text-transform:uppercase;margin-top:2px;}",
		".hdt-since{font-size:13px;color:var(--hdt-muted);}",
		".hdt-since b{color:var(--hdt-text);font-weight:600;}",
		".hdt-meta{display:flex;flex-direction:column;gap:5px;margin-top:4px;border-top:1px dashed var(--hdt-border);",
		"padding-top:9px;font-size:13px;}",
		".hdt-row{display:flex;gap:8px;}",
		".hdt-row .hdt-k{color:var(--hdt-muted);min-width:74px;}",
		".hdt-row .hdt-v{color:var(--hdt-text);word-break:break-word;flex:1;}",
		".hdt-tag{display:inline-block;background:#3b1620;color:#fca5a5;border:1px solid #53212c;",
		"border-radius:6px;padding:1px 8px;font-size:12px;font-weight:600;}",
		".hdt-empty{flex:1 1 auto;display:flex;flex-direction:column;align-items:center;justify-content:center;",
		"gap:10px;color:var(--hdt-muted);padding:60px 20px;text-align:center;}",
		".hdt-empty .hdt-ok{font-size:56px;color:var(--hdt-green);line-height:1;}",
		".hdt-empty h3{color:var(--hdt-text);font-size:22px;margin:6px 0 0;}",
		".hdt-error{margin:0 0 14px;background:#3b1620;border:1px solid #53212c;color:#fca5a5;",
		"border-radius:10px;padding:10px 14px;font-size:13px;}",
		".hdt-hidden{display:none!important;}",
		"@media (max-width:520px){.hdt-timer{font-size:26px}.hdt-title{font-size:18px}}",
	].join("");

	function ensureStyles() {
		if (document.getElementById(STYLE_ID)) return;
		var style = document.createElement("style");
		style.id = STYLE_ID;
		style.textContent = CSS;
		document.head.appendChild(style);
	}

	function escapeHtml(value) {
		return String(value == null ? "" : value)
			.replace(/&/g, "&amp;")
			.replace(/</g, "&lt;")
			.replace(/>/g, "&gt;")
			.replace(/"/g, "&quot;")
			.replace(/'/g, "&#39;");
	}

	function pad2(n) {
		return (n < 10 ? "0" : "") + n;
	}

	// 3 s 04:05  ->  "3 gün 04:05:06"
	function formatDuration(seconds) {
		seconds = Math.max(0, Math.floor(seconds));
		var days = Math.floor(seconds / 86400);
		var h = Math.floor((seconds % 86400) / 3600);
		var m = Math.floor((seconds % 3600) / 60);
		var s = seconds % 60;
		var hms = pad2(h) + ":" + pad2(m) + ":" + pad2(s);
		return days > 0 ? days + " gün " + hms : hms;
	}

	function clockString(date) {
		return pad2(date.getHours()) + ":" + pad2(date.getMinutes()) + ":" + pad2(date.getSeconds());
	}

	function metaRow(label, value) {
		if (!value) return "";
		return (
			'<div class="hdt-row"><span class="hdt-k">' +
			escapeHtml(label) +
			'</span><span class="hdt-v">' +
			value +
			"</span></div>"
		);
	}

	function cardHtml(row) {
		var img = row.image
			? '<img src="' + escapeHtml(row.image) + '" alt="' + escapeHtml(row.workstation_name || row.workstation) + '">'
			: '<span class="hdt-placeholder">&#9881;</span>';

		var reason = row.durma_kodu
			? '<span class="hdt-tag">' + escapeHtml(row.durma_kodu) + "</span>"
			: "";
		var remarks = row.remarks ? escapeHtml(row.remarks) : "";
		var reasonLine = row.remarks
			? metaRow("Neden", reason + (remarks ? " " + remarks : ""))
			: reason
			? metaRow("Neden", reason)
			: "";

		var operator = row.operator_name || row.operator;

		return (
			'<div class="hdt-card" data-name="' +
			escapeHtml(row.name) +
			'">' +
			'<div class="hdt-card-img">' +
			img +
			"</div>" +
			'<div class="hdt-card-body">' +
			'<div class="hdt-ws">' +
			escapeHtml(row.workstation_name || row.workstation) +
			"</div>" +
			'<div class="hdt-timer" data-base="' +
			Number(row.elapsed_seconds || 0) +
			'">' +
			formatDuration(row.elapsed_seconds || 0) +
			"<small>süredir duruyor</small></div>" +
			'<div class="hdt-since">Duruş başlangıcı: <b>' +
			escapeHtml(row.from_time_display || "-") +
			"</b></div>" +
			'<div class="hdt-meta">' +
			reasonLine +
			metaRow("Operatör", escapeHtml(operator)) +
			metaRow("İş Emri", escapeHtml(row.job_card)) +
			metaRow("Üretim Emri", escapeHtml(row.work_order)) +
			metaRow("Ürün", escapeHtml(row.item)) +
			"</div>" +
			"</div>" +
			"</div>"
		);
	}

	function mount(container, options) {
		options = options || {};
		var el = typeof container === "string" ? document.querySelector(container) : container;
		if (!el) {
			console.error("herdem_downtime.mount: container not found");
			return null;
		}

		ensureStyles();
		el.classList.add("hdt-wrap");

		var self = {
			rows: [],
			baseElapsed: {},
			fetchedAt: Date.now(),
			timer: null,
			poller: null,
			clocker: null,
			stopped: false,
		};

		function fullscreenButtonHtml() {
			if (options.fullscreenButton === false) return "";
			return '<button class="hdt-btn hdt-fs" title="Tam ekran">&#9974; Tam Ekran</button>';
		}

		function shellHtml() {
			return (
				'<div class="hdt-topbar">' +
				'<div class="hdt-title"><span class="hdt-dot"></span>' +
				escapeHtml(options.title || "Canlı Durma Panosu") +
				"</div>" +
				'<div class="hdt-summary"><b class="hdt-count">0</b> iş istasyonu duruyor</div>' +
				'<div class="hdt-spacer"></div>' +
				'<div class="hdt-updated">Son güncelleme<br><span class="hdt-upd-time">-</span></div>' +
				'<div class="hdt-clock">' +
				clockString(new Date()) +
				"</div>" +
				fullscreenButtonHtml() +
				"</div>" +
				'<div class="hdt-error hdt-hidden"></div>' +
				'<div class="hdt-grid"></div>' +
				'<div class="hdt-empty hdt-hidden">' +
				'<div class="hdt-ok">&#10003;</div>' +
				"<h3>Şu anda duran iş istasyonu yok</h3>" +
				"<div>Tüm istasyonlar çalışıyor.</div>" +
				"</div>"
			);
		}

		el.innerHTML = shellHtml();

		var $grid = el.querySelector(".hdt-grid");
		var $empty = el.querySelector(".hdt-empty");
		var $error = el.querySelector(".hdt-error");
		var $count = el.querySelector(".hdt-count");
		var $clock = el.querySelector(".hdt-clock");
		var $updated = el.querySelector(".hdt-upd-time");
		var $fs = el.querySelector(".hdt-fs");

		if ($fs) {
			$fs.addEventListener("click", function () {
				var target = document.documentElement;
				if (!document.fullscreenElement && target.requestFullscreen) {
					target.requestFullscreen();
				} else if (document.exitFullscreen) {
					document.exitFullscreen();
				}
			});
		}

		function setError(message) {
			if (!message) {
				$error.classList.add("hdt-hidden");
				$error.textContent = "";
				return;
			}
			$error.textContent = message;
			$error.classList.remove("hdt-hidden");
		}

		function render() {
			var rows = self.rows || [];
			$count.textContent = rows.length;

			if (!rows.length) {
				$grid.innerHTML = "";
				$grid.classList.add("hdt-hidden");
				$empty.classList.remove("hdt-hidden");
				return;
			}

			$grid.classList.remove("hdt-hidden");
			$empty.classList.add("hdt-hidden");
			$grid.innerHTML = rows.map(cardHtml).join("");
		}

		function tick() {
			var drift = (Date.now() - self.fetchedAt) / 1000;
			var timers = $grid.querySelectorAll(".hdt-timer");
			for (var i = 0; i < timers.length; i++) {
				var base = Number(timers[i].getAttribute("data-base") || 0);
				var text = formatDuration(base + drift);
				// keep the "süredir duruyor" caption
				var caption = timers[i].querySelector("small");
				if (caption) {
					timers[i].firstChild.nodeValue = text;
				} else {
					timers[i].textContent = text;
				}
			}
			if ($clock) $clock.textContent = clockString(new Date());
		}

		function setData(rows) {
			self.rows = Array.isArray(rows) ? rows : [];
			self.fetchedAt = Date.now();
			render();
			var now = new Date();
			$updated.textContent = clockString(now);
		}

		function fetchData() {
			return fetch(API + "?_=" + Date.now(), {
				headers: { Accept: "application/json" },
				credentials: "same-origin",
			})
				.then(function (res) {
					if (!res.ok) throw new Error("HTTP " + res.status);
					return res.json();
				})
				.then(function (data) {
					setError("");
					setData((data && data.message) || []);
				})
				.catch(function (err) {
					setError("Veri alınamadı (" + err.message + "). Tekrar denenecek…");
				});
		}

		// First paint: use server-provided data if any, then always re-fetch so
		// durations and the workstation list are fresh.
		if (options.data && options.data.length !== undefined) {
			setData(options.data);
		} else {
			setData([]);
		}
		fetchData();

		self.timer = setInterval(tick, TICK_MS);
		self.poller = setInterval(fetchData, options.pollMs || POLL_MS);

		self.reload = fetchData;
		self.stop = function () {
			if (self.stopped) return;
			self.stopped = true;
			clearInterval(self.timer);
			clearInterval(self.poller);
		};

		return self;
	}

	window.herdem_downtime = { mount: mount, formatDuration: formatDuration };
})();
