# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# Workstation override:
#   * Job Card "Pause" / "Resume" support
#   * Downtime Entry creation/completion on pause/resume (erbend only)
#
# These methods used to live directly in
# erpnext/manufacturing/doctype/workstation/workstation.py. They have been
# moved here so that `bench update` no longer has to patch erpnext core files.
#
# Downtime Entry lifecycle
# ------------------------
# A workstation is "down" while it has an open Downtime Entry (`to_time` not
# set). In practice an entry must be closed as soon as the workstation starts
# running again, no matter *how* the operator started it. There are three ways
# that happened in the field and all three are handled here:
#
#   1. Resume via the pause dialog      -> HerdemWorkstation.resume_job
#   2. Pause again (a new entry)        -> the previous entry is closed first
#   3. Start / resume work on any Job   -> on_job_card_change (doc_events), also
#      Card of the workstation             closes entries left over when the
#                                          operator switched Job Card or the
#                                          Job Card was completed
#
# Without (2) and (3) a workstation that was started "the normal way" kept a
# stale open entry and the live board kept showing it as stopped.

from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import (
	cint,
	flt,
	get_datetime,
	get_time,
	now_datetime,
	time_diff_in_hours,
	to_timedelta,
)

from erpnext.manufacturing.doctype.workstation.workstation import Workstation

from herdem_manufacturing import manufacturing_enabled

# ---------------------------------------------------------------------------
# Downtime Entry integration
# ---------------------------------------------------------------------------
# Hangi sitelerde aktif oldugu tek yerde tanimlidir
# (herdem_manufacturing/__init__.py -> manufacturing_enabled).

# Durma Kodu (D01..Dxx) -> standard Downtime Entry "stop_reason" (reqd Select)
STOP_REASON_MAP = {
	"D01": "Unplanned machine maintenance",
	"D02": "Excessive machine set up time",
	"D03": "Machine malfunction",
	"D06": "Excessive machine set up time",
	"D08": "Electricity down",
	"D13": "Machine operator errors",
	"D16": "On-machine press checks",
	"D17": "Machine operator errors",
}


def _downtime_enabled():
	return manufacturing_enabled()


def _downtime_ready():
	"""True when the Downtime Entry doctype + the Herdem custom fields exist."""
	if not frappe.db.exists("DocType", "Downtime Entry"):
		return False
	return frappe.get_meta("Downtime Entry").has_field("custom_job_card")


def _map_stop_reason(durma_kodu):
	if not durma_kodu:
		return "Other"
	code = str(durma_kodu).split(":")[0].strip().upper()
	return STOP_REASON_MAP.get(code, "Other")


# Minimum number of characters of a pause explanation. The pause dialog prints
# the same limit under the field (workstation_custom.js).
MIN_DOWNTIME_EXPLANATION = 3


def _validate_downtime_reason(durma_kodu, explanation):
	"""Sunucu tarafı veri kalitesi kontrolü.

	Arayüz açıklamayı zorunlu tutuyor; bu kontrol API üzerinden gelen
	çağrıları da kapsar. Pasif (Aktif işareti kaldırılmış) bir kod yeni
	kayıtta kullanılamaz — geçmiş kayıtlar etkilenmez.
	"""
	if not frappe.db.exists("DocType", "Durma Kodu"):
		return

	explanation = str(explanation or "").strip()
	if len(explanation) < MIN_DOWNTIME_EXPLANATION:
		frappe.throw(
			_(
				"Durma açıklaması zorunlu ve en az {0} karakter olmalı: "
				"duruşun nedenini kısaca yazın."
			).format(MIN_DOWNTIME_EXPLANATION),
			title=_("Açıklama gerekli"),
		)

	if durma_kodu:
		meta = frappe.get_meta("Durma Kodu")
		if meta.has_field("custom_aktif"):
			aktif = frappe.db.get_value("Durma Kodu", durma_kodu, "custom_aktif")
			if not cint(aktif):
				frappe.throw(
					_(
						"{0} artık kullanılmıyor. Lütfen geçerli bir duruş nedeni seçin."
					).format(durma_kodu),
					title=_("Geçersiz duruş nedeni"),
				)


def _get_operator(job_card_doc):
	"""Operator = employee of the (most recent) time log of the Job Card."""
	for row in reversed(job_card_doc.get("time_logs") or []):
		if row.get("employee"):
			return row.employee
	return None


