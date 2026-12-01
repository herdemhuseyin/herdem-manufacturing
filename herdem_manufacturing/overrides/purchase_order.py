"""Satınalma Siparişi onay kapısı.

Kural: Purchase Order yalnızca `Satınalma Onay Yetkilisi` rolündeki etkin
kullanıcılar tarafından onaylanıp kesinleştirilebilir (submit) veya iptal
edilebilir (cancel). Yetkililer rolden dinamik okunur; rol ataması değişince
kod değişikliği gerekmez. Administrator acil durum istisnasıdır ve her istisna
Error Log'a yazılır.

Frappe'nin workflow kontrolü, durum değişmeden yapılan doğrudan submit'i
engellemez (validate_workflow current_state == next_state olduğunda geçiş
kontrolü yapmaz). Bu yüzden workflow'a ek olarak bu sunucu tarafı kapı gerekir.

Revizyon: onaylanmış (gönderilmiş) bir siparişte tedarikçi kaynaklı bir sorun
çıkarsa satın alma ekibi tek adımda eski siparişi iptal edip, `amended_from`
bağıyla yeni bir taslak oluşturur. Yeni sipariş normal ONAY döngüsüne girer.
"""

import frappe
from frappe import _
from frappe.utils import flt, fmt_money, formatdate, now_datetime

APPROVER_ROLE = "Satınalma Onay Yetkilisi"
ADMIN = "Administrator"

# Bu durumlara geçiş yalnızca yetkili onaycı ile yapılabilir.
PROTECTED_STATES = {"Onaylandı", "İptal Edildi", "Kapatıldı"}
DRAFT_STATE = "Taslak"
PENDING_STATE = "Onay Bekliyor"
REJECTED_STATE = "Red Edildi"
CANCELLED_STATE = "İptal Edildi"
APPROVED_STATE = "Onaylandı"
CLOSED_STATE = "Kapatıldı"

# Yalnızca açık ve onaylı siparişler yazdırılabilir/e-postalanabilir.
# Taslak, Red Edildi, İptal Edildi ve Kapatıldı durumları dışarı çıkamaz.
# ERPNext'in Close/Cancel aksiyonları `workflow_state` alanını "Onaylandı"
# bırakabildiği için `status` alanı da denetlenir.
CLOSED_STATUSES = {"Closed", "Cancelled"}


def is_open_approved(docstatus, workflow_state, status) -> bool:
	"""Sipariş açık ve onaylı mı? (yazdırma + e-posta için tek kural)"""
	return (
		docstatus == 1
		and workflow_state == APPROVED_STATE
		and status not in CLOSED_STATUSES
	)


def state_block_reason(docstatus, workflow_state, status) -> str | None:
	"""Belge dışarı gönderilemiyorsa kullanıcıya gösterilecek nedeni döndürür."""
	if docstatus == 2 or workflow_state == CANCELLED_STATE or status == "Cancelled":
		return _("İptal edilmiş bir satınalma siparişi gönderilemez.")
	if workflow_state == CLOSED_STATE or status == "Closed":
		return _("Kapatılmış bir satınalma siparişi gönderilemez.")
	if docstatus == 0 and workflow_state == REJECTED_STATE:
		return _("Reddedilmiş bir satınalma siparişi gönderilemez.")
	if workflow_state == PENDING_STATE:
		return _(
			"Onay bekleyen satınalma siparişi dışarı gönderilemez. "
			"Sipariş önce {0} rolündeki bir kullanıcı tarafından onaylanmalıdır."
		).format(_("Satınalma Onay Yetkilisi"))
	if workflow_state == DRAFT_STATE:
		return _(
			"Satınalma siparişi henüz onaya gönderilmedi. "
			"Önce 'Onaya Gönder' işlemini kullanın."
		)
	if workflow_state != APPROVED_STATE:
		return _(
			"Onaylanmamış satınalma siparişi dışarı gönderilemez. "
			"Sipariş önce {0} rolündeki bir kullanıcı tarafından onaylanmalıdır."
		).format(_("Satınalma Onay Yetkilisi"))
	return None

# Revizyon akışında (tek adımda iptal + yeni taslak) before_cancel kapısını
# yalnızca bu bayrak açıkken geçiriyoruz. Bayrak istemciden set edilemez;
# yalnızca aşağıdaki whitelisted `create_revision` fonksiyonu açar.
REVISION_FLAG = "po_revision_source"

