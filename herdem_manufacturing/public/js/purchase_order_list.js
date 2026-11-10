// Satınalma Siparişi listesi: onay bekleyen siparişlerin WhatsApp özeti.
// Meta WhatsApp Business hesabı gerektirmez; hazır metni wa.me üzerinden açar.
frappe.listview_settings["Purchase Order"] =
	frappe.listview_settings["Purchase Order"] || {};

(function () {
	const settings = frappe.listview_settings["Purchase Order"];
	const original_onload = settings.onload;

	settings.onload = function (listview) {
		if (original_onload) {
			original_onload.call(this, listview);
		}

		// v16 listesinde "İşlemler" grubu görünmüyor; "..." menüsüne ekliyoruz.
		listview.page.add_menu_item(__("WhatsApp ile Gönder (Bekleyenler)"), () => {
			hd_po_pick_approver({
				title: __("Bekleyenleri Gönder"),
				on_confirm: (selected, ctx) => {
					frappe.call({
						method: "herdem_manufacturing.api.get_pending_po_whatsapp_links",
						args: { to_users: selected.map((a) => a.user) },
						freeze: true,
						freeze_message: __("WhatsApp bağlantısı hazırlanıyor..."),
						callback: (r) => {
							if (!r.message) {
								ctx.done([]);
								return;
							}
							if (!r.message.count) {
								frappe.msgprint(__("Onay bekleyen sipariş yok."));
								ctx.done([]);
								return;
							}
							ctx.done(r.message.links || []);
						},
						error: () => ctx.done([]),
					});
				},
			});
		});
	};
})();