def _get_item_name(job_card_doc):
	"""Product name of the Job Card / its Work Order."""
	item_name = job_card_doc.get("item_name")
	if not item_name and job_card_doc.get("production_item"):
		item_name = frappe.db.get_value("Item", job_card_doc.production_item, "item_name")
	if not item_name and job_card_doc.get("work_order"):
		item_name = frappe.db.get_value("Work Order", job_card_doc.work_order, "item_name")
	return item_name


# ---------------------------------------------------------------------------
# "Is the workstation running?" helpers
# ---------------------------------------------------------------------------


def get_producing_workstations():
	"""Workstations that currently have a Job Card in progress.

	A Job Card counts as "in progress" when it is not cancelled, its status is
	``Work In Progress`` and it still has an open (to_time-less) time log. A
	workstation that is producing cannot be in downtime, so the live board
	ignores any stale open Downtime Entry for it.

	The open-time-log check matters: old Job Cards can be left with a ``Work In
	Progress`` status (or stray unclosed time logs) and must not mark a
	workstation as running.
	"""
	if not frappe.db.exists("DocType", "Job Card"):
		return set()

	jobs = frappe.get_all(
		"Job Card",
		filters={"docstatus": ["<", 2], "status": "Work In Progress"},
		pluck="name",
	)
	if not jobs:
		return set()

	running = frappe.get_all(
		"Job Card Time Log",
		filters={
			"parent": ["in", jobs],
			"from_time": ["is", "set"],
			"to_time": ["is", "not set"],
		},
		pluck="parent",
		distinct=True,
	)
	if not running:
		return set()

	return set(
		frappe.get_all(
			"Job Card",
			filters={"name": ["in", running], "workstation": ["is", "set"]},
			pluck="workstation",
			distinct=True,
		)
	)


def _has_open_downtime(workstation):
	if not _downtime_ready():
		return False
	return bool(
		frappe.db.exists(
			"Downtime Entry",
			{
				"workstation": workstation,
				"to_time": ["is", "not set"],
				"docstatus": ["<", 2],
			},
		)
	)


def _sync_workstation_status(workstation):
	"""Keep Workstation.status aligned with the actual production state.

	ERPNext only sets the field on ``Work In Progress`` (Production) and
	``Completed`` (Off). A paused Job Card is ``On Hold``, so the workstation
	stays at ``Production`` even though it is down and the live downtime board
	lists it.

	The status now means the same thing as on the live board:

	* ``Production`` - a Job Card is running right now
	* ``Off``        - there is an open Downtime Entry (a recorded stop)
	* ``Idle``       - not producing, but no downtime record (waiting for work)

	Manual states (Maintenance, Problem, Setup, ...) are left untouched.
	"""
	if not workstation:
		return

	current = frappe.db.get_value("Workstation", workstation, "status")
	if current not in ("Production", "Off", "Idle"):
		return

	if workstation in get_producing_workstations():
		target = "Production"
	elif _has_open_downtime(workstation):
		target = "Off"
	elif _downtime_enabled():
		target = "Idle"
	else:
		target = "Off"

	if target != current:
		frappe.db.set_value("Workstation", workstation, "status", target)


def get_running_job_start(workstation):
	"""Return ``(job_card, start_datetime)`` of the in-progress job on a workstation.

	``(None, None)`` when the workstation is not currently producing.
	"""
	jobs = frappe.get_all(
		"Job Card",
		filters={"docstatus": ["<", 2], "status": "Work In Progress", "workstation": workstation},
		pluck="name",
	)
	if not jobs:
		return None, None

	logs = frappe.get_all(
		"Job Card Time Log",
		filters={
			"parent": ["in", jobs],
			"from_time": ["is", "set"],
			"to_time": ["is", "not set"],
		},
		fields=["parent", "from_time"],
		order_by="from_time desc",
		limit=1,
	)
	if not logs:
		return None, None

	return logs[0].parent, get_datetime(logs[0].from_time)


