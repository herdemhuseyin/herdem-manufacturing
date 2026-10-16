// Copyright (c) 2026, Herdem
// License: GNU General Public License v3. See license.txt
//
// Desk page "Canli Durma Panosu" (/app/durma-panosu).
//
// Renders the shared downtime board (public/js/downtime_dashboard.js) inside the
// Desk. The board itself is identical to the full-screen web page.

frappe.pages["durma-panosu"].on_page_load = function (wrapper) {
	var page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Canlı Durma Panosu"),
		single_column: true,
	});

	var handle = null;

	page.set_secondary_action(
		__("Tam Ekran Sürümü"),
		function () {
			window.open("/downtime-dashboard", "_blank", "noopener");
		},
		"es-line-arrow-up-right"
	);

	page.set_primary_action(
		__("Yenile"),
		function () {
			if (handle && handle.reload) handle.reload();
		},
		"es-line-reload"
	);

	function mountBoard() {
		var $body = $(wrapper).find(".layout-main-section");
		if (!$body.length) return;
		$body.addClass("hdt-desk-host");
		if (handle && handle.stop) handle.stop();
		handle = window.herdem_downtime.mount($body.get(0), {
			title: "Canlı Durma Panosu",
			fullscreenButton: false,
		});
	}

	// Load the shared renderer.
	//
	// The script URL is cache-busted with the site's build marker (see boot.py):
	// nginx serves /assets with a 1-year max-age, so an unversioned URL would be
	// frozen in the browser. And because the Desk is a single-page app, a copy
	// loaded before a deploy survives in memory (window.herdem_downtime) across
	// page switches. We therefore compare the version and replace a stale copy,
	// so the board is never stuck on an old look after an update.
	var loading = false;
	function loadBoard() {
		var version = (frappe.boot && frappe.boot.herdem_board_asset_version) || Date.now();
		if (window.herdem_downtime && window.__hdt_board_version === version) {
			mountBoard();
			return;
		}
		if (loading) return;
		loading = true;

		var existing = document.querySelector("script[data-hdt-script]");
		if (existing && existing.parentNode) existing.parentNode.removeChild(existing);

		var script = document.createElement("script");
		script.src = "/assets/herdem_manufacturing/js/downtime_dashboard.js?v=" + version;
		script.setAttribute("data-hdt-script", "1");
		script.onload = function () {
			loading = false;
			window.__hdt_board_version = version;
			mountBoard();
		};
		document.head.appendChild(script);
	}

	loadBoard();

	frappe.pages["durma-panosu"].on_page_show = function () {
		loadBoard();
	};
};