REVISION_FIELDS = (
	"custom_po_revizyon_notu",
	"custom_po_revizyon_yeni",
)


def get_approvers(only_with_mobile: bool = False) -> list[dict]:
	"""`Satınalma Onay Yetkilisi` rolündeki etkin kullanıcılar.

	Rol her istekte veritabanından okunur (kısa ömürlü `frappe.local`
	önbelleğiyle), böylece rol ataması değişince kod güncellemesi gerekmez.
	"""
	if not hasattr(frappe.local, "_po_approvers"):
		user_names = frappe.get_all(
			"Has Role",
			filters={"role": APPROVER_ROLE, "parenttype": "User"},
			pluck="parent",
		)
		rows = []
		if user_names:
			rows = frappe.get_all(
				"User",
				filters={
					"name": ("in", user_names),
					"enabled": 1,
					"user_type": "System User",
				},
				fields=["name", "full_name", "mobile_no"],
				order_by="name asc",
			)
		frappe.local._po_approvers = rows

	rows = frappe.local._po_approvers
	if only_with_mobile:
		return [row for row in rows if row.get("mobile_no")]
	return rows


def is_approver(user: str | None = None) -> bool:
	"""Kullanıcı `Satınalma Onay Yetkilisi` rolünde mi (veya Administrator mü)?"""
	user = user or frappe.session.user
	if user == ADMIN:
		return True
	return any(row.name == user for row in get_approvers())


def approver_role_label() -> str:
	return _("Satınalma Onay Yetkilisi")


def _is_authorized() -> bool:
	return is_approver()


def _revision_in_progress(doc) -> bool:
	return frappe.flags.get(REVISION_FLAG) == doc.name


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
	# Amend/revizyon edilen sipariş onaylı durumu ve onay damgasını miras almasın.
	if doc.is_new():
		if doc.get("amended_from"):
			_clear_revision_copy(doc)
			# Revizyon akışı gerekçeyi kendisi yazar; elle "Amend" edilen
			# belgeye eski gerekçe kopyalanmasın.
			if not doc.flags.get("po_revision_copy") and doc.meta.has_field(
				"custom_po_revizyon_notu"
			):
				doc.set("custom_po_revizyon_notu", None)
		if doc.get("workflow_state") in PROTECTED_STATES:
			doc.workflow_state = DRAFT_STATE

	# "Kapatıldı" durumundan yeniden açılan sipariş ERPNext'te de taslağa dönsün.
	if doc.get("workflow_state") == DRAFT_STATE and doc.docstatus == 0 and doc.get("status") == "Closed":
		doc.status = "Draft"

	if not doc.is_new():
		previous_state = frappe.db.get_value("Purchase Order", doc.name, "workflow_state")
		new_state = doc.get("workflow_state")
		if previous_state and new_state and previous_state != new_state:
			if new_state in PROTECTED_STATES and not _is_authorized():
				_log_attempt(f"durum değişikliği {previous_state} -> {new_state}", doc)
				frappe.throw(
					_(
						"Satınalma siparişini yalnızca {0} rolündeki kullanıcılar "
						"onaylayabilir veya iptal edebilir."
					).format(approver_role_label()),
					frappe.PermissionError,
				)

			# Onay bekleyen siparişin kaderi (onay/red) yalnızca onaycıya aittir.
			# Satın alma kullanıcısı yalnızca "Geri Çek" ile taslağa döndürebilir.
			if previous_state == PENDING_STATE and new_state in (
				APPROVED_STATE,
				REJECTED_STATE,
			) and not _is_authorized():
				_log_attempt(f"onay kararı {previous_state} -> {new_state}", doc)
				frappe.throw(
					_(
						"Onay bekleyen siparişi yalnızca {0} rolündeki kullanıcılar "
						"onaylayabilir veya reddedebilir."
					).format(approver_role_label()),
					frappe.PermissionError,
				)

			# Onaya gönderilen siparişte satır olmalı: onaycıya boş belge düşmesin.
			if new_state == PENDING_STATE and not (doc.get("items") or []):
				frappe.throw(_("Onaya göndermek için siparişte en az bir satır olmalıdır."))

		# Onay bekleyen sipariş kilitli: onaycı karar verene kadar içerik
		# değişmemeli. Aksi hâlde onaylanan tutar ile onaycının gördüğü tutar
		# farklı olabilir (form salt okunur, ancak API/otomasyon yolu açıktı).
		if (
			previous_state == PENDING_STATE
			and (not new_state or new_state == PENDING_STATE)
			and not _is_authorized()
			and not frappe.flags.get("ignore_po_lock")
		):
			_log_attempt("onay bekleyen siparişte değişiklik", doc)
			frappe.throw(
				_(
					"Onay bekleyen satınalma siparişi değiştirilemez. "
					"Düzeltme için önce 'Geri Çek' işlemini kullanın."
				),
				frappe.PermissionError,
			)

	# Onay damgası (denetim izi).
	_stamp_approval(doc)