def _resolve_pause_time(complete_time, job_card_doc):
	"""Validate the stop time chosen in the pause dialog.

	The dialog defaults to "now" but the operator may correct it, so the value
	must be honoured. A stop time in the future or at/before the start of the
	open timer would create a wrong duration, therefore both are rejected with
	a message the operator can act on.
	"""
	now = now_datetime()
	if complete_time:
		try:
			pause_at = get_datetime(complete_time)
		except Exception:
			frappe.throw(
				_("Geçersiz bitiş saati: {0}").format(complete_time),
				title=_("Geçersiz saat"),
			)
	else:
		pause_at = now

	# Small tolerance for clock differences between the workstation PC and the
	# server: a few seconds "in the future" is clamped to now instead of
	# rejecting the pause.
	if pause_at > now + timedelta(minutes=2):
		frappe.throw(
			_("Bitiş saati gelecekte olamaz."),
			title=_("Geçersiz saat"),
		)
	if pause_at > now:
		pause_at = now

	open_log = None
	for row in reversed(job_card_doc.get("time_logs") or []):
		if row.get("from_time") and not row.get("to_time"):
			open_log = row
			break

	if open_log and open_log.from_time:
		start = get_datetime(open_log.from_time)
		if pause_at <= start:
			frappe.throw(
				_("Bitiş saati işin başlangıcından ({0}) sonra olmalıdır.").format(
					frappe.utils.format_datetime(start)
				),
				title=_("Geçersiz saat"),
			)

	return pause_at


def _safe_to_time(to_time, from_time):
	"""Never return a to_time <= from_time (keeps resume from ever failing)."""
	from_dt = get_datetime(from_time)
	to_dt = get_datetime(to_time) if to_time else now_datetime()
	if to_dt <= from_dt:
		to_dt = now_datetime()
		if to_dt <= from_dt:
			to_dt = from_dt + timedelta(minutes=1)
	return to_dt


def _next_downtime_start(workstation, exclude_name, after):
	"""Return the earliest other Downtime Entry start on/after ``after``.

	Used when closing an open entry: ERPNext rejects overlapping rows
	(``DowntimeEntry.validate_overlap``), so a stale open entry that spans the
	next record made every Start/Pause on that workstation fail with
	"Downtime overlaps with ...". Trimming the closing time to the next
	record's start keeps the timeline clean instead of raising.
	"""
	if not workstation:
		return None
	return frappe.db.get_value(
		"Downtime Entry",
		{
			"workstation": workstation,
			"name": ("!=", exclude_name),
			"docstatus": ("<", 2),
			"from_time": (">=", after),
		},
		"from_time",
		order_by="from_time asc",
	)


def close_open_downtime_entries(workstation=None, job_card=None, to_time=None, employee=None):
	"""Close every open Downtime Entry matching a Workstation and/or Job Card.

	Closing means "the workstation is running again", so it is applied to *all*
	open entries of the workstation, not just the paused Job Card: an operator
	who starts a different Job Card without resuming the paused one must not
	leave a stale "stopped" row behind.
	"""
	if not _downtime_enabled() or not _downtime_ready():
		return []

	or_filters = []
	if workstation:
		or_filters.append(["workstation", "=", workstation])
	if job_card:
		or_filters.append(["custom_job_card", "=", job_card])
	if not or_filters:
		return []

	names = frappe.get_all(
		"Downtime Entry",
		filters={"to_time": ["is", "not set"], "docstatus": ["<", 2]},
		or_filters=or_filters,
		pluck="name",
		# Close the latest stop first: each earlier one is then trimmed to the
		# next record's start, so legacy stacks of open entries unwind without
		# ever producing an overlap.
		order_by="from_time desc",
	)

	closed = []
	for name in names:
		dt = frappe.get_doc("Downtime Entry", name)
		target = _safe_to_time(to_time, dt.from_time)

		# Do not close *into* the next entry. ERPNext's overlap check only
		# compares two closed rows, so this is where a stale open entry (or a
		# hand-nudged to_time) used to blow up every Start/Pause on the
		# workstation with "Downtime overlaps with DT-...".
		next_start = _next_downtime_start(dt.workstation, dt.name, dt.from_time)
		if next_start and target > get_datetime(next_start):
			target = get_datetime(next_start)

		if target <= get_datetime(dt.from_time):
			# A duplicate/nested entry starts at (or before) this one, so no
			# valid interval is left. Close it with a minimal duration and skip
			# validation: blocking the operator because of old bad data is
			# worse than a 1-second record they can fix afterwards.
			target = get_datetime(dt.from_time) + timedelta(seconds=1)
			dt.flags.ignore_validate = True

		dt.to_time = target
		if employee and not dt.operator:
			dt.operator = employee
		dt.flags.ignore_permissions = True
		# closing must never fail on an unrelated missing mandatory field
		dt.flags.ignore_mandatory = True
		if dt.flags.ignore_validate:
			# validate() (and our on_validate) is skipped in this branch, so
			# keep the derived duration fields consistent ourselves.
			dt.downtime = time_diff_in_hours(target, dt.from_time) * 60
			if frappe.get_meta("Downtime Entry").has_field("custom_durma_saati"):
				dt.custom_durma_saati = round(flt(dt.downtime) / 60.0, 4)
		dt.save(ignore_permissions=True)
		closed.append(name)

	if closed and workstation:
		_sync_workstation_status(workstation)
	return closed


