// Satınalma Siparişi formu:
//  - Taslak siparişi onaycıya WhatsApp ile gönder.
//  - Onaylanmış siparişte "Ürünleri Güncelle"yi gösterme.
//  - Onaylanmış siparişi tek adımda revize et (eski iptal + bağlantılı yeni taslak).
//  - Taslak/Red Edildi/İptal Edildi siparişte yazdırma kapalı (sunucu da engelliyor).
// Meta hesabı gerektirmez; wa.me bağlantısı açar, gönderimi kullanıcı yapar.

// Yalnızca açık ve onaylı siparişler yazdırılabilir/e-postalanabilir.
// Sunucudaki `purchase_order.is_open_approved` ile aynı kural.
const PO_CLOSED_STATUSES = ["Closed", "Cancelled"];
const PO_CLOSED_STATES = ["İptal Edildi", "Kapatıldı"];

function hd_po_open_approved(doc) {
	if (!doc) return false;
	return (
		doc.docstatus === 1 &&
		doc.workflow_state === "Onaylandı" &&
		!PO_CLOSED_STATUSES.includes(doc.status) &&
		!PO_CLOSED_STATES.includes(doc.workflow_state)
	);
}

function hd_po_print_blocked(doc) {
	return !hd_po_open_approved(doc);
}

function hd_po_email_blocked_reason(doc) {
	if (!doc) return null;

	if (doc.docstatus === 2 || doc.status === "Cancelled" || doc.workflow_state === "İptal Edildi") {
		return __("İptal edilmiş bir satınalma siparişi gönderilemez.");
	}
	if (doc.status === "Closed" || doc.workflow_state === "Kapatıldı") {
		return __("Kapatılmış bir satınalma siparişi gönderilemez.");
	}
	if (doc.workflow_state === "Red Edildi") {
		return __("Reddedilmiş bir satınalma siparişi gönderilemez.");
	}
	if (doc.workflow_state === "Taslak") {
		return __("Taslak sipariş gönderilemez. Önce 'Onaya Gönder' işlemini kullanın.");
	}
	if (doc.workflow_state === "Onay Bekliyor") {
		return __("Onay bekleyen satınalma siparişi gönderilemez. Sipariş önce onaylanmalıdır.");
	}
	if (!hd_po_open_approved(doc)) {
		return __(
			"Onaylanmamış satınalma siparişi tedarikçiye gönderilemez. " +
				"Sipariş önce Satınalma Onay Yetkilisi rolündeki bir kullanıcı tarafından onaylanmalıdır."
		);
	}
	return null;
}

function hd_po_print_blocked_reason(doc) {
	if (!doc) return null;

	if (doc.docstatus === 2 || doc.status === "Cancelled" || doc.workflow_state === "İptal Edildi") {
		return __("{0} durumundaki satınalma siparişi yazdırılamaz.", [__("İptal Edildi")]);
	}
	if (doc.status === "Closed" || doc.workflow_state === "Kapatıldı") {
		return __("{0} durumundaki satınalma siparişi yazdırılamaz.", [__("Kapatıldı")]);
	}
	if (doc.workflow_state === "Red Edildi") {
		return __("{0} durumundaki satınalma siparişi yazdırılamaz.", [__("Red Edildi")]);
	}
	if (doc.workflow_state === "Taslak") {
		return __(
			"{0} durumundaki satınalma siparişi yazdırılamaz. Önce 'Onaya Gönder' işlemini kullanın.",
			[__("Taslak")]
		);
	}
	if (doc.workflow_state === "Onay Bekliyor") {
		return __(
			"{0} durumundaki satınalma siparişi yazdırılamaz. Sipariş önce onaylanmalıdır.",
			[__("Onay Bekliyor")]
		);
	}
	return __("Onaylanmamış satınalma siparişi yazdırılamaz. Sipariş önce onaylanmalıdır.");
}

// Yazdırma düğmeleri (araç çubuğu, kenar çubuğu, menü) bu fonksiyona bakar.
if (!frappe.model.__hd_po_can_print_wrapped) {
	const _can_print_doc = frappe.model.can_print_doc;
	frappe.model.can_print_doc = function (frm) {
		if (frm && frm.doc && frm.doc.doctype === "Purchase Order" && hd_po_print_blocked(frm.doc)) {
			return false;
		}
		return _can_print_doc.apply(this, arguments);
	};
	frappe.model.__hd_po_can_print_wrapped = true;
}