def _clear_revision_copy(doc):
	"""Amend edilen belgeye kopyalanan onay/revizyon izlerini temizle."""
	for fieldname in ("custom_po_onaylayan", "custom_po_onay_tarihi", "custom_po_revizyon_yeni"):
		if doc.meta.has_field(fieldname):
			doc.set(fieldname, None)

	# Kopyalanan tüketim/fatura sayaçları yeni taslakta sıfırdan başlasın.
	for fieldname, value in (
		("per_received", 0),
		("per_billed", 0),
		("advance_paid", 0),
		("billing_status", "Not Billed"),
		("status", "Draft"),
	):
		if doc.meta.has_field(fieldname):
			doc.set(fieldname, value)

	item_meta = frappe.get_meta("Purchase Order Item")
	for item in doc.get("items") or []:
		for fieldname in ("received_qty", "billed_amt", "returned_qty", "delivered_qty", "ordered_qty"):
			if item_meta.has_field(fieldname):
				item.set(fieldname, 0)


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
			_("Satınalma siparişini yalnızca {0} rolündeki kullanıcılar onaylayabilir.").format(
				approver_role_label()
			),
			frappe.PermissionError,
		)

	# Yetkili kişi workflow butonu yerine doğrudan submit ederse de onay sayılır.
	if doc.get("workflow_state") != "Onaylandı":
		doc.workflow_state = "Onaylandı"
	_stamp_approval(doc)


def before_print_purchase_order(doc, method=None, print_settings=None):
	"""Yalnızca açık ve onaylı siparişlerin çıktısını verir.

	Bu kanca, Frappe'nin tüm yazdırma yollarında (print view, PDF indirme,
	toplu PDF, ham yazdırma) şablon üretilmeden önce çalışır. Rol düzeyindeki
	"print" izni tek başına kapı olamaz: Frappe, "read" izni olan kullanıcının
	yazdırmasına da izin verir.

	Kural e-posta kapısıyla aynıdır (`is_open_approved`): taslak, reddedilmiş,
	iptal edilmiş ve kapatılmış siparişler yazdırılamaz. İptal/kapatma kontrolü
	hem workflow durumuna hem ERPNext `status` alanına bakar; çünkü Close/Cancel
	workflow durumunu "Onaylandı" bırakabilir.
	"""
	if frappe.session.user == ADMIN:
		return

	if is_open_approved(doc.docstatus, doc.get("workflow_state"), doc.get("status")):
		return

	label = _(doc.get("workflow_state") or doc.get("status") or _("Geçersiz durum"))
	_log_attempt(f"print ({label})", doc)
	frappe.throw(
		_("{0} durumundaki satınalma siparişi yazdırılamaz.").format(label),
		frappe.PermissionError,
	)


def before_cancel_purchase_order(doc, method=None):
	# Revizyon akışı satın alma kullanıcısına bu sipariş için iptal izni verir;
	# izin yalnızca `create_revision` içinde, tek transaction boyunca açıktır.
	if not _is_authorized() and not _revision_in_progress(doc):
		_log_attempt("cancel", doc)
		frappe.throw(
			_("Satınalma siparişini yalnızca {0} rolündeki kullanıcılar iptal edebilir.").format(
				approver_role_label()
			),
			frappe.PermissionError,
		)

	# Doğrudan "İptal" kullanıldığında da durum rozeti tutarlı kalsın.
	if doc.get("workflow_state") != "İptal Edildi":
		doc.workflow_state = "İptal Edildi"


# ---------------------------------------------------------------------------
# Onaylanmış siparişte "Ürünleri Güncelle" kapatma
# ---------------------------------------------------------------------------