def _create_downtime_entry(workstation, job_card, durma_kodu, explanation, job_card_doc=None):
	"""Create a (still open) Downtime Entry when a Job Card is paused."""
	if not _downtime_ready():
		return None

	jc = job_card_doc or frappe.get_doc("Job Card", job_card)

	from_time = None
	if jc.get("time_logs"):
		from_time = jc.time_logs[-1].to_time
	from_time = from_time or now_datetime()

	# A workstation can only be down once: close any entry that is still open
	# for it before opening a new one (keeps durations honest and prevents the
	# duplicate-open entries that made the board show stale stops).
	close_open_downtime_entries(workstation=workstation, to_time=from_time)

	# Never start the new stop inside the previous record. ERPNext's overlap
	# validation ignores open entries (NULL to_time), so without this a stop
	# could begin seconds before the previous one ended and the next close
	# would fail ("Downtime overlaps with ...").
	overlap_end = frappe.db.get_value(
		"Downtime Entry",
		{
			"workstation": workstation,
			"docstatus": ("<", 2),
			"from_time": ("<=", from_time),
			"to_time": (">", from_time),
		},
		"to_time",
		order_by="to_time desc",
	)
	if overlap_end:
		from_time = get_datetime(overlap_end)

	dt = frappe.new_doc("Downtime Entry")
	dt.workstation = workstation
	dt.operator = _get_operator(jc)
	dt.from_time = from_time
	meta = frappe.get_meta("Downtime Entry")
	if meta.has_field("custom_job_card"):
		dt.custom_job_card = job_card
	if meta.has_field("custom_work_order"):
		dt.custom_work_order = jc.get("work_order")
	if meta.has_field("custom_durma_kodu"):
		dt.custom_durma_kodu = durma_kodu
	# product of the Work Order (production item / item name)
	if meta.has_field("custom_malzemeürünler"):
		dt.custom_malzemeürünler = jc.get("production_item")
	if meta.has_field("custom_malzeme_adı"):
		dt.custom_malzeme_adı = _get_item_name(jc)
	dt.stop_reason = _map_stop_reason(durma_kodu)
	# keep the existing entry format (reason text also in remarks)
	dt.remarks = (explanation or "") or (durma_kodu or "")

	# Vardiya sonu kaydı: vardiya bittiyse kayıt hemen kapatılır. Aksi hâlde
	# ertesi vardiyaya kadar açık kalıp gece/hafta sonu duruş gibi birikiyordu
	# (bkz. vardiya.py). Yalnızca Durma Kodu "Vardiya Sonu Kodu" işaretliyse.
	from herdem_manufacturing import vardiya

	if vardiya.is_shift_end_code(durma_kodu) and cint(
		frappe.db.get_value("Workstation", workstation, "custom_otomatik_vardiya_sonu")
	):
		close_at = vardiya.shift_close_time(workstation, from_time)
		if close_at:
			dt.to_time = max(get_datetime(close_at), get_datetime(from_time) + timedelta(minutes=1))

	dt.flags.ignore_permissions = True
	dt.insert(ignore_permissions=True, ignore_mandatory=True)
	return dt


def _complete_downtime_entry(job_card, to_time, employee=None, workstation=None):
	"""Complete the open Downtime Entry(s) when a Job Card is resumed."""
	return close_open_downtime_entries(
		workstation=workstation,
		job_card=job_card,
		to_time=to_time,
		employee=employee,
	)


# ---------------------------------------------------------------------------
# Job Card reconciliation (doc_events: on_update / on_cancel)
# ---------------------------------------------------------------------------