frappe.ui.form.on("Purchase Order", {
	refresh(frm) {
		// Onaysız/iptal/kapalı sipariş dışarı gönderilemez: kullanıcıya net mesaj göster.
		const emailBlockedReason = hd_po_email_blocked_reason(frm.doc);
		if (!frm.is_new() && emailBlockedReason) {
			frm.email_doc = () => {
				frappe.msgprint({
					title: __("Gönderilemez"),
					indicator: "red",
					message: emailBlockedReason,
				});
			};
		}

		if (!frm.doc.name || frm.is_new()) return;

		// Ctrl+P ve diğer yollar için: yalnızca açık ve onaylı sipariş yazdırılabilir.
		if (hd_po_print_blocked(frm.doc)) {
			frm.print_doc = () => {
				frappe.msgprint({
					title: __("Yazdırılamaz"),
					indicator: "red",
					message: hd_po_print_blocked_reason(frm.doc),
				});
			};
		}

		// Onaylanmış siparişte ürün güncelleme kapalı (sunucu da engelliyor).
		if (frm.doc.docstatus === 1 && frm.doc.workflow_state === "Onaylandı") {
			["Update Items", "Ürünleri Güncelle"].forEach((label) => {
				frm.remove_custom_button(label);
			});
		}

		render_revision_info(frm);

		if (frm.doc.docstatus === 1 && frm.doc.workflow_state === "Onaylandı") {
			add_revision_button(frm);
			return;
		}

		if (frm.doc.docstatus !== 0) return;

		// "Taslak" artık gerçekten hazırlanıyor demek; onaya gönderme ayrı bir
		// adım. İş akışı menüsünde görünse de kolay bulunsun diye birincil
		// düğme olarak da eklenir (sunucu tarafı geçiş kontrolü aynen geçerli).
		if (frm.doc.workflow_state === "Taslak" && (frm.doc.items || []).length) {
			frm.add_custom_button(__("Onaya Gönder"), () => {
				frappe.confirm(
					__(
						"{0} numaralı sipariş onaya gönderilecek. Onay bekleyen siparişte değişiklik yapılamaz; düzeltme gerekirse 'Geri Çek' ile taslağa döndürebilirsiniz.",
						[`<b>${frappe.utils.escape_html(frm.doc.name)}</b>`]
					),
					() => {
						frappe.dom.freeze(__("Onaya gönderiliyor..."));
						frappe
							.xcall("frappe.model.workflow.apply_workflow", {
								doc: frm.doc,
								action: "Onaya Gönder",
							})
							.then((doc) => {
								frappe.model.sync(doc);
								frm.refresh();
							})
							.finally(() => frappe.dom.unfreeze());
					}
				);
			}).addClass("btn-primary");
		}

		if (frm.doc.workflow_state === "Onay Bekliyor") {
			frm.set_intro(
				__(
					"Bu sipariş onay bekliyor. Satınalma Onay Yetkilisi onaylayana kadar değişiklik yapılamaz; düzeltme için 'Geri Çek' işlemini kullanın."
				),
				"orange"
			);
		} else if (frm.doc.workflow_state === "Taslak") {
			frm.set_intro(
				__(
					"Bu sipariş taslak. Hazır olduğunda 'Onaya Gönder' ile onaycıya iletin; onaylanmadan tedarikçiye gönderilemez."
				),
				"blue"
			);
		}

		// WhatsApp onay isteği yalnızca gerçekten onay kuyruğundaki sipariş için
		// anlamlı: onaycının listesi `Onay Bekliyor` durumunu okur. Taslak bir
		// sipariş için gönderilirse onaycı listede bulamaz (önce Onaya Gönder).
		if (frm.doc.workflow_state === "Onay Bekliyor") {
			frm.add_custom_button(__("WhatsApp ile Gönder"), () => {
				hd_po_pick_approver({
					title: __("Onay İsteği Gönder"),
					on_confirm: (selected, ctx) => {
						frappe.call({
							method: "herdem_manufacturing.api.get_po_whatsapp_links",
							args: {
								po_name: frm.doc.name,
								to_users: selected.map((a) => a.user),
							},
							freeze: true,
							freeze_message: __("WhatsApp bağlantısı hazırlanıyor..."),
							callback: (r) => {
								ctx.done((r.message && r.message.links) || []);
							},
							error: () => {
								ctx.done([]);
								frappe.msgprint({
									title: __("Gönderilemedi"),
									indicator: "red",
									message: __(
										"WhatsApp bağlantısı oluşturulamadı. Hata kaydını kontrol edin."
									),
								});
							},
						});
					},
					on_sent: () => {
						// Activity'ye düşen kayıtları hemen göster.
						setTimeout(() => {
							if (frm.timeline) frm.timeline.refresh();
							// Kaydedilmemiş değişiklik yoksa belgeyi tazele:
							// zaman çizelgesi yeni Activity kaydını böyle kesin gösterir.
							if (!frm.is_dirty()) frm.reload_doc();
						}, 900);
					},
				});
			});
		}
	},

});