def onload_purchase_order(doc, method=None):
	"""Onaylanmış siparişte ürün güncellemeyi kapat; revizyon bilgisini gönder."""
	if doc.docstatus == 1 and doc.get("workflow_state") == APPROVED_STATE:
		doc.set_onload("can_update_items", False)

	if doc.get("amended_from"):
		doc.set_onload("revision_info", get_revision_info(doc))

	if doc.get("custom_po_revizyon_yeni"):
		doc.set_onload(
			"revision_target",
			frappe.db.get_value(
				"Purchase Order",
				doc.custom_po_revizyon_yeni,
				["name", "workflow_state", "docstatus", "grand_total", "currency"],
				as_dict=True,
			),
		)


def update_child_qty_rate(
	parent_doctype: str, trans_items: str, parent_doctype_name: str, child_docname: str = "items"
):
	"""ERPNext'in `update_child_qty_rate` metodunun onay kapılı sarmalayıcısı.

	Onaylanmış bir satınalma siparişinde ürün/miktar/fiyat değiştirilemez;
	bunun yerine "Revize Sipariş" akışı kullanılmalıdır.
	"""
	if parent_doctype == "Purchase Order" and parent_doctype_name:
		state = frappe.db.get_value(
			"Purchase Order", parent_doctype_name, ["docstatus", "workflow_state"], as_dict=True
		)
		if state and state.docstatus == 1 and state.workflow_state == APPROVED_STATE:
			_log_attempt("update items", frappe._dict(name=parent_doctype_name))
			frappe.throw(
				_(
					"Onaylanmış satınalma siparişinde ürünler güncellenemez. "
					"Değişiklik için siparişi revize edin."
				),
				frappe.PermissionError,
			)

	from erpnext.controllers.accounts_controller import update_child_qty_rate as _update

	return _update(parent_doctype, trans_items, parent_doctype_name, child_docname)


# ---------------------------------------------------------------------------
# Revizyon: iptal + yeni taslak (tek adım)
# ---------------------------------------------------------------------------


@frappe.whitelist()
def create_revision(po_name: str, reason: str | None = None):
	"""Onaylanmış siparişi iptal eder ve bağlantılı yeni bir taslak oluşturur.

	- Eski sipariş `İptal Edildi` olur.
	- Yeni sipariş `amended_from` ile eski siparişe bağlanır ve `Taslak` başlar.
	- Yeni sipariş normal onay döngüsüne girer (yalnızca `Satınalma Onay Yetkilisi` onaylar).
	"""
	reason = (reason or "").strip()
	if not reason:
		frappe.throw(_("Revizyon gerekçesi zorunludur."))

	source = frappe.get_doc("Purchase Order", po_name)
	source.check_permission("read")
	source.check_permission("create")
	source.check_permission("cancel")

	_validate_revision_eligibility(source)

	# Kopyayı iptalden önce al: iptal, belge üzerindeki iş değerlerini değiştirir.
	new_doc = frappe.copy_doc(source, ignore_no_copy=True)
	new_doc.amended_from = source.name
	new_doc.workflow_state = DRAFT_STATE
	new_doc.status = "Draft"
	new_doc.docstatus = 0
	_clear_revision_copy(new_doc)
	if new_doc.meta.has_field("custom_po_revizyon_notu"):
		new_doc.custom_po_revizyon_notu = reason
	new_doc.flags.po_revision_copy = True

	frappe.flags[REVISION_FLAG] = source.name
	try:
		source.cancel()
	finally:
		frappe.flags.pop(REVISION_FLAG, None)

	new_doc.flags.ignore_permissions = False
	new_doc.insert()

	source.db_set("custom_po_revizyon_yeni", new_doc.name, update_modified=False)

	source.add_comment(
		comment_type="Info",
		text=(
			f"Revize edildi → <b>{new_doc.name}</b>. Eski sipariş iptal edildi, "
			f"yeni sipariş onay döngüsüne girdi."
			f"<br>Gerekçe: {frappe.utils.escape_html(reason)}"
		),
	)
	new_doc.add_comment(
		comment_type="Info",
		text=(
			f"<b>{source.name}</b> numaralı iptal edilen siparişin revizyonudur. "
			f"Onay döngüsüne girdi."
			f"<br>Gerekçe: {frappe.utils.escape_html(reason)}"
		),
	)

	return {"name": new_doc.name, "source": source.name}


