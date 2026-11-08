"""Onaysız satınalma siparişi dışarı gönderilemez.

Kural: Purchase Order yalnızca `Satınalma Onay Yetkilisi` rolündeki bir kullanıcı
onayladıktan sonra (docstatus 1 ve workflow_state "Onaylandı") e-posta ile
tedarikçiye/üçüncü kişiye gönderilebilir.

Frappe'de "E-posta" düğmesi `frappe.core.doctype.communication.email.make`
whitelisted metodunu çağırır. Bu metot burada sarılır: içeriden gelen otomatik
bildirimler (Notification) `_make()` fonksiyonunu doğrudan kullandığı için
etkilenmez, yalnızca kullanıcı kaynaklı gönderimler denetlenir.
"""

import frappe
from frappe import _

# Onaysız siparişi göndermeye çalışan kullanıcı kayıt altına alınır.
ALLOWED_OVERRIDE_USERS = {"Administrator"}


def _po_send_blocked_reason(name: str) -> str | None:
	if not name:
		return None

	state = frappe.db.get_value(
		"Purchase Order", name, ["docstatus", "workflow_state"], as_dict=True
	)
	if not state:
		# Belge yoksa Frappe'nin kendi hatası devreye girsin.
		return None

	if state.docstatus == 1 and state.workflow_state == "Onaylandı":
		return None

	if state.docstatus == 2:
		return _("İptal edilmiş bir satınalma siparişi gönderilemez.")

	if state.workflow_state == "Kapatıldı":
		return _("Kapatılmış bir satınalma siparişi gönderilemez.")

	return _(
		"Onaylanmamış satınalma siparişi dışarı gönderilemez. "
		"Sipariş önce {0} rolündeki bir kullanıcı tarafından onaylanmalıdır."
	).format(_("Satınalma Onay Yetkilisi"))


@frappe.whitelist()
def make(doctype=None, name=None, **kwargs):
	"""`frappe.core.doctype.communication.email.make` sarmalayıcısı."""
	from frappe.core.doctype.communication.email import make as _frappe_make

	if doctype == "Purchase Order":
		_block_if_not_sendable(name, kwargs.get("recipients"), kwargs.get("subject"))

	return _frappe_make(doctype=doctype, name=name, **kwargs)


def _block_if_not_sendable(name, recipients=None, subject=None):
	reason = _po_send_blocked_reason(name)
	if reason and frappe.session.user not in ALLOWED_OVERRIDE_USERS:
		frappe.log_error(
			title="PO gönderim ihlali",
			message=(
				f"Kullanıcı: {frappe.session.user}\n"
				f"Sipariş: {name}\n"
				f"Alıcılar: {recipients}\n"
				f"Konu: {subject}\n"
				f"Neden: {reason}"
			),
		)
		frappe.throw(reason, frappe.PermissionError)


def validate_communication(doc, method=None):
	"""İkinci katman: Communication kaydı üzerinden de denetle.

	Otomatik bildirimler (`Automated Message`) muaftır; yalnızca kullanıcı
	kaynaklı ("Communication") dışa gönderimler engellenir.
	"""
	if doc.reference_doctype != "Purchase Order" or not doc.reference_name:
		return
	if doc.get("communication_type") == "Automated Message":
		return
	# Gelen e-postalar da engellenmesin; sadece dışa gönderim.
	if doc.get("sent_or_received") != "Sent":
		return
	_block_if_not_sendable(doc.reference_name, doc.recipients or doc.get("cc"), doc.subject)