def on_job_card_change(doc, method=None):
	"""Reconcile open Downtime Entries whenever a Job Card is saved.

	Registered for Job Card ``on_update`` and ``on_cancel`` (see hooks.py):

	* A running Job Card (status ``Work In Progress`` with an open time log)
	  means its workstation is producing again, so every open Downtime Entry of
	  that workstation is closed - at the moment work (re)started.
	* A submitted / cancelled Job Card can never be paused again, so its own
	  open Downtime Entry is closed too.

	It also keeps an ad-hoc ("Fason İşlem" / "Acil İşlem") Work Order in sync:
	such orders have no stock effect, so the Job Card is what moves them from
	"Not Started" to "In Process" / "Completed".
	"""
	_update_adhoc_work_order(doc)

	if not _downtime_enabled() or not _downtime_ready():
		return

	open_log = None
	for row in reversed(doc.get("time_logs") or []):
		if row.get("from_time") and not row.get("to_time"):
			open_log = row
			break

	docstatus = int(doc.docstatus or 0)

	if open_log and doc.get("workstation") and doc.status == "Work In Progress" and docstatus < 2:
		close_open_downtime_entries(workstation=doc.workstation, to_time=open_log.from_time)

	if docstatus in (1, 2):
		to_time = doc.get("actual_end_date") or now_datetime()
		close_open_downtime_entries(job_card=doc.name, to_time=to_time)

	# A completed/cancelled job leaves the workstation Idle, a running one
	# Production. Without this the core "Completed -> Off" value would remain
	# and the Workstation Status page would show a stop that has no entry.
	_sync_workstation_status(doc.get("workstation"))


def _update_adhoc_work_order(job_card):
	"""Move an ad-hoc Work Order with its Job Card (no stock entries involved)."""
	work_order = job_card.get("work_order")
	if not work_order:
		return

	from herdem_manufacturing.overrides.work_order import ADHOC_ITEM_CODES

	production_item = frappe.db.get_value("Work Order", work_order, "production_item")
	if production_item not in ADHOC_ITEM_CODES:
		return

	wo = frappe.get_doc("Work Order", work_order)
	if wo.docstatus != 1:
		return

	# NOTE: produced_qty is deliberately *not* written here. ERPNext's Job Card
	# cancel check (`JobCard.validate_produced_quantity`) compares the Work
	# Order's produced_qty against the completed qty of the *remaining*
	# submitted Job Cards; a produced_qty that is not backed by a Manufacturing
	# stock entry would then block cancelling the Job Card ("Kindly cancel the
	# Manufacturing Entries first..."). The Work Order status is derived from
	# the Job Cards in overrides/work_order.py instead.
	wo.update_status()


# ---------------------------------------------------------------------------
# One-off / maintenance repair
# ---------------------------------------------------------------------------


def reconcile_producing_downtime_entries(dry_run=True):
	"""Close the open Downtime Entries of workstations that are *running again*.

	Historical repair for entries that were never closed before the lifecycle
	fixes above. Only workstations that are producing right now are touched
	(a running workstation cannot be down), so entries of genuinely stopped
	workstations are left alone.

	Call with ``bench execute``::

	    bench --site erbend.herdem.com execute \
	        herdem_manufacturing.overrides.workstation.reconcile_producing_downtime_entries

	Returns a ``{"dry_run", "closed", "skipped", "log"}`` dict; pass
	``dry_run=False`` to actually write.
	"""
	if not _downtime_ready():
		return {"dry_run": dry_run, "closed": [], "skipped": [], "log": ["downtime not provisioned"]}

	log = []
	closed = []
	skipped = []

	for workstation in sorted(get_producing_workstations()):
		job_card, start = get_running_job_start(workstation)

		open_entries = frappe.get_all(
			"Downtime Entry",
			filters={"workstation": workstation, "docstatus": ["<", 2], "to_time": ["is", "not set"]},
			fields=["name", "from_time"],
			order_by="from_time asc",
		)
		if not open_entries:
			continue

		# Any other entry of the workstation (open or already closed) bounds a
		# stale open entry: a newer downtime can not overlap an older one.
		all_from = frappe.get_all(
			"Downtime Entry",
			filters={"workstation": workstation, "docstatus": ["<", 2]},
			pluck="from_time",
		)
		boundaries = [get_datetime(v) for v in all_from if v]

		for e in open_entries:
			from_dt = get_datetime(e.from_time)
			candidates = [b for b in boundaries if b > from_dt]
			if start and start > from_dt:
				candidates.append(start)
			if not candidates:
				log.append(f"KEEP  {e.name} {workstation} {e.from_time} (no boundary)")
				skipped.append(e.name)
				continue

			to_time = min(candidates)
			log.append(f"CLOSE {e.name} {workstation} {e.from_time} -> {to_time} (resumed on {job_card})")
			closed.append(e.name)
			if not dry_run:
				dt = frappe.get_doc("Downtime Entry", e.name)
				dt.to_time = to_time
				dt.flags.ignore_permissions = True
				dt.flags.ignore_mandatory = True
				dt.save(ignore_permissions=True)

	return {"dry_run": dry_run, "closed": closed, "skipped": skipped, "log": log}