def _validate_revision_eligibility(doc) -> None:
	if doc.docstatus != 1:
		frappe.throw(_("Yalnızca onaylanmış (gönderilmiş) siparişler revize edilebilir."))
	if doc.get("workflow_state") != APPROVED_STATE:
		frappe.throw(
			_("Yalnızca durumu '{0}' olan siparişler revize edilebilir.").format(APPROVED_STATE)
		)

	if (
		flt(doc.get("per_received")) > 0
		or flt(doc.get("per_billed")) > 0
		or flt(doc.get("advance_paid")) > 0
	):
		frappe.throw(
			_(
				"Teslimat, fatura veya avans hareketi bulunan sipariş revize edilemez. "
				"Lütfen ilgili belgeleri iptal ettikten sonra tekrar deneyin."
			)
		)

	linked = [
		("Purchase Receipt Item", "purchase_order", _("Satınalma İrsaliyesi")),
		("Purchase Invoice Item", "purchase_order", _("Satınalma Faturası")),
	]
	for doctype, fieldname, label in linked:
		if frappe.db.exists(doctype, {fieldname: doc.name, "docstatus": ["<", 2]}):
			frappe.throw(
				_(
					"{0} bağlantısı bulunan sipariş revize edilemez. "
					"Lütfen ilgili belgeyi iptal ettikten sonra tekrar deneyin."
				).format(label)
			)

	if doc.get("is_subcontracted") and frappe.db.exists(
		"Subcontracting Order", {"purchase_order": doc.name, "docstatus": ["<", 2]}
	):
		frappe.throw(
			_(
				"Fason üretim emri bağlantısı bulunan sipariş revize edilemez. "
				"Lütfen ilgili belgeyi iptal ettikten sonra tekrar deneyin."
			)
		)


# ---------------------------------------------------------------------------
# Revizyon bilgisi / değişiklik özeti (onay e-postası ve WhatsApp için)
# ---------------------------------------------------------------------------


def get_revision_info(doc):
	"""Revizyon siparişi için kaynak sipariş bilgisi ve değişiklik özeti."""
	if not doc.get("amended_from"):
		return None

	source = frappe.db.get_value(
		"Purchase Order",
		doc.amended_from,
		[
			"name",
			"supplier",
			"supplier_name",
			"transaction_date",
			"grand_total",
			"currency",
			"workflow_state",
		],
		as_dict=True,
	)
	if not source:
		return None

	return {
		"source": source.name,
		"supplier": source.supplier_name or source.supplier or "",
		"date": formatdate(source.transaction_date) if source.transaction_date else "",
		"total": fmt_money(source.grand_total or 0, currency=source.currency or "", precision=2),
		"reason": doc.get("custom_po_revizyon_notu") or "",
		"changes": _describe_changes(source.name, doc),
	}


def _describe_changes(source_name: str, doc) -> list[str]:
	"""Eski ve yeni sipariş satırlarını karşılaştırıp kısa bir fark listesi üretir."""
	old_rows = frappe.get_all(
		"Purchase Order Item",
		filters={"parent": source_name, "parenttype": "Purchase Order"},
		fields=["item_code", "item_name", "qty", "uom", "amount"],
	)
	new_rows = list(doc.get("items") or [])

	def _totals(rows):
		totals = {}
		for row in rows:
			code = row.get("item_code") if isinstance(row, dict) else row.item_code
			if not code:
				continue
			entry = totals.setdefault(
				code,
				{
					"qty": 0.0,
					"amount": 0.0,
					"uom": (row.get("uom") if isinstance(row, dict) else row.uom) or "",
					"item_name": (row.get("item_name") if isinstance(row, dict) else row.item_name) or "",
				},
			)
			entry["qty"] += flt(row.get("qty") if isinstance(row, dict) else row.qty)
			entry["amount"] += flt(row.get("amount") if isinstance(row, dict) else row.amount)
		return totals

	old, new = _totals(old_rows), _totals(new_rows)
	changes = []

	for code, row in new.items():
		if code not in old:
			changes.append(f"Eklendi: {code} — {row['qty']:g} {row['uom']}".strip())
	for code, row in old.items():
		if code not in new:
			changes.append(f"Çıkarıldı: {code} — {row['qty']:g} {row['uom']}".strip())
	for code, row in new.items():
		if code not in old:
			continue
		before = old[code]
		if flt(before["qty"]) != flt(row["qty"]):
			changes.append(f"{code}: {before['qty']:g} → {row['qty']:g} {row['uom']}".strip())
		elif flt(before["amount"]) != flt(row["amount"]):
			changes.append(
				f"{code}: tutar {flt(before['amount']):,.2f} → {flt(row['amount']):,.2f}"
			)

	return changes
