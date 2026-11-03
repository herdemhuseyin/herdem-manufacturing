// Satınalma Siparişi listesi: onay bekleyen siparişlerin WhatsApp özeti.
// Meta WhatsApp Business hesabı gerektirmez; hazır metni wa.me üzerinden açar.
frappe.listview_settings["Purchase Order"] =
	frappe.listview_settings["Purchase Order"] || {};

frappe.listview_settings["Purchase Order"].onload = function (listview) {
	listview.page.add_action_item(__("WhatsApp ile Gönder (Bekleyenler)"), () => {
		frappe.call({
			method: "herdem_manufacturing.api.get_pending_po_whatsapp_link",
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
	});
};
