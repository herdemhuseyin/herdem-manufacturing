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
	var COUNTS_API = "/api/method/herdem_manufacturing.api.get_workstation_status_counts";
	var IDLE_API = "/api/method/herdem_manufacturing.api.get_idle_workstations";
	var PROD_API = "/api/method/herdem_manufacturing.api.get_producing_workstations_detail";
	var PLANT_FLOORS_API = "/api/method/herdem_manufacturing.api.get_plant_floors";
	var FLOOR_STORAGE_KEY = "hdt_plant_floor";
	var STYLE_ID = "herdem-downtime-styles";
	var TICK_MS = 1000; // live duration refresh
	var POLL_MS = 30000; // re-read the Downtime Entry table

	var CSS = [
		".hdt-wrap{--hdt-bg:#0b1220;--hdt-panel:#111b30;--hdt-card:#16213c;--hdt-border:#26365a;",
		"--hdt-text:#e8eefb;--hdt-muted:#93a6c8;--hdt-red:#ef4444;--hdt-amber:#f59e0b;--hdt-accent:#fbbf24;",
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
		".hdt-chips{display:flex;align-items:center;gap:8px;flex-wrap:wrap;}",
		".hdt-chip{display:inline-flex;align-items:center;gap:6px;background:var(--hdt-panel);",
		"border:1px solid var(--hdt-border);border-radius:999px;padding:6px 13px;font-size:13px;color:var(--hdt-muted);}",
		".hdt-chip b{font-size:16px;color:var(--hdt-text);font-variant-numeric:tabular-nums;}",
		".hdt-chip.hdt-chip-prod{border-color:#1f5b3a;}",
		".hdt-chip.hdt-chip-prod b{color:var(--hdt-green);}",
		".hdt-chip.hdt-chip-idle b{color:var(--hdt-muted);}",
		".hdt-filter{display:flex;align-items:center;gap:8px;background:var(--hdt-panel);",
		"border:1px solid var(--hdt-border);border-radius:8px;padding:4px 8px 4px 12px;font-size:13px;color:var(--hdt-muted);}",
		".hdt-filter label{white-space:nowrap;}",
		".hdt-select{background:var(--hdt-card);border:1px solid var(--hdt-border);color:var(--hdt-text);",
		"border-radius:6px;padding:6px 8px;font-size:13px;font-weight:600;cursor:pointer;max-width:220px;}",
		".hdt-select:focus{outline:2px solid var(--hdt-accent);outline-offset:1px;}",
		".hdt-spacer{flex:1 1 auto;}",
		".hdt-clock{font-variant-numeric:tabular-nums;font-size:20px;font-weight:600;letter-spacing:.5px;}",
		".hdt-updated{font-size:12px;color:var(--hdt-muted);text-align:right;line-height:1.3;}",
		".hdt-btn{background:transparent;border:1px solid var(--hdt-border);color:var(--hdt-text);",
		"border-radius:8px;padding:7px 12px;cursor:pointer;font-size:13px;}",
		".hdt-btn:hover{background:var(--hdt-panel);}",
		".hdt-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;",
		"padding-bottom:16px;}",
		".hdt-tabs{display:flex;gap:8px;margin:0 0 14px;flex-wrap:wrap;}",
		".hdt-tab{background:var(--hdt-panel);border:1px solid var(--hdt-border);color:var(--hdt-muted);",
		"border-radius:8px;padding:8px 14px;font-size:14px;font-weight:600;cursor:pointer;}",
		".hdt-tab.is-active{background:var(--hdt-card);color:var(--hdt-text);border-color:var(--hdt-accent);}",
		".hdt-tab-count{display:inline-block;min-width:20px;text-align:center;background:var(--hdt-bg);",
		"border-radius:999px;padding:1px 7px;margin-left:6px;font-size:12px;}",
		".hdt-tab.is-active .hdt-tab-count{background:var(--hdt-accent);color:#111;}",
		".hdt-idle-wrap,.hdt-prod-wrap{overflow:auto;border:1px solid var(--hdt-border);border-radius:12px;",
		"background:var(--hdt-card);max-height:calc(100vh - 230px);padding-bottom:6px;}",
		".hdt-idle-table,.hdt-prod-table{width:100%;border-collapse:collapse;font-size:14px;}",
		".hdt-idle-table th,.hdt-prod-table th{position:sticky;top:0;background:var(--hdt-panel);color:var(--hdt-muted);",
		"text-align:left;padding:10px 12px;font-weight:600;border-bottom:1px solid var(--hdt-border);",
		"white-space:nowrap;z-index:1;}",
		".hdt-idle-table td,.hdt-prod-table td{padding:10px 12px;border-bottom:1px solid var(--hdt-border);vertical-align:top;}",
		".hdt-idle-table tr:last-child td,.hdt-prod-table tr:last-child td{border-bottom:none;}",
		".hdt-idle-table tr:hover td,.hdt-prod-table tr:hover td{background:rgba(255,255,255,.03);}",
		".hdt-idle-name,.hdt-prod-name{font-weight:700;color:var(--hdt-accent);}",
		".hdt-idle-duration,.hdt-prod-duration{font-variant-numeric:tabular-nums;font-weight:700;color:var(--hdt-muted);white-space:nowrap;}",
		".hdt-sub{display:block;font-size:12px;color:var(--hdt-muted);font-weight:400;margin-top:2px;}",
		".hdt-card{background:var(--hdt-card);border:1px solid var(--hdt-border);border-left:5px solid var(--hdt-red);",
		"border-radius:14px;overflow:hidden;display:flex;flex-direction:column;",
		"box-shadow:0 8px 24px rgba(0,0,0,.28);}",
		".hdt-card-body{padding:16px 16px 16px;display:flex;flex-direction:column;gap:8px;}",
		".hdt-ws{font-size:27px;font-weight:800;line-height:1.2;text-align:center;color:var(--hdt-accent);",
		"letter-spacing:.6px;padding:2px 0 12px;border-bottom:1px solid var(--hdt-border);word-break:break-word;}",
		".hdt-timer{font-variant-numeric:tabular-nums;font-size:30px;font-weight:800;color:var(--hdt-red);",
		"letter-spacing:.5px;line-height:1.05;text-align:center;}",
		".hdt-timer small{font-size:12px;font-weight:600;color:var(--hdt-muted);display:block;",
		"letter-spacing:.4px;text-transform:uppercase;margin-top:2px;}",
		".hdt-since{font-size:13px;color:var(--hdt-muted);text-align:center;}",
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
		"@media (max-width:1300px){.hdt-grid{grid-template-columns:repeat(3,minmax(0,1fr));}}",
		"@media (max-width:1000px){.hdt-grid{grid-template-columns:repeat(2,minmax(0,1fr));}}",
		"@media (max-width:640px){.hdt-grid{grid-template-columns:1fr}}",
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

	function readStoredFloor() {
		try {
			return window.localStorage.getItem(FLOOR_STORAGE_KEY) || "";
		} catch (e) {
			return "";
		}
	}

	function storeFloor(value) {
		try {
			if (value) {
				window.localStorage.setItem(FLOOR_STORAGE_KEY, value);
			} else {
				window.localStorage.removeItem(FLOOR_STORAGE_KEY);
			}
		} catch (e) {
			// private mode / storage disabled: the in-memory selection still works
		}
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
			metaRow("Bölüm", escapeHtml(row.plant_floor)) +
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
			idleRows: [],
			prodRows: [],
			counts: {},
			filteredCounts: {},
			activeTab: "down",
			plantFloor: readStoredFloor(),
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
				'<div class="hdt-chips">' +
				'<span class="hdt-chip hdt-chip-prod"><b class="hdt-prod-count">-</b> üretimde</span>' +
				'<span class="hdt-chip hdt-chip-idle"><b class="hdt-idle-count">-</b> boşta</span>' +
				"</div>" +
				'<div class="hdt-filter">' +
				'<label for="hdt-plant-floor">Bölüm</label>' +
				'<select id="hdt-plant-floor" class="hdt-select hdt-plant-floor" title="Plant Floor">' +
				'<option value="">Tümü</option>' +
				"</select>" +
				"</div>" +
				'<div class="hdt-spacer"></div>' +
				'<div class="hdt-updated">Son güncelleme<br><span class="hdt-upd-time">-</span></div>' +
				'<div class="hdt-clock">' +
				clockString(new Date()) +
				"</div>" +
				fullscreenButtonHtml() +
				"</div>" +
				'<div class="hdt-error hdt-hidden"></div>' +
				'<div class="hdt-tabs">' +
				'<button type="button" class="hdt-tab is-active" data-tab="down">' +
				"Duruşta <span class=\"hdt-tab-count hdt-down-tab-count\">0</span></button>" +
				'<button type="button" class="hdt-tab" data-tab="production">' +
				"Üretimde <span class=\"hdt-tab-count hdt-prod-tab-count\">0</span></button>" +
				'<button type="button" class="hdt-tab" data-tab="idle">' +
				"Boşta <span class=\"hdt-tab-count hdt-idle-tab-count\">0</span></button>" +
				"</div>" +
				'<div class="hdt-grid"></div>' +
				'<div class="hdt-prod-wrap hdt-hidden"></div>' +
				'<div class="hdt-idle-wrap hdt-hidden"></div>' +
				'<div class="hdt-empty hdt-hidden">' +
				'<div class="hdt-ok">&#10003;</div>' +
				"<h3>Şu anda duran iş istasyonu yok</h3>" +
				"<div>Tüm istasyonlar çalışıyor.</div>" +
				"</div>"
			);
		}

		el.innerHTML = shellHtml();

		var $grid = el.querySelector(".hdt-grid");
		var $idleWrap = el.querySelector(".hdt-idle-wrap");
		var $prodWrap = el.querySelector(".hdt-prod-wrap");
		var $empty = el.querySelector(".hdt-empty");
		var $error = el.querySelector(".hdt-error");
		var $count = el.querySelector(".hdt-count");
		var $prodCount = el.querySelector(".hdt-prod-count");
		var $idleCount = el.querySelector(".hdt-idle-count");
		var $downTabCount = el.querySelector(".hdt-down-tab-count");
		var $idleTabCount = el.querySelector(".hdt-idle-tab-count");
		var $prodTabCount = el.querySelector(".hdt-prod-tab-count");
		var $tabs = el.querySelectorAll(".hdt-tab");
		var $clock = el.querySelector(".hdt-clock");
		var $updated = el.querySelector(".hdt-upd-time");
		var $fs = el.querySelector(".hdt-fs");
		var $plantFloor = el.querySelector(".hdt-plant-floor");

		for (var t = 0; t < $tabs.length; t++) {
			$tabs[t].addEventListener("click", function () {
				self.activeTab = this.getAttribute("data-tab");
				for (var i = 0; i < $tabs.length; i++) {
					$tabs[i].classList.toggle("is-active", $tabs[i] === this);
				}
				if (self.activeTab === "idle") {
					fetchIdle();
				}
				if (self.activeTab === "production") {
					fetchProduction();
				}
				render();
			});
		}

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

		if ($plantFloor) {
			$plantFloor.value = self.plantFloor;
			$plantFloor.addEventListener("change", function () {
				self.plantFloor = this.value || "";
				storeFloor(self.plantFloor);
				// Drop rows from the previous section so the board never shows a
				// stale floor while the filtered requests are in flight.
				self.rows = [];
				self.idleRows = [];
				self.prodRows = [];
				self.filteredCounts = {};
				setError("");
				render();
				fetchData();
			});
		}

		function apiUrl(base) {
			var query = "_=" + Date.now();
			if (self.plantFloor) {
				query += "&plant_floor=" + encodeURIComponent(self.plantFloor);
			}
			return base + "?" + query;
		}

		function matchesFloor(row) {
			return !self.plantFloor || (row && row.plant_floor === self.plantFloor);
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

		function emptyHtml(tab) {
			if (tab === "idle") {
				return (
					'<div class="hdt-ok">&#10003;</div>' +
					"<h3>Boşta iş istasyonu yok</h3>" +
					"<div>Tüm istasyonlar üretimde veya duruşta.</div>"
				);
			}
			if (tab === "production") {
				return (
					'<div class="hdt-ok">&#10003;</div>' +
					"<h3>Şu anda üretimde iş istasyonu yok</h3>" +
					"<div>Tüm istasyonlar duruşta veya boşta.</div>"
				);
			}
			return (
				'<div class="hdt-ok">&#10003;</div>' +
				"<h3>Şu anda duran iş istasyonu yok</h3>" +
				"<div>Tüm istasyonlar çalışıyor.</div>"
			);
		}

		function idleRowHtml(row) {
			var idle = row.idle_seconds != null ? formatDuration(row.idle_seconds) : "-";
			return (
				"<tr>" +
				'<td><span class="hdt-idle-name">' +
				escapeHtml(row.workstation_name || row.workstation) +
				"</span></td>" +
				"<td>" +
				escapeHtml(row.plant_floor || "-") +
				"</td>" +
				"<td>" +
				escapeHtml(row.last_job_card || "-") +
				"</td>" +
				"<td>" +
				escapeHtml(row.item || "-") +
				"</td>" +
				"<td>" +
				escapeHtml(row.operator_name || row.operator || "-") +
				"</td>" +
				"<td>" +
				escapeHtml(row.last_activity_display || "-") +
				"</td>" +
				'<td><span class="hdt-idle-duration" data-base="' +
				Number(row.idle_seconds || 0) +
				'">' +
				idle +
				"</span></td>" +
				"</tr>"
			);
		}

		function idleTableHtml(rows) {
			var head =
				"<thead><tr>" +
				"<th>İş İstasyonu</th><th>Bölüm</th><th>Son İş Emri</th>" +
				"<th>Ürün</th><th>Operatör</th><th>Son Aktivite</th><th>Boşta</th>" +
				"</tr></thead>";
			return (
				'<table class="hdt-idle-table">' +
				head +
				"<tbody>" +
				rows.map(idleRowHtml).join("") +
				"</tbody></table>"
			);
		}

		function productionRowHtml(row) {
			var duration = formatDuration(row.elapsed_seconds || 0);
			var qty = (row.completed_qty || 0) + " / " + (row.for_quantity || 0);
			var wsSub = row.plant_floor
				? '<span class="hdt-sub">' + escapeHtml(row.plant_floor) + "</span>"
				: "";
			var woSub = row.sales_order
				? '<span class="hdt-sub">' + escapeHtml(row.sales_order) + "</span>"
				: "";
			var itemSub = row.project
				? '<span class="hdt-sub">' + escapeHtml(row.project) + "</span>"
				: "";

			return (
				"<tr>" +
				'<td><span class="hdt-prod-name">' +
				escapeHtml(row.workstation_name || row.workstation) +
				"</span>" +
				wsSub +
				"</td>" +
				"<td>" +
				escapeHtml(row.operator || "-") +
				"</td>" +
				"<td>" +
				escapeHtml(row.job_card || "-") +
				"</td>" +
				"<td>" +
				escapeHtml(row.work_order || "-") +
				woSub +
				"</td>" +
				"<td>" +
				escapeHtml(row.item || "-") +
				itemSub +
				"</td>" +
				"<td>" +
				escapeHtml(row.operation || "-") +
				"</td>" +
				"<td>" +
				escapeHtml(row.from_time_display || "-") +
				"</td>" +
				'<td><span class="hdt-prod-duration" data-base="' +
				Number(row.elapsed_seconds || 0) +
				'">' +
				duration +
				"</span></td>" +
				"<td>" +
				escapeHtml(qty) +
				"</td>" +
				"</tr>"
			);
		}

		function productionTableHtml(rows) {
			var head =
				"<thead><tr>" +
				"<th>İş İstasyonu</th><th>Operatör</th><th>İş Emri</th>" +
				"<th>Üretim Emri</th><th>Ürün</th><th>Operasyon</th>" +
				"<th>Başlangıç</th><th>Süre</th><th>Miktar</th>" +
				"</tr></thead>";
			return (
				'<table class="hdt-prod-table">' +
				head +
				"<tbody>" +
				rows.map(productionRowHtml).join("") +
				"</tbody></table>"
			);
		}

		function render() {
			var rows = self.rows || [];
			var idleRows = self.idleRows || [];
			var prodRows = self.prodRows || [];
			// Top bar: totals for all workstations (independent of the filter).
			$count.textContent =
				self.counts && self.counts.Down != null ? self.counts.Down : rows.length;
			// Tabs: counts for the selected Plant Floor only.
			if ($downTabCount) $downTabCount.textContent = rows.length;
			if ($idleTabCount) {
				$idleTabCount.textContent = idleRows.length || self.filteredCounts.Idle || 0;
			}
			if ($prodTabCount) {
				$prodTabCount.textContent = prodRows.length || self.filteredCounts.Production || 0;
			}

			if (self.activeTab === "production") {
				$grid.classList.add("hdt-hidden");
				$grid.innerHTML = "";
				$idleWrap.classList.add("hdt-hidden");
				if (!prodRows.length) {
					$prodWrap.classList.add("hdt-hidden");
					$empty.innerHTML = emptyHtml("production");
					$empty.classList.remove("hdt-hidden");
					return;
				}
				$prodWrap.classList.remove("hdt-hidden");
				$prodWrap.innerHTML = productionTableHtml(prodRows);
				$empty.classList.add("hdt-hidden");
				return;
			}

			if (self.activeTab === "idle") {
				$grid.classList.add("hdt-hidden");
				$grid.innerHTML = "";
				$prodWrap.classList.add("hdt-hidden");
				if (!idleRows.length) {
					$idleWrap.classList.add("hdt-hidden");
					$empty.innerHTML = emptyHtml("idle");
					$empty.classList.remove("hdt-hidden");
					return;
				}
				$idleWrap.classList.remove("hdt-hidden");
				$idleWrap.innerHTML = idleTableHtml(idleRows);
				$empty.classList.add("hdt-hidden");
				return;
			}

			$idleWrap.classList.add("hdt-hidden");
			$prodWrap.classList.add("hdt-hidden");
			if (!rows.length) {
				$grid.innerHTML = "";
				$grid.classList.add("hdt-hidden");
				$empty.innerHTML = emptyHtml("down");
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
			var idleTimers = $idleWrap.querySelectorAll(".hdt-idle-duration");
			for (var j = 0; j < idleTimers.length; j++) {
				var idleBase = Number(idleTimers[j].getAttribute("data-base") || 0);
				idleTimers[j].textContent = formatDuration(idleBase + drift);
			}
			var prodTimers = $prodWrap.querySelectorAll(".hdt-prod-duration");
			for (var k = 0; k < prodTimers.length; k++) {
				var prodBase = Number(prodTimers[k].getAttribute("data-base") || 0);
				prodTimers[k].textContent = formatDuration(prodBase + drift);
			}
			if ($clock) $clock.textContent = clockString(new Date());
		}

		function setData(rows) {
			self.rows = (Array.isArray(rows) ? rows : []).filter(matchesFloor);
			self.fetchedAt = Date.now();
			render();
			var now = new Date();
			$updated.textContent = clockString(now);
		}

		function setTotalCounts(counts) {
			counts = counts || {};
			self.counts = counts;
			if ($count) {
				$count.textContent = counts.Down != null ? counts.Down : 0;
			}
			if ($prodCount) $prodCount.textContent = counts.Production || 0;
			if ($idleCount) $idleCount.textContent = counts.Idle || 0;
		}

		function setFilteredCounts(counts) {
			self.filteredCounts = counts || {};
			render();
		}

		function renderPlantFloorOptions(floors) {
			if (!$plantFloor) return;
			if (self.plantFloor && floors.indexOf(self.plantFloor) === -1) {
				// The selected section no longer exists (or was cleared).
				self.plantFloor = "";
				storeFloor("");
				fetchData();
			}
			var html = '<option value="">Tümü</option>';
			for (var i = 0; i < floors.length; i++) {
				var floor = floors[i];
				html +=
					'<option value="' +
					escapeHtml(floor) +
					'">' +
					escapeHtml(floor) +
					"</option>";
			}
			$plantFloor.innerHTML = html;
			$plantFloor.value = self.plantFloor;
		}

		function fetchPlantFloors() {
			return fetch(PLANT_FLOORS_API + "?_=" + Date.now(), {
				headers: { Accept: "application/json" },
				credentials: "same-origin",
			})
				.then(function (res) {
					if (!res.ok) throw new Error("HTTP " + res.status);
					return res.json();
				})
				.then(function (data) {
					renderPlantFloorOptions(
						Array.isArray(data && data.message) ? data.message : []
					);
				})
				.catch(function () {
					// The filter is optional; the unfiltered board still works.
				});
		}

		function fetchCountsFor(floor) {
			var url = COUNTS_API + "?_=" + Date.now();
			if (floor) url += "&plant_floor=" + encodeURIComponent(floor);
			return fetch(url, {
				headers: { Accept: "application/json" },
				credentials: "same-origin",
			})
				.then(function (res) {
					if (!res.ok) throw new Error("HTTP " + res.status);
					return res.json();
				})
				.then(function (data) {
					return (data && data.message) || {};
				});
		}

		function fetchCounts() {
			var floor = self.plantFloor;

			// Header totals always cover every workstation, regardless of the
			// selected Plant Floor.
			fetchCountsFor("")
				.then(function (counts) {
					setTotalCounts(counts);
					if (!floor && floor === self.plantFloor) {
						setFilteredCounts(counts);
					}
				})
				.catch(function () {
					// the downtime list is the important part; keep it working
				});

			// Tab counters are filtered.
			if (floor) {
				fetchCountsFor(floor)
					.then(function (counts) {
						if (floor !== self.plantFloor) return;
						setFilteredCounts(counts);
					})
					.catch(function () {});
			}
		}

		function fetchIdle() {
			var floor = self.plantFloor;
			return fetch(apiUrl(IDLE_API), {
				headers: { Accept: "application/json" },
				credentials: "same-origin",
			})
				.then(function (res) {
					if (!res.ok) throw new Error("HTTP " + res.status);
					return res.json();
				})
				.then(function (data) {
					if (floor !== self.plantFloor) return;
					self.idleRows = (Array.isArray(data && data.message) ? data.message : []).filter(matchesFloor);
					render();
				})
				.catch(function (err) {
					if (self.activeTab === "idle") {
						setError("Boşta listesi alınamadı (" + err.message + ").");
					}
				});
		}

		function fetchProduction() {
			var floor = self.plantFloor;
			return fetch(apiUrl(PROD_API), {
				headers: { Accept: "application/json" },
				credentials: "same-origin",
			})
				.then(function (res) {
					if (!res.ok) throw new Error("HTTP " + res.status);
					return res.json();
				})
				.then(function (data) {
					if (floor !== self.plantFloor) return;
					self.prodRows = (Array.isArray(data && data.message) ? data.message : []).filter(matchesFloor);
					render();
				})
				.catch(function (err) {
					if (self.activeTab === "production") {
						setError("Üretim listesi alınamadı (" + err.message + ").");
					}
				});
		}

		function fetchData() {
			var floor = self.plantFloor;
			fetchCounts();
			if (self.activeTab === "idle") fetchIdle();
			if (self.activeTab === "production") fetchProduction();
			return fetch(apiUrl(API), {
				headers: { Accept: "application/json" },
				credentials: "same-origin",
			})
				.then(function (res) {
					if (!res.ok) throw new Error("HTTP " + res.status);
					return res.json();
				})
				.then(function (data) {
					if (floor !== self.plantFloor) return;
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
		fetchPlantFloors();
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
