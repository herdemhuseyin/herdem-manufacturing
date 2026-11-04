// Satınalma Siparişi formu: taslak siparişi onaycıya WhatsApp ile gönder.
// Meta hesabı gerektirmez; wa.me bağlantısı açar, gönderimi kullanıcı yapar.
frappe.ui.form.on("Purchase Order", {
	refresh(frm) {
		// Onaysız sipariş dışarı gönderilemez: kullanıcıya net mesaj göster.
		if (
			!frm.is_new() &&
			!(frm.doc.docstatus === 1 && frm.doc.workflow_state === "Onaylandı")
		) {
			frm.email_doc = () => {
				frappe.msgprint({
					title: __("Gönderilemez"),
					indicator: "red",
					message: __(
						"Onaylanmamış satınalma siparişi tedarikçiye gönderilemez. " +
							"Sipariş önce mustafa@erbend.com tarafından onaylanmalıdır."
					),
				});
			};
		}

		if (!frm.doc.name || frm.is_new()) return;
		if (frm.doc.docstatus !== 0) return;

		frm.add_custom_button(__("WhatsApp ile Gönder"), () => {
			frappe.call({
				method: "herdem_manufacturing.api.get_po_whatsapp_link",
				args: { po_name: frm.doc.name },
				freeze: true,
				freeze_message: __("WhatsApp bağlantısı hazırlanıyor..."),
				callback: (r) => {
					if (!r.message) return;
					window.open(r.message.url, "_blank");
					frappe.show_alert({
						message: __("{0} numarasına WhatsApp mesajı hazırlandı.", [
							r.message.number,
						]),
						indicator: "green",
					});
					// Activity'ye düşen kaydı hemen göster.
					setTimeout(() => {
						if (frm.timeline) frm.timeline.refresh();
						// Kaydedilmemiş değişiklik yoksa belgeyi tazele:
						// zaman çizelgesi yeni Activity kaydını böyle kesin gösterir.
						if (!frm.is_dirty()) frm.reload_doc();
					}, 900);
				},
			});
		});
	},
});
