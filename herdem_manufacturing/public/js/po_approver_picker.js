// Satınalma siparişi onay isteği: alıcıyı `Satınalma Onay Yetkilisi`
// rolündeki kullanıcılardan seçtirir. Rolde tek yetkili varsa doğrudan onu
// kullanır; birden fazla yetkili varsa seçim dialogu açar.
window.hd_po_pick_approver = function (options) {
	const opts = options || {};

	frappe.call({
		method: "herdem_manufacturing.api.get_po_approvers",
		freeze: true,
		freeze_message: __("Onay yetkilileri alınıyor..."),
		callback: (r) => {
			const approvers = r.message || [];

			if (!approvers.length) {
				frappe.msgprint({
					title: __("Yetkili Bulunamadı"),
					indicator: "red",
					message: __(
						"Satınalma Onay Yetkilisi rolünde cep telefonu tanımlı etkin kullanıcı yok. " +
							"Kullanıcı kaydına cep telefonu ekleyin."
					),
				});
				return;
			}

			if (approvers.length === 1) {
				opts.on_select && opts.on_select(approvers[0]);
				return;
			}

			const descriptions = approvers
				.map(
					(a) =>
						`<li><b>${frappe.utils.escape_html(a.full_name)}</b> — ${frappe.utils.escape_html(
							a.user
						)} — +${frappe.utils.escape_html(a.wa_number)}</li>`
				)
				.join("");

			const dialog = new frappe.ui.Dialog({
				title: opts.title || __("Onay Yetkilisi Seç"),
				fields: [
					{
						fieldname: "approver",
						fieldtype: "Select",
						label: __("Alıcı"),
						reqd: 1,
						options: approvers.map((a) => a.user),
						default: approvers[0].user,
						description: `<ul class="mb-0">${descriptions}</ul>`,
					},
				],
				primary_action_label: __("Gönder"),
				primary_action(values) {
					dialog.hide();
					const selected = approvers.find((a) => a.user === values.approver);
					opts.on_select && opts.on_select(selected);
				},
			});
			dialog.show();
		},
	});
};
