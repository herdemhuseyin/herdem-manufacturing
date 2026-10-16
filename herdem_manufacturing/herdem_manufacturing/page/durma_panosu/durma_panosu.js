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

	function loadBoard(callback) {
		if (window.herdem_downtime) {
			callback();
			return;
		}
		var existing = document.querySelector("script[data-hdt-script]");
		if (existing) {
			existing.addEventListener("load", callback);
			return;
		}
		var script = document.createElement("script");
		script.src = "/assets/herdem_manufacturing/js/downtime_dashboard.js";
		script.setAttribute("data-hdt-script", "1");
		script.onload = callback;
		document.head.appendChild(script);
	}

	loadBoard(function () {
		var $body = $(wrapper).find(".layout-main-section");
		$body.addClass("hdt-desk-host");
		handle = window.herdem_downtime.mount($body.get(0), {
			title: "Canlı Durma Panosu",
			fullscreenButton: false,
		});
	});

	frappe.pages["durma-panosu"].on_page_show = function () {
		if (handle && handle.reload) handle.reload();
	};
};
