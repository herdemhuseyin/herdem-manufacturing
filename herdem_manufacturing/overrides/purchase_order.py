"""Satınalma Siparişi onay kapısı.

Kural: Purchase Order yalnızca mustafa@erbend.com tarafından onaylanıp
kesinleştirilebilir (submit) veya iptal edilebilir (cancel). Administrator
acil durum istisnasıdır ve her istisna Error Log'a yazılır.

Frappe'nin workflow kontrolü, durum değişmeden yapılan doğrudan submit'i
engellemez (validate_workflow current_state == next_state olduğunda geçiş
kontrolü yapmaz). Bu yüzden workflow'a ek olarak bu sunucu tarafı kapı gerekir.
"""

import frappe
from frappe import _
from frappe.utils import now_datetime

APPROVER = "mustafa@erbend.com"
ADMIN = "Administrator"
AUTHORIZED_USERS = {APPROVER, ADMIN}

# Bu durumlara geçiş yalnızca yetkili onaycı ile yapılabilir.
PROTECTED_STATES = {"Onaylandı", "İptal Edildi"}
DRAFT_STATE = "Taslak"


def _is_authorized() -> bool:
	return frappe.session.user in AUTHORIZED_USERS


def _log_attempt(action: str, doc) -> None:
	frappe.log_error(
		title=f"PO onay ihlali: {action}",
		message=(
			f"Kullanıcı: {frappe.session.user}\n"
			f"Sipariş: {doc.name}\n"
			f"Eylem: {action}\n"
			f"Workflow durumu: {doc.get('workflow_state')}\n"
			f"docstatus: {doc.docstatus}"
		),
	)


def validate_purchase_order(doc, method=None):
	"""Yeni/amended belgeler Taslak'ta başlar; durum değişimini yetkiye bağlar."""
	# Amend edilen sipariş onaylı durumu miras almasın.
	if doc.is_new() and doc.get("workflow_state") in PROTECTED_STATES:
		doc.workflow_state = DRAFT_STATE

	if not doc.is_new():
		previous_state = frappe.db.get_value("Purchase Order", doc.name, "workflow_state")
		new_state = doc.get("workflow_state")
		if previous_state and new_state and previous_state != new_state:
			if new_state in PROTECTED_STATES and not _is_authorized():
				_log_attempt(f"durum değişikliği {previous_state} -> {new_state}", doc)
				frappe.throw(
					_(
						"Satınalma siparişini yalnızca {0} onaylayabilir veya iptal edebilir."
					).format(APPROVER),
					frappe.PermissionError,
				)

	# Onay damgası (denetim izi).
	_stamp_approval(doc)


def _stamp_approval(doc):
	if doc.docstatus == 1 and doc.get("workflow_state") == "Onaylandı":
		if not doc.get("custom_po_onaylayan"):
			doc.custom_po_onaylayan = frappe.session.user
		if not doc.get("custom_po_onay_tarihi"):
			doc.custom_po_onay_tarihi = now_datetime()


def before_submit_purchase_order(doc, method=None):
	if not _is_authorized():
		_log_attempt("submit", doc)
		frappe.throw(
			_("Satınalma siparişini yalnızca {0} onaylayabilir.").format(APPROVER),
			frappe.PermissionError,
		)

	# Yetkili kişi workflow butonu yerine doğrudan submit ederse de onay sayılır.
	if doc.get("workflow_state") == DRAFT_STATE:
		doc.workflow_state = "Onaylandı"
	_stamp_approval(doc)


def before_cancel_purchase_order(doc, method=None):
	if not _is_authorized():
		_log_attempt("cancel", doc)
		frappe.throw(
			_("Satınalma siparişini yalnızca {0} iptal edebilir.").format(APPROVER),
			frappe.PermissionError,
		)

	# Doğrudan "İptal" kullanıldığında da durum rozeti tutarlı kalsın.
	if doc.get("workflow_state") != "İptal Edildi":
		doc.workflow_state = "İptal Edildi"