def reconcile_workstation_status(dry_run=True):
	"""Repair workstations whose ``status`` disagrees with production/downtime.

	``Production`` means running, ``Off`` means an open Downtime Entry, and
	``Idle`` means not producing without a downtime record. Only these three
	values are considered; manually maintained states (Maintenance, Problem,
	Setup, ...) are never overwritten.

	Call with ``bench execute``::

	    bench --site erbend.herdem.com execute \
	        herdem_manufacturing.overrides.workstation.reconcile_workstation_status

	Pass ``dry_run=False`` to actually write.
	"""
	producing = get_producing_workstations()
	open_downtime = set()
	if frappe.db.exists("DocType", "Downtime Entry"):
		open_downtime = set(
			frappe.get_all(
				"Downtime Entry",
				filters={"to_time": ["is", "not set"], "docstatus": ["<", 2]},
				pluck="workstation",
			)
		)

	changes = []
	for row in frappe.get_all(
		"Workstation",
		filters={"status": ["in", ["Production", "Off", "Idle"]]},
		fields=["name", "status"],
	):
		if row.name in producing:
			target = "Production"
		elif row.name in open_downtime:
			target = "Off"
		elif _downtime_enabled():
			target = "Idle"
		else:
			target = "Off"

		if target != row.status:
			changes.append({"workstation": row.name, "from": row.status, "to": target})

	if not dry_run:
		for change in changes:
			frappe.db.set_value("Workstation", change["workstation"], "status", change["to"])

	return {"dry_run": dry_run, "updated": changes}


