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
				on_select: (approver) => {
					frappe.call({
						method: "herdem_manufacturing.api.get_pending_po_whatsapp_link",
						args: { to_user: approver.user },
						freeze: true,
						freeze_message: __("WhatsApp bağlantısı hazırlanıyor..."),
						callback: (r) => {
							if (!r.message) return;
							if (!r.message.count) {
								frappe.msgprint(__("Onay bekleyen sipariş yok."));
								return;
							}
							window.open(r.message.url, "_blank");
						},
					});
				},
			});
		});
	};
})();