function add_revision_button(frm) {
	// `create` istemcide kayıtlı belgeler için hesaplanmaz (yalnızca sunucuda
	// doctype seviyesinde vardır); bu yüzden yalnızca iptal yetkisine bakılır.
	if (!frm.perm[0] || !frm.perm[0].cancel) return;

	// Teslimat/fatura/avans başlamış siparişler revize edilemez (sunucu da
	// aynı kontrolü yapar). Butonu boş yere göstermeyelim.
	if (
		flt(frm.doc.per_received) > 0 ||
		flt(frm.doc.per_billed) > 0 ||
		flt(frm.doc.advance_paid) > 0
	) {
		return;
	}

	frm.add_custom_button(__("Revize Sipariş"), () => {
		const dialog = new frappe.ui.Dialog({
			title: __("Siparişi Revize Et"),
			fields: [
				{
					fieldtype: "HTML",
					fieldname: "info",
					options: `<div class="text-muted">
						<p>${__(
							"{0} numaralı sipariş iptal edilecek ve bilgileri kopyalanarak bağlantılı yeni bir taslak oluşturulacak.",
							[`<b>${frappe.utils.escape_html(frm.doc.name)}</b>`]
						)}</p>
						<p>${__(
							"Yeni sipariş, Satınalma Onay Yetkilisi rolündeki bir kullanıcının onayından geçmeden tedarikçiye gönderilemez."
						)}</p>
					</div>`,
				},
				{
					fieldname: "reason",
					fieldtype: "Small Text",
					label: __("Revizyon Gerekçesi"),
					reqd: 1,
					description: __(
						"Örn. tedarikçi fiyat/termin değişikliği, yanlış ürün veya miktar."
					),
				},
			],
			primary_action_label: __("İptal Et ve Yeni Sipariş Oluştur"),
			primary_action(values) {
				dialog.hide();
				frappe.call({
					method: "herdem_manufacturing.overrides.purchase_order.create_revision",
					args: { po_name: frm.doc.name, reason: values.reason },
					freeze: true,
					freeze_message: __("Eski sipariş iptal ediliyor, yeni sipariş hazırlanıyor..."),
					callback: (r) => {
						if (!r.message) return;
						frappe.show_alert({
							message: __("Yeni sipariş oluşturuldu: {0}", [r.message.name]),
							indicator: "green",
						});
						frappe.set_route("Form", "Purchase Order", r.message.name);
					},
				});
			},
		});
		dialog.show();
	});
}

function render_revision_info(frm) {
	const onload = frm.doc.__onload || {};

	// Yeni sipariş: iptal edilen kaynak siparişin bilgileri ve fark özeti.
	const info = onload.revision_info;
	if (info) {
		let html =
			`<b>${__("Revizyon")}:</b> ` +
			__(
				"Bu sipariş, iptal edilen {0} numaralı siparişin yerine oluşturuldu.",
				[
					`<a href="/app/purchase-order/${encodeURIComponent(info.source)}" target="_blank">${frappe.utils.escape_html(
						info.source
					)}</a>`,
				]
			);
		if (info.reason) {
			html += `<br><b>${__("Gerekçe")}:</b> ${frappe.utils.escape_html(info.reason)}`;
		}
		if (info.changes && info.changes.length) {
			const changes = info.changes
				.slice(0, 10)
				.map((change) => `<li>${frappe.utils.escape_html(change)}</li>`)
				.join("");
			html += `<br><b>${__("Değişiklikler")}:</b><ul class="mb-0">${changes}</ul>`;
		}
		frm.set_intro(html, "orange");
		return;
	}

	// İptal edilmiş eski sipariş: yerine oluşturulan yeni sipariş bağlantısı.
	const target = onload.revision_target;
	if (target && target.name) {
		frm.set_intro(
			__("Bu sipariş revize edildi → {0}", [
				`<a href="/app/purchase-order/${encodeURIComponent(target.name)}" target="_blank">${frappe.utils.escape_html(
					target.name
				)}</a>`,
			]),
			"blue"
		);
	}
}
