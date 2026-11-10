// Satınalma siparişi onay isteği:
//  - `Satınalma Onay Yetkilisi` rolündeki kullanıcıları kutucuklu liste olarak gösterir.
//  - İşaretlenen her yetkiliye ayrı WhatsApp mesajı hazırlar.
//  - Tarayıcı açılır pencere engeline takılmamak için sekmeler tıklama anında
//    (kullanıcı hareketi varken) açılır, adresleri sunucudan gelince doldurulur.
//  - Yine de engellenirse bağlantılar bir sonuç penceresinde listelenir.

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
						"Satınalma Onay Yetkilisi rolünde etkin kullanıcı yok. " +
							"Kullanıcıya rol atayın."
					),
				});
				return;
			}

			if (!approvers.some((a) => a.has_mobile)) {
				frappe.msgprint({
					title: __("Telefon Tanımlı Değil"),
					indicator: "red",
					message: __(
						"Satınalma Onay Yetkilisi rolündeki kullanıcıların cep telefonu tanımlı değil. " +
							"Kullanıcı kaydına cep telefonu ekleyin."
					),
				});
				return;
			}

			// Alıcı seçimi: her yetkili için bir onay kutusu. Cep telefonu
			// tanımlı olmayanlar listede görünür ama seçilemez.
			const fields = approvers.map((a, idx) => ({
				fieldname: `approver_${idx}`,
				fieldtype: "Check",
				label: a.has_mobile
					? `${a.full_name} (${a.user}) — +${a.wa_number}`
					: `${a.full_name} (${a.user}) — ${__("cep telefonu tanımlı değil")}`,
				default: a.has_mobile ? 1 : 0,
				read_only: !a.has_mobile,
			}));

			const dialog = new frappe.ui.Dialog({
				title: opts.title || __("Onay İsteği Gönder"),
				fields,
				primary_action_label: __("WhatsApp ile Gönder"),
				primary_action(values) {
					const selected = approvers.filter(
						(a, idx) => a.has_mobile && values[`approver_${idx}`]
					);

					if (!selected.length) {
						frappe.msgprint(__("En az bir onay yetkilisi seçin."));
						return;
					}

					// Açılır pencereleri tıklama anında aç (tarayıcı engellemesin).
					const windows = selected.map(() => {
						try {
							return window.open("", "_blank");
						} catch (e) {
							return null;
						}
					});

					dialog.hide();

					opts.on_confirm(selected, {
						windows,
						done(links) {
							hd_po_open_whatsapp_links(links, windows, opts);
						},
					});
				},
			});
			dialog.show();
		},
		error: () => {
			frappe.msgprint({
				title: __("Hata"),
				indicator: "red",
				message: __("Onay yetkilisi listesi alınamadı. Lütfen tekrar deneyin."),
			});
		},
	});
};

// Sunucudan gelen bağlantıları önceden açılmış sekmelere yerleştirir,
// engellenen/boş kalanlar için tıklanabilir bir liste gösterir.
window.hd_po_open_whatsapp_links = function (links, windows, opts) {
	const opened = [];
	const blocked = [];

	links.forEach((link, idx) => {
		const win = windows && windows[idx];
		if (win && !win.closed) {
			try {
				win.location.href = link.url;
				opened.push(link);
				return;
			} catch (e) {
				// aşağıda engellenenlere düşer
			}
		}
		blocked.push(link);
	});

	// Seçilenden fazla açılmış boş sekme varsa kapat.
	if (windows) {
		for (let i = links.length; i < windows.length; i++) {
			try {
				windows[i] && windows[i].close();
			} catch (e) {
				/* yoksay */
			}
		}
	}

	if (opened.length) {
		frappe.show_alert({
			message: __("{0} yetkili için WhatsApp mesajı hazırlandı.", [opened.length]),
			indicator: "green",
		});
	}

	if (blocked.length) {
		hd_po_show_link_dialog(blocked, opts);
	}

	// Aktivite/zaman çizelgesi kayıtlarını tazele.
	if (opts && opts.on_sent) opts.on_sent();
};

window.hd_po_show_link_dialog = function (links, opts) {
	const rows = links
		.map(
			(l) => `
			<tr>
				<td><b>${frappe.utils.escape_html(l.full_name)}</b><br>
					<span class="text-muted small">${frappe.utils.escape_html(l.user)} — +${frappe.utils.escape_html(
						l.number
					)}</span></td>
				<td class="text-right">
					<a class="btn btn-xs btn-primary" target="_blank" rel="noopener"
						href="${frappe.utils.escape_html(l.url)}">${__("WhatsApp'ı Aç")}</a>
				</td>
			</tr>`
		)
		.join("");

	const dialog = new frappe.ui.Dialog({
		title: opts && opts.title ? opts.title : __("WhatsApp Bağlantıları"),
		size: "large",
		fields: [
			{
				fieldtype: "HTML",
				fieldname: "links_html",
				options: `
					<p class="text-muted">${__(
						"Tarayıcı açılır pencereyi engelledi. Mesajı göndermek için aşağıdaki bağlantılara tıklayın."
					)}</p>
					<table class="table table-sm">${rows}</table>`,
			},
		],
		primary_action_label: __("Kapat"),
		primary_action() {
			dialog.hide();
		},
	});
	dialog.show();
};