class HerdemWorkstation(Workstation):
	# Vardiya yapısı
	# -------------
	# Çekirdek, çalışma saatlerinde başlangıcın bitişten önce olmasını şart
	# koşar ve süreyi (bitiş - başlangıç) olarak hesaplar. Gece vardiyası
	# (ör. 22:00 -> 06:00) bu yüzden kaydedilemiyordu. Aşağıdaki iki metot
	# gece yarısını aşan vardiyayı destekler; gündüz vardiyalarında davranış
	# çekirdekle aynıdır.

	def validate(self):
		# Vardiya tipi ve çalışma saatleri zorunlu: yeni açılan bir iş merkezi
		# vardiyasız kaydedilirse kapasite/OEE hesapları sessizce varsayılana
		# düşer. Arayüzde alanlar reqd olarak işaretli; bu kontrol API ve veri
		# aktarımı yollarını da kapatır.
		self._validate_shift_defined()

	def _validate_shift_defined(self):
		if not self.meta.has_field("custom_vardiya_tipi"):
			return

		if not str(self.get("custom_vardiya_tipi") or "").strip():
			frappe.throw(
				_("Vardiya Tipi zorunludur."),
				title=_("Vardiya gerekli"),
			)

		rows = [row for row in (self.get("working_hours") or []) if cint(row.get("enabled", 1))]
		if not rows:
			frappe.throw(
				_(
					"En az bir çalışma saati girmelisiniz. Working Hours tablosuna "
					"vardiyanın başlangıç ve bitiş saatini ekleyin."
				),
				title=_("Çalışma saatleri gerekli"),
			)

		for row in rows:
			if not row.get("start_time") or not row.get("end_time"):
				frappe.throw(
					_("Row #{0}: Başlangıç ve bitiş saati zorunludur.").format(row.idx),
					title=_("Çalışma saatleri gerekli"),
				)

			# Frappe, kayıt sırasında boş Time alanlarını "şimdiki saat" ile
			# doldurur (frappe/model/create_new.py). Bu yüzden boş bırakılan
			# satır None değil, saniyeler farkla iki saat olarak gelir. Anlamlı
			# bir vardiya için en az 1 dakikalık süre şart koşulur.
			start = to_timedelta(row.start_time)
			end = to_timedelta(row.end_time)
			seconds = (end - start).total_seconds()
			if seconds <= 0:
				# bitiş < başlangıç => vardiya ertesi gün biter (gece vardiyası)
				seconds += 24 * 3600
			if seconds < 60:
				frappe.throw(
					_(
						"Row #{0}: Geçerli bir başlangıç ve bitiş saati girin "
						"(en az 1 dakika)."
					).format(row.idx),
					title=_("Çalışma saatleri gerekli"),
				)

	def validate_working_hours(self, row):
		if not row.get("start_time") or not row.get("end_time"):
			return
		if get_time(row.start_time) == get_time(row.end_time):
			frappe.throw(
				_("Row #{0}: Start Time and End Time cannot be the same").format(row.idx)
			)
		# bitiş < başlangıç => vardiya ertesi gün biter (gece vardiyası)

	def set_total_working_hours(self):
		self.total_working_hours = 0.0
		for row in self.working_hours:
			self.validate_working_hours(row)
			if row.start_time and row.end_time:
				start = to_timedelta(row.start_time)
				end = to_timedelta(row.end_time)
				hours = (end - start).total_seconds() / 3600.0
				if hours <= 0:
					hours += 24.0
				row.hours = flt(hours, row.precision("hours"))
				self.total_working_hours += row.hours

	@frappe.whitelist()
	def pause_job(self, job_card, complete_time=None, status="On Hold", completed_qty=0, durma_nedeni="Duruş", durma_kodu=None, explanation=None):
		"""Close the currently open time log of a Job Card and mark it paused.

		The end time picked in the pause dialog is the moment the job stopped,
		so it is used both for the time log and for the start of the downtime
		entry. Before this the server always wrote "now", which ignored a
		corrected stop time and made the downtime duration wrong.
		"""
		import json

		from erpnext.manufacturing.doctype.job_card.job_card import make_time_log

		explanation = str(explanation or "").strip()
		_validate_downtime_reason(durma_kodu, explanation)

		docJobCard = frappe.get_doc("Job Card", job_card)
		pause_at = _resolve_pause_time(complete_time, docJobCard)

		dctJobCardArgs = {
			"job_card_id": job_card,
			"complete_time": pause_at.strftime("%Y-%m-%d %H:%M:%S"),
			"status": status,
			"completed_qty": completed_qty,
		}
		make_time_log(json.dumps(dctJobCardArgs, default=str))

		docJobCard = frappe.get_doc("Job Card", job_card)
		docJobCard.time_logs[-1].durma_nedeni = durma_nedeni
		docJobCard.time_logs[-1].custom_table_durma_kodu = durma_kodu
		docJobCard.time_logs[-1].aciklama_operasyon = explanation
		docJobCard.save()

		# `make_time_log` ignores the `status` argument and derives the status
		# from `is_paused`, so it must be set explicitly. Without this the flag
		# stays 0, JobCard.set_status() keeps the card "Work In Progress" and
		# the dashboard never offers Resume (it also left records with
		# status "On Hold" but is_paused 0, which ERPNext cannot resume).
		docJobCard.db_set("is_paused", 1)
		docJobCard.set_status(update_status=True)

		if _downtime_enabled():
			_create_downtime_entry(self.name, job_card, durma_kodu, explanation, docJobCard)

		# The Job Card is On Hold now, so the workstation is not producing.
		_sync_workstation_status(self.name)

		return docJobCard

	@frappe.whitelist()
	def resume_job(self, job_card, from_time, employee):
		"""Open a new time log for a Job Card that was previously paused."""
		import json

		from erpnext.manufacturing.doctype.job_card.job_card import make_time_log

		dctJobCardArgs = {
			"job_card_id": job_card,
			"start_time": from_time,
			"employees": [{"employee": employee}],
			"status": "Resume Job",
		}
		make_time_log(json.dumps(dctJobCardArgs, default=str))

		docJobCard = frappe.get_doc("Job Card", job_card)

		# Clear the pause flag as well; otherwise set_status() keeps returning
		# "On Hold" and the card can never leave the paused state.
		docJobCard.db_set("is_paused", 0)
		docJobCard.set_status(update_status=True)

		if _downtime_enabled():
			_complete_downtime_entry(job_card, from_time, employee, workstation=self.name)

		# Production was resumed; core normally sets this too, but keep the
		# status in sync when the Downtime Entry had to be closed explicitly.
		_sync_workstation_status(self.name)

		return docJobCard
