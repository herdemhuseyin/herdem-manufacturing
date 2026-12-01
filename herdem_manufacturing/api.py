# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt

from datetime import timedelta

import frappe
from frappe.utils import cint, flt, get_datetime, get_link_to_form

# Fields shown on the Workstation dashboard. Kept in sync with ERPNext's own
# `get_job_cards()` result, plus `project` / `item_name` which the Herdem
# template prints in the card header.
JOB_CARD_FIELDS = (
	"name",
	"production_item",
	"work_order",
	"operation",
	"total_completed_qty",
	"for_quantity",
	"process_loss_qty",
	"finished_good",
	"transferred_qty",
	"status",
	"expected_start_date",
	"expected_end_date",
	"time_required",
	"wip_warehouse",
	"skip_material_transfer",
	"backflush_from_wip_warehouse",
	"is_paused",
	"manufactured_qty",
	"project",
	"item_name",
)

# ERPNext's core `get_job_cards()` hardcodes `limit=10` and orders oldest
# first, so a busy workstation (CF-01 ROTTLER had 22 open cards) silently
# dropped newer Job Cards from the board, and its client-side search could not
# find them either. The dashboard now reads the list itself with a much higher
# ceiling and filters on the server. `limit=0` means "no limit".
DEFAULT_JOB_CARD_LIMIT = 500
MAX_JOB_CARD_LIMIT = 1000


def _job_card_limit(limit):
	if limit is None or limit == "":
		return DEFAULT_JOB_CARD_LIMIT
	limit = cint(limit)
	if limit <= 0:
		return None
	return min(limit, MAX_JOB_CARD_LIMIT)


def _job_card_search_terms(search):
	if not search:
		return []
	return [term for term in str(search).lower().split() if term]


def _job_card_haystack(row):
	"""Lower-cased text a dashboard search term is matched against."""
	return " ".join(
		str(row.get(field) or "")
		for field in (
			"name",
			"work_order",
			"production_item",
			"item_name",
			"project",
			"operation",
			"parca",
			"parca_item",
		)
	).lower()


@frappe.whitelist()
def get_job_cards(workstation, search=None, limit=None):
	"""Open Job Cards of a workstation, enriched for display and search.

	Replaces ERPNext's `get_job_cards` for the Herdem dashboard so that:

	* every open Job Card is listed (core caps the result at 10),
	* `search` filters on the server over Job Card / Work Order / product /
	  project / operation, so cards outside the first page are still found,
	* `item_name`, `project`, `pdf_files` and the downtime reason are added.

	Every whitespace-separated term has to match at least one text field (AND
	across terms, OR across fields), matching the previous client-side
	behaviour. Filtering happens after `frappe.get_list()` so standard role /
	user permissions still apply.
	"""
	if not frappe.has_permission("Job Card", "read"):
		return []

	from erpnext.manufacturing.doctype.workstation.workstation import (
		get_status_color,
		get_time_logs,
	)

	from herdem_manufacturing.overrides.item_pdfs import get_pdf_files_batch

	data = frappe.get_list(
		"Job Card",
		fields=list(JOB_CARD_FIELDS),
		filters={
			"workstation": workstation,
			"is_subcontracted": 0,
			"docstatus": ["<", 2],
			"status": ["not in", ["Completed", "Stopped"]],
		},
		order_by="expected_start_date asc, expected_end_date asc",
		limit_page_length=0,
	)

	limit = _job_card_limit(limit)

	if not data:
		return []

	names = [d.name for d in data]

	work_orders = list({d.work_order for d in data if d.work_order})
	wo_info = {}
	if work_orders:
		wo_fields = ["name", "project", "item_name", "production_item"]
		# Ad-hoc ("Fason İşlem" / "Acil İşlem") orders carry the part that is
		# actually being machined; it is shown on the card header instead of the
		# generic pseudo-item ("ACİL İŞLEM").
		wo_meta = frappe.get_meta("Work Order")
		for field in ("custom_islem_tipi", "custom_parca", "custom_parca_item"):
			if wo_meta.has_field(field):
				wo_fields.append(field)

		wo_info = {
			row["name"]: row
			for row in frappe.get_all(
				"Work Order",
				filters={"name": ["in", work_orders]},
				fields=wo_fields,
			)
		}

	for d in data:
		wo = wo_info.get(d.work_order) or {}

		d["item_name"] = d.get("item_name") or wo.get("item_name") or d.get("production_item")
		d["project"] = d.get("project") or wo.get("project")

		# Only real off-plan orders show the part name: the legacy field
		# `custom_islem_tipi` is also set on ~57 planned Work Orders in the
		# imported data, so keying on it alone would relabel normal jobs.
		is_adhoc = wo.get("production_item") in ADHOC_JOB_ITEMS.values()
		d["islem_tipi"] = (wo.get("custom_islem_tipi") or "") if is_adhoc else ""
		d["parca"] = (wo.get("custom_parca") or "") if is_adhoc else ""
		d["parca_item"] = (wo.get("custom_parca_item") or "") if is_adhoc else ""

	# Search runs after the Work Order enrichment so the part code/name of an
	# ad-hoc job (stored on the Work Order, not on the Job Card) is searchable.
	terms = _job_card_search_terms(search)
	if terms:
		data = [d for d in data if all(term in _job_card_haystack(d) for term in terms)]
	if not data:
		return []

	# Display fields that core `get_job_cards()` also sets.
	time_logs = get_time_logs(names)
	allow_excess_transfer = frappe.db.get_single_value(
		"Manufacturing Settings", "job_card_excess_transfer"
	)
	user_employee = frappe.db.get_value("Employee", {"user_id": frappe.session.user}, "name")

	for d in data:
		if d.get("status") == "Open":
			d["status"] = "Not Started"

		item_code = d.get("finished_good") or d.get("production_item")
		d["fg_uom"] = (
			frappe.get_cached_value("Item", item_code, "stock_uom") if item_code else None
		)
		d["status_colour"] = get_status_color(d.get("status"))
		d["job_card_link"] = (
			f'<a class="ellipsis" data-doctype="Job Card" data-name="{d.name}"'
			f' href="/app/job-card/{d.name}" title="" data-original-title="{d.name}">{d.name}</a>'
		)
		d["operation_link"] = (
			f'<a class="ellipsis" data-doctype="Operation" data-name="{d.operation}"'
			f' href="/app/operation/{d.operation}" title="" data-original-title="{d.operation}">{d.operation}</a>'
		)
		d["work_order_link"] = get_link_to_form("Work Order", d.work_order)
		d["time_logs"] = time_logs.get(d.name, [])
		d["make_material_request"] = (
			flt(d.get("for_quantity")) > flt(d.get("transferred_qty")) or bool(allow_excess_transfer)
		)
		d["user_employee"] = user_employee

	pdf_map = get_pdf_files_batch(data)
	for d in data:
		d["pdf_files"] = pdf_map.get(d.name, [])

	downtime_map = _open_downtime_map(names)
	last_pause_map = _last_pause_map(names)
	for d in data:
		downtime = downtime_map.get(d.name)
		# An "On Hold" Job Card can outlive its Downtime Entry: the entry is
		# closed automatically as soon as another job starts on the same
		# workstation. Keep showing where/why the job was last paused instead
		# of leaving the reason column empty.
		if not downtime and d.get("status") == "On Hold":
			downtime = last_pause_map.get(d.name)
			# A card can be put on hold from the plain Job Card form, which
			# records no reason. Say so explicitly instead of showing an empty
			# slot that looks like a rendering fault.
			if not downtime:
				downtime = {
					"name": "",
					"link": "",
					"durma_kodu": "",
					"remarks": "",
					"is_open": False,
					"from_time": "",
					"missing": True,
				}
		d["downtime"] = downtime

	# Ordering: Work In Progress -> On Hold -> Not Started (then any other
	# status); within each group the core ordering (expected_start_date,
	# expected_end_date) is kept via Python's stable sort. get_job_cards()
	# renames "Open" to "Not Started" for display, so both are listed.
	data.sort(
		key=lambda d: {"Work In Progress": 0, "On Hold": 1}.get(
			d.get("status"), 2 if d.get("status") in ("Not Started", "Open") else 3
		)
	)

	# Apply the (generous) safety ceiling only after the status ordering so an
	# in-progress card is never cut off by a smaller page size.
	if limit:
		data = data[:limit]

	return data


def _open_downtime_map(job_card_names):
	"""Open Downtime Entries (`to_time` not set) keyed by Job Card name.

	Returns {job_card: {"durma_kodu": ..., "remarks": ...}} for Job Cards that
	currently have a paused/open Downtime Entry on sites where the custom
	fields exist (erbend); empty dict elsewhere.
	"""
	if not job_card_names or not frappe.db.exists("DocType", "Downtime Entry"):
		return {}

	meta = frappe.get_meta("Downtime Entry")
	if not meta.has_field("custom_job_card"):
		return {}

	fields = ["custom_job_card", "remarks", "name", "from_time"]
	if meta.has_field("custom_durma_kodu"):
		fields.append("custom_durma_kodu")

	rows = frappe.get_all(
		"Downtime Entry",
		filters={"custom_job_card": ["in", job_card_names], "to_time": ["is", "not set"]},
		fields=fields,
		order_by="creation desc",
	)

	out = {}
	for row in rows:
		# keep the most recent open entry per Job Card
		out.setdefault(
			row.custom_job_card,
			{
				"name": row.name,
				"link": get_link_to_form("Downtime Entry", row.name),
				"durma_kodu": row.get("custom_durma_kodu") or "",
				"remarks": row.remarks or "",
				"is_open": True,
				"from_time": str(row.get("from_time") or ""),
			},
		)
	return out


def _last_pause_map(job_card_names):
	"""Last recorded stop **and Downtime Entry** of each Job Card.

	Downtime Entries are closed when production resumes (or right away for a
	shift-end code with automatic closing), so a Job Card that is still
	``On Hold`` may no longer have an *open* entry. The pause reason and the
	operator's note are kept on the Job Card Time Log, and the Downtime Entry ID
	is recovered from the entry that was created at that pause, so the
	Workstation card keeps showing the reference of the recorded stop.

	``make_time_log`` appends an empty time log row when a pause closes the
	running one, so the *last* row of a card is usually blank. Reading only that
	row hid the reason of every paused card whose child table still carried the
	placeholder row; the newest row that actually holds a code or a note wins.
	"""
	if not job_card_names:
		return {}

	log_meta = frappe.get_meta("Job Card Time Log")
	fields = ["parent", "idx", "from_time", "to_time", "durma_nedeni", "creation"]
	for field in ("custom_table_durma_kodu", "durma_kodu", "aciklama_operasyon"):
		if log_meta.has_field(field):
			fields.append(field)

	rows = frappe.get_all(
		"Job Card Time Log",
		filters={"parent": ["in", job_card_names]},
		fields=fields,
		order_by="parent asc, idx asc, creation asc",
	)

	# Bir kartın birden çok duruş kaydı olabilir. Öncelik gerçek duruşlarda
	# (`durma_nedeni = "Duruş"`); yoksa kodu olan herhangi bir satıra düşeriz
	# (ör. eski kayıtlarda `durma_nedeni` boş bırakılmış olabilir).
	stops = {}
	fallbacks = {}
	for row in rows:
		code = row.get("custom_table_durma_kodu") or row.get("durma_kodu") or ""
		remarks = (row.get("aciklama_operasyon") or "").strip()
		if not code and not remarks:
			# Blank placeholder row, or a plain working row: not a stop record.
			continue

		entry = {
			"name": "",
			"link": "",
			"durma_kodu": code or (row.get("durma_nedeni") or ""),
			"remarks": remarks,
			"is_open": False,
			"from_time": str(row.get("to_time") or row.get("from_time") or ""),
		}
		fallbacks[row.parent] = entry
		if (row.get("durma_nedeni") or "") == "Duruş":
			stops[row.parent] = entry

	pauses = {**fallbacks, **stops}
	if not pauses:
		return {}

	downtime_names = _match_downtime_entries(pauses)
	for job_card, downtime_name in downtime_names.items():
		entry = pauses.get(job_card)
		if entry and downtime_name:
			entry["name"] = downtime_name
			entry["link"] = get_link_to_form("Downtime Entry", downtime_name)

	return pauses


# A pause writes the Downtime Entry with ``from_time`` equal to the end of the
# closing time log. A couple of minutes of tolerance covers entries that were
# created/edited by hand afterwards.
DOWNTIME_MATCH_TOLERANCE_MINUTES = 5


def _match_downtime_entries(pauses):
	"""Downtime Entry of each pause, matched by Job Card and pause time.

	``pauses`` is the {job_card: {"from_time": ...}} mapping built by
	``_last_pause_map``. Returns {job_card: downtime_entry_name}. Entries that
	belong to the Job Card but were recorded at a very different time (a manual
	entry, an older pause) are ignored instead of showing a wrong ID.
	"""
	if not frappe.db.exists("DocType", "Downtime Entry"):
		return {}

	meta = frappe.get_meta("Downtime Entry")
	if not meta.has_field("custom_job_card"):
		return {}

	rows = frappe.get_all(
		"Downtime Entry",
		filters={
			"custom_job_card": ["in", list(pauses.keys())],
			"docstatus": ["<", 2],
		},
		fields=["name", "custom_job_card", "from_time"],
		order_by="from_time desc",
	)
	if not rows:
		return {}

	# best candidate per Job Card: the entry closest to that pause time
	out = {}
	best_delta = {}
	tolerance = timedelta(minutes=DOWNTIME_MATCH_TOLERANCE_MINUTES)
	for row in rows:
		entry = pauses.get(row.custom_job_card)
		if not entry:
			continue
		try:
			pause_at = get_datetime(entry["from_time"])
			entry_at = get_datetime(row.from_time)
		except Exception:
			continue
		delta = abs(entry_at - pause_at)
		if delta > tolerance:
			continue
		if row.custom_job_card in best_delta and best_delta[row.custom_job_card] <= delta:
			continue
		best_delta[row.custom_job_card] = delta
		out[row.custom_job_card] = row.name

	return out



# ---------------------------------------------------------------------------
# Live "Workstations currently down" feed.
#
# Powers the Canli Durma Panosu (Desk page + full-screen web page). A
# workstation is considered to be *in downtime* while it has an open Downtime
# Entry (`to_time` not set, not cancelled).
# ---------------------------------------------------------------------------


def _workstation_filters(plant_floor=None, status=None):
	"""Common Workstation filters for the live board (optional Plant Floor)."""
	filters = {}
	if plant_floor:
		filters["plant_floor"] = plant_floor
	if status:
		filters["status"] = status
	return filters


@frappe.whitelist()
def get_plant_floors():
	"""Plant Floor (Bölüm) options that are assigned to at least one workstation.

	Used by the live board filter. Empty/NULL assignments are ignored, and the
	list is ordered by name so the dropdown stays stable.
	"""
	rows = frappe.get_list(
		"Workstation",
		fields=["plant_floor"],
		distinct=True,
		order_by="plant_floor asc",
		limit_page_length=0,
	)
	return sorted({row.plant_floor for row in rows if row.plant_floor})


@frappe.whitelist()
def get_active_downtimes(plant_floor=None):
	"""Workstations that are currently in downtime, longest stop first.

	Reads the `Downtime Entry` table (the feature is provisioned on
	erbend.herdem.com only, so this returns an empty list elsewhere).

	Each row contains everything the dashboard needs:

		name               Downtime Entry name
		workstation        Workstation name
		workstation_name   Workstation display name
		plant_floor        Workstation Plant Floor (Bölüm)
		status             Workstation.status (Production / Off / ...)
		image              Workstation "off" status image (fallback: "on")
		from_time          stop timestamp (raw)
		from_time_display  stop timestamp formatted for display
		elapsed_seconds    seconds since the stop (server clock)
		durma_kodu         downtime code (custom_durma_kodu)
		remarks            note entered when the workstation was paused
		operator           Employee id of the operator
		operator_name      Employee full name
		job_card           Job Card that was paused
		work_order         Work Order that was paused
		item               product name of the paused Job Card
	"""
	from frappe.utils import format_datetime, get_datetime, now_datetime

	if not frappe.db.exists("DocType", "Downtime Entry"):
		return []

	meta = frappe.get_meta("Downtime Entry")
	if not meta.has_field("custom_job_card"):
		# Downtime feature not provisioned on this site.
		return []

	fields = ["name", "workstation", "operator", "from_time", "remarks"]
	for field in (
		"custom_durma_kodu",
		"custom_job_card",
		"custom_work_order",
		"custom_malzeme_adı",
		"custom_malzemeürünler",
		"custom_planli_durus",
	):
		if meta.has_field(field):
			fields.append(field)

	rows = frappe.get_all(
		"Downtime Entry",
		filters={"to_time": ["is", "not set"], "docstatus": ["<", 2]},
		fields=fields,
		order_by="from_time desc",
	)
	if not rows:
		return []

	# Keep only the most recent open entry per workstation (an older open
	# entry that was never closed must not show a stale, huge duration).
	latest = {}
	for row in rows:
		latest.setdefault(row.workstation, row)
	rows = list(latest.values())

	# A workstation that is producing right now cannot be in downtime. This
	# guards the board against any open Downtime Entry that was left behind
	# (e.g. work was started on another Job Card instead of using Resume).
	from herdem_manufacturing.overrides.workstation import get_producing_workstations

	producing = get_producing_workstations()
	if producing:
		rows = [r for r in rows if r.workstation not in producing]
	if not rows:
		return []

	ws_names = [r.workstation for r in rows if r.workstation]
	ws_info = {}
	if ws_names:
		ws_info = {
			w.name: w
			for w in frappe.get_all(
				"Workstation",
				filters={"name": ["in", ws_names]},
				fields=[
					"name",
					"workstation_name",
					"plant_floor",
					"status",
					"on_status_image",
					"off_status_image",
				],
			)
		}

	if plant_floor:
		rows = [
			r for r in rows if (ws_info.get(r.workstation) or {}).get("plant_floor") == plant_floor
		]
		if not rows:
			return []

	operator_ids = list({r.operator for r in rows if r.operator})
	operator_names = {}
	if operator_ids:
		operator_names = {
			e.name: e.employee_name
			for e in frappe.get_all(
				"Employee",
				filters={"name": ["in", operator_ids]},
				fields=["name", "employee_name"],
			)
		}

	now = now_datetime()
	from herdem_manufacturing import vardiya

	book = vardiya.ShiftBook()
	out = []
	for r in rows:
		ws = ws_info.get(r.workstation) or {}
		from_dt = get_datetime(r.from_time) if r.from_time else now
		elapsed = int((now - from_dt).total_seconds())
		window = book.window_at(r.workstation, from_dt) if r.workstation else None

		out.append(
			{
				"name": r.name,
				"workstation": r.workstation,
				"workstation_name": ws.get("workstation_name") or r.workstation,
				"plant_floor": ws.get("plant_floor") or "",
				"status": ws.get("status"),
				"image": ws.get("off_status_image") or ws.get("on_status_image") or "",
				"from_time": str(r.from_time or ""),
				"from_time_display": format_datetime(from_dt, "dd-MM-yyyy HH:mm:ss"),
				"elapsed_seconds": max(elapsed, 0),
				"durma_kodu": r.get("custom_durma_kodu") or "",
				"remarks": r.remarks or "",
				"operator": r.operator or "",
				"operator_name": operator_names.get(r.operator) or "",
				"job_card": r.get("custom_job_card") or "",
				"work_order": r.get("custom_work_order") or "",
				"item": r.get("custom_malzeme_adı") or r.get("custom_malzemeürünler") or "",
				"planli": int(r.get("custom_planli_durus") or 0),
				"vardiya": window["name"] if window else "",
				"vardiya_disi": 0 if window else 1,
			}
		)

	out.sort(key=lambda d: d["elapsed_seconds"], reverse=True)
	return out


def _active_downtime_count(plant_floor=None):
	"""Number of workstations the live board would show as stopped.

	Mirrors ``get_active_downtimes``: the latest open entry per workstation,
	ignoring workstations that are producing right now. Kept lightweight so the
	header counters can be refreshed without building the full board payload.
	"""
	if not frappe.db.exists("DocType", "Downtime Entry"):
		return 0
	if not frappe.get_meta("Downtime Entry").has_field("custom_job_card"):
		# Downtime feature not provisioned on this site.
		return 0

	rows = frappe.get_all(
		"Downtime Entry",
		filters={"to_time": ["is", "not set"], "docstatus": ["<", 2]},
		fields=["workstation"],
		order_by="from_time desc",
	)
	if not rows:
		return 0

	latest = {}
	for row in rows:
		latest.setdefault(row.workstation, row)

	from herdem_manufacturing.overrides.workstation import get_producing_workstations

	producing = get_producing_workstations()
	names = [ws for ws in latest if ws and ws not in producing]

	if plant_floor and names:
		names = frappe.get_all(
			"Workstation",
			filters={"name": ["in", names], "plant_floor": plant_floor},
			pluck="name",
		)
	return len(names)


@frappe.whitelist()
def get_workstation_status_counts(plant_floor=None):
	"""Workstation counts by status for the live board header.

	``Down`` is the number of workstations with an open Downtime Entry; ``Idle``
	machines are not producing but have no downtime record, so they must not be
	counted as stopped. When ``plant_floor`` is given, only that section is
	counted (used for the filtered tab counters).
	"""
	counts = {}
	for row in frappe.get_list(
		"Workstation",
		filters=_workstation_filters(plant_floor),
		fields=["status"],
		limit_page_length=0,
	):
		status = row.get("status") or "Unknown"
		counts[status] = counts.get(status, 0) + 1
	counts["Down"] = _active_downtime_count(plant_floor)
	return counts


@frappe.whitelist()
def get_idle_workstations(plant_floor=None):
	"""Idle workstations with their last job, for the "Boşta" board tab."""
	from frappe.utils import format_datetime, get_datetime, now_datetime

	workstations = frappe.get_list(
		"Workstation",
		filters=_workstation_filters(plant_floor, "Idle"),
		fields=["name", "workstation_name", "plant_floor", "workstation_type"],
		order_by="plant_floor asc, name asc",
		limit_page_length=0,
	)
	if not workstations:
		return []

	names = [w.name for w in workstations]
	placeholders = ", ".join(["%s"] * len(names))
	rows = frappe.db.sql(
		f"""
		SELECT workstation, name, work_order, production_item, item_name, status,
		       actual_end_date, modified
		FROM (
			SELECT jc.workstation, jc.name, jc.work_order, jc.production_item,
			       jc.item_name, jc.status, jc.actual_end_date, jc.modified,
			       ROW_NUMBER() OVER (
			           PARTITION BY jc.workstation ORDER BY jc.modified DESC
			       ) AS rn
			FROM `tabJob Card` jc
			WHERE jc.docstatus < 2 AND jc.workstation IN ({placeholders})
		) latest
		WHERE latest.rn = 1
		""",
		names,
		as_dict=True,
	)
	by_workstation = {row.get("workstation"): row for row in rows}

	# Operator of the last time log of each job card.
	job_cards = [row.get("name") for row in rows]
	log_map = {}
	if job_cards:
		logs = frappe.get_all(
			"Job Card Time Log",
			filters={"parent": ["in", job_cards]},
			fields=["parent", "employee", "from_time", "to_time"],
			order_by="parent asc, idx desc",
		)
		for log in logs:
			log_map.setdefault(log.get("parent"), log)

	employee_names = {}
	employee_ids = list({log.get("employee") for log in log_map.values() if log.get("employee")})
	if employee_ids:
		employee_names = {
			e.name: e.employee_name
			for e in frappe.get_all(
				"Employee",
				filters={"name": ["in", employee_ids]},
				fields=["name", "employee_name"],
			)
		}

	now = now_datetime()
	out = []
	for ws in workstations:
		jc = by_workstation.get(ws.name)
		log = log_map.get(jc.get("name")) if jc else None

		last_activity = None
		if jc:
			last_activity = jc.get("actual_end_date") or jc.get("modified")
		last_dt = get_datetime(last_activity) if last_activity else None

		out.append(
			{
				"workstation": ws.name,
				"workstation_name": ws.workstation_name or ws.name,
				"plant_floor": ws.plant_floor or "",
				"workstation_type": ws.workstation_type or "",
				"status": "Idle",
				"last_job_card": jc.get("name") if jc else "",
				"last_work_order": jc.get("work_order") if jc else "",
				"last_job_status": jc.get("status") if jc else "",
				"item": (jc.get("item_name") or jc.get("production_item")) if jc else "",
				"operator": (log.get("employee") if log else "") or "",
				"operator_name": employee_names.get(log.get("employee") if log else "") or "",
				"last_activity": str(last_dt or ""),
				"last_activity_display": format_datetime(last_dt, "dd-MM-yyyy HH:mm")
				if last_dt
				else "",
				"idle_seconds": max(int((now - last_dt).total_seconds()), 0) if last_dt else None,
			}
		)

	# Longest idle first; workstations without a job go last.
	out.sort(key=lambda d: (d["idle_seconds"] is None, -(d["idle_seconds"] or 0)))
	return out


@frappe.whitelist()
def get_producing_workstations_detail(plant_floor=None):
	"""Machines currently producing, with their running job and operator."""
	from frappe.utils import format_datetime, get_datetime, now_datetime

	open_logs = frappe.get_all(
		"Job Card Time Log",
		filters={"from_time": ["is", "set"], "to_time": ["is", "not set"]},
		fields=["parent", "employee", "from_time"],
		order_by="parent asc, from_time asc",
	)
	if not open_logs:
		return []

	log_map = {}
	for log in open_logs:
		log_map.setdefault(log.get("parent"), []).append(log)

	jobs = frappe.get_all(
		"Job Card",
		filters={
			"name": ["in", list(log_map)],
			"docstatus": ["<", 2],
			"status": "Work In Progress",
			"workstation": ["is", "set"],
		},
		fields=[
			"name",
			"workstation",
			"work_order",
			"production_item",
			"item_name",
			"operation",
			"for_quantity",
			"total_completed_qty",
			"transferred_qty",
			"project",
			"expected_end_date",
		],
	)
	if not jobs:
		return []

	workstation_names = list({job.get("workstation") for job in jobs if job.get("workstation")})
	workstations = {
		row.name: row
		for row in frappe.get_all(
			"Workstation",
			filters={"name": ["in", workstation_names]},
			fields=["name", "workstation_name", "plant_floor", "workstation_type"],
		)
	}

	if plant_floor:
		jobs = [
			job
			for job in jobs
			if (workstations.get(job.get("workstation")) or {}).get("plant_floor") == plant_floor
		]
		if not jobs:
			return []

	work_order_names = list({job.get("work_order") for job in jobs if job.get("work_order")})
	work_orders = {}
	if work_order_names:
		work_orders = {
			row.name: row
			for row in frappe.get_all(
				"Work Order",
				filters={"name": ["in", work_order_names]},
				fields=["name", "sales_order", "project", "item_name"],
			)
		}

	employee_ids = list(
		{
			log.get("employee")
			for logs in log_map.values()
			for log in logs
			if log.get("employee")
		}
	)
	employee_names = {}
	if employee_ids:
		employee_names = {
			row.name: row.employee_name
			for row in frappe.get_all(
				"Employee",
				filters={"name": ["in", employee_ids]},
				fields=["name", "employee_name"],
			)
		}

	now = now_datetime()
	out = []
	for job in jobs:
		logs = log_map.get(job.get("name")) or []
		start_times = [get_datetime(log.get("from_time")) for log in logs if log.get("from_time")]
		start = min(start_times) if start_times else None

		operators = []
		for log in logs:
			name = employee_names.get(log.get("employee")) or log.get("employee")
			if name and name not in operators:
				operators.append(name)

		ws = workstations.get(job.get("workstation")) or {}
		wo = work_orders.get(job.get("work_order")) or {}
		expected_end = job.get("expected_end_date")

		out.append(
			{
				"workstation": job.get("workstation"),
				"workstation_name": ws.get("workstation_name") or job.get("workstation"),
				"plant_floor": ws.get("plant_floor") or "",
				"workstation_type": ws.get("workstation_type") or "",
				"status": "Production",
				"job_card": job.get("name"),
				"work_order": job.get("work_order") or "",
				"sales_order": wo.get("sales_order") or "",
				"project": job.get("project") or wo.get("project") or "",
				"item": job.get("item_name") or wo.get("item_name") or job.get("production_item") or "",
				"item_code": job.get("production_item") or "",
				"operation": job.get("operation") or "",
				"operators": operators,
				"operator": ", ".join(operators),
				"from_time": str(start or ""),
				"from_time_display": format_datetime(start, "dd-MM-yyyy HH:mm") if start else "",
				"elapsed_seconds": max(int((now - start).total_seconds()), 0) if start else 0,
				"for_quantity": job.get("for_quantity") or 0,
				"completed_qty": job.get("total_completed_qty") or 0,
				"transferred_qty": job.get("transferred_qty") or 0,
				"expected_end_date": str(expected_end or ""),
				"expected_end_display": format_datetime(expected_end, "dd-MM-yyyy HH:mm")
				if expected_end
				else "",
			}
		)

	out.sort(key=lambda d: -(d["elapsed_seconds"] or 0))
	return out


# ---------------------------------------------------------------------------
# Dashboard Number Cards (type = "Custom"): the widget renders the returned
# value as-is, so we can show the unit next to the number ("12,5 saat").
# ---------------------------------------------------------------------------


def _total_downtime_hours(period):
	"""Total downtime (hours) for "month" or "year" as a formatted string."""
	from frappe.utils import flt, get_first_day, getdate

	if not frappe.db.exists("DocType", "Downtime Entry") or not frappe.get_meta(
		"Downtime Entry"
	).has_field("custom_durma_saati"):
		return "0 saat"

	today = getdate()
	if period == "month":
		start = get_first_day(today)
	else:
		start = getdate(f"{today.year}-01-01")

	hours = frappe.db.sql(
		"""
		SELECT IFNULL(SUM(custom_durma_saati), 0)
		FROM `tabDowntime Entry`
		WHERE docstatus < 2 AND from_time >= %s
		""",
		(start,),
	)[0][0]

	formatted = frappe.format(flt(hours, 1), {"fieldtype": "Float", "precision": 1})
	return f"{formatted} saat"


@frappe.whitelist()
def get_downtime_hours_this_month(filters=None):
	return _total_downtime_hours("month")


@frappe.whitelist()
def get_downtime_hours_this_year(filters=None):
	return _total_downtime_hours("year")


# ---------------------------------------------------------------------------
# Verimlilik (OEE) Number Cards: "Bu Ay ..." göstergeleri.
# Hesaplama herdem_manufacturing/oee.py ile yapılır (Pazartesi-Cuma x 8 saat).
# ---------------------------------------------------------------------------


def _oee_card(field, period="month"):
	from frappe.utils import flt, get_first_day, getdate

	from herdem_manufacturing import oee

	if not oee.is_enabled():
		return "-"

	today = getdate()
	start = get_first_day(today) if period == "month" else getdate(f"{today.year}-01-01")
	row = oee.summary({"from_date": str(start), "to_date": str(today)})

	value = row.get(field)
	if value is None:
		return "-"
	return f"{frappe.format(flt(value, 1), {'fieldtype': 'Float', 'precision': 1})}%"


@frappe.whitelist()
def get_oee_this_month(filters=None):
	return _oee_card("oee")


@frappe.whitelist()
def get_availability_this_month(filters=None):
	return _oee_card("availability")


@frappe.whitelist()
def get_performance_this_month(filters=None):
	return _oee_card("performance")


# ---------------------------------------------------------------------------
# Ad-hoc / off-plan work: "Fason İşlem" (parts brought from outside) and
# "Acil İşlem" (internal emergency jobs).
#
# Each type is a dedicated (non-stock) item, so the job shows up as its own
# product on the live downtime board and in the analysis reports. A Work Order
# + Job Card is opened on the chosen workstation, and the operator then uses the
# normal Start / Pause / Resume flow. See setup.ensure_adhoc_job_setup.
# ---------------------------------------------------------------------------

ADHOC_JOB_ITEMS = {
	"Fason İşlem": "FASON İŞLEM",
	"Acil İşlem": "ACİL İŞLEM",
}


@frappe.whitelist()
def get_adhoc_parca_items(*args, **kwargs):
	"""Item options for the "Parça / İş" link of the ad-hoc dialog.

	Frappe's link search calls a custom query with six POSITIONAL arguments::

	    (doctype, txt, searchfield, start, page_len, filters)

	plus keyword extras (`as_dict`, `reference_doctype`, `link_fieldname`, ...).
	The parameters are unpacked from ``*args`` instead of being declared one by
	one: a declared signature that does not match the caller raises
	``TypeError: takes from 0 to 2 positional arguments but 6 were given`` and
	breaks the whole link field. Accepting ``*args`` keeps the field working
	whatever argument style the running Frappe build uses.

	The return value must be a list of ``[value, description]`` pairs, which is
	what Frappe's autosuggest expects from a custom query.

	The two pseudo-items that *represent* off-plan work ("FASON İŞLEM",
	"ACİL İŞLEM") and the BOM placeholder are excluded: the operator picks the
	real part being machined.
	"""
	from herdem_manufacturing.setup import ADHOC_INPUT_ITEM

	positional = ("doctype", "txt", "searchfield", "start", "page_len", "filters")
	params = dict(zip(positional, args))
	params.update({key: value for key, value in kwargs.items() if value is not None})

	search_txt = str(params.get("txt") or "").strip()
	start = cint(params.get("start"))
	page_len = cint(params.get("page_len")) or 20

	# `filters` arrives as a JSON string from the HTTP layer.
	link_filters = params.get("filters")
	if isinstance(link_filters, str) and link_filters.strip():
		link_filters = frappe.parse_json(link_filters)
	link_filters = link_filters if isinstance(link_filters, dict) else {}

	excluded = list(ADHOC_JOB_ITEMS.values()) + [ADHOC_INPUT_ITEM]
	filters = {"disabled": 0, "name": ["not in", excluded]}

	# A caller-supplied `name` filter narrows the list further (still without
	# ever leaking the pseudo-items).
	if link_filters.get("name"):
		filters["name"] = link_filters["name"]

	or_filters = None
	if search_txt:
		or_filters = [
			["Item", "name", "like", f"%{search_txt}%"],
			["Item", "item_name", "like", f"%{search_txt}%"],
		]

	rows = frappe.get_list(
		"Item",
		filters=filters,
		or_filters=or_filters,
		fields=["name", "item_name"],
		order_by="name asc",
		limit_start=start,
		limit_page_length=page_len,
	)

	return [[row["name"], row.get("item_name") or row["name"]] for row in rows]


def _resolve_adhoc_parca(parca_item=None, parca=None):
	"""Return ``(item_code, display_text)`` for the "Parça / İş" field.

	The operator selects a real Item; the Work Order stores both the link and
	the human readable "<kod> - <ad>" text that is shown on the Workstation
	card. Old callers that only send the free-text `parca` keep working: if it
	happens to be an Item code it is linked, otherwise the text is stored as-is.
	"""
	item_code = (parca_item or "").strip() or None
	text = (parca or "").strip() or None

	if not item_code and text and frappe.db.exists("Item", text):
		item_code = text

	if not item_code:
		return None, text

	if not frappe.db.exists("Item", item_code):
		frappe.throw(frappe._("Parça / İş malzemesi bulunamadı: {0}").format(item_code))

	item_name = frappe.db.get_value("Item", item_code, "item_name") or item_code
	return item_code, f"{item_code} - {item_name}"


# A repeated submit of the same dialog (double click, browser retry) must not
# open a duplicate pair. The window is intentionally short: doing the same part
# twice on the same machine a few minutes later is still allowed.
ADHOC_DUPLICATE_WINDOW_MINUTES = 3


def _find_recent_adhoc_job(workstation, islem_tipi, parca_item, parca_text, qty):
	"""Return an existing identical ad-hoc job created moments ago, if any.

	A Work Order + its Job Card are created together and the operator has to
	press Start afterwards, so an untouched order that appeared in the last
	few minutes for the exact same workstation / type / part / quantity is a
	duplicate of the same click, not a second job.
	"""
	from frappe.utils import add_to_date, now_datetime

	cutoff = add_to_date(now_datetime(), minutes=-ADHOC_DUPLICATE_WINDOW_MINUTES)

	rows = frappe.get_all(
		"Work Order",
		filters={
			"production_item": ADHOC_JOB_ITEMS.get(islem_tipi),
			"docstatus": 1,
			"creation": [">=", cutoff],
			"status": ["not in", ["Completed", "Closed", "Stopped"]],
		},
		fields=["name", "qty", "custom_parca_item", "custom_parca", "custom_islem_tipi"],
		order_by="creation desc",
		limit=5,
	)

	for row in rows:
		if (row.custom_parca_item or "") != (parca_item or ""):
			continue
		if (row.custom_parca or "") and (row.custom_parca or "") != (parca_text or ""):
			continue
		if row.custom_islem_tipi and row.custom_islem_tipi != islem_tipi:
			continue
		if flt(row.qty) != flt(qty):
			continue

		# Same workstation? The operation row holds it.
		if not frappe.db.exists(
			"Work Order Operation", {"parent": row.name, "workstation": workstation}
		):
			continue

		job_card = frappe.db.get_value(
			"Job Card",
			{"work_order": row.name, "docstatus": ["<", 2]},
			"name",
			order_by="creation asc",
		)
		if not job_card:
			continue

		frappe.msgprint(
			frappe._(
				"Bu iş emri az önce oluşturulmuş: {0} / {1}. Aynı iş için ikinci bir "
				"iş emri açılmadı."
			).format(row.name, job_card),
			title=frappe._("Zaten oluşturuldu"),
			indicator="orange",
		)
		return {"work_order": row.name, "job_card": job_card, "duplicate": True}

	return None


@frappe.whitelist()
def create_adhoc_job(
	workstation,
	islem_tipi,
	parca=None,
	qty=1,
	operation=None,
	musteri_tedarikci=None,
	gelen_parca=None,
	ilgili_uretim_emri=None,
	ilgili_is_emri=None,
	aciklama=None,
	isteyen=None,
	parca_item=None,
):
	"""Open a "Fason İşlem" / "Acil İşlem" Work Order + Job Card on a workstation.

	Returns ``{"work_order": ..., "job_card": ...}``.
	"""
	from frappe.utils import flt

	msg = frappe._

	item_code = ADHOC_JOB_ITEMS.get(islem_tipi)
	if not item_code:
		frappe.throw(msg("Geçersiz işlem tipi: {0}").format(islem_tipi))
	if frappe.session.user == "Guest" or not frappe.has_permission("Workstation", "read"):
		frappe.throw(msg("Yetkiniz yok"), frappe.PermissionError)
	if not frappe.db.exists("Workstation", workstation):
		frappe.throw(msg("İş istasyonu bulunamadı: {0}").format(workstation))
	if not operation or not frappe.db.exists("Operation", operation):
		frappe.throw(msg("Operasyon gerekli"))
	if not frappe.db.exists("Item", item_code):
		frappe.throw(msg("{0} ürünü tanımlı değil").format(item_code))

	bom = frappe.db.get_value(
		"BOM", {"item": item_code, "is_active": 1, "is_default": 1, "docstatus": 1}, "name"
	)
	if not bom:
		frappe.throw(msg("{0} için aktif BOM bulunamadı").format(item_code))

	qty = flt(qty) or 1
	company = (
		frappe.db.get_single_value("Global Defaults", "default_company")
		or frappe.defaults.get_global_default("company")
		or frappe.db.get_value("Company", {}, "name")
	)

	parca_item, parca_text = _resolve_adhoc_parca(parca_item=parca_item, parca=parca)
	if not parca_text:
		frappe.throw(msg("Parça / İş seçmelisiniz"))

	# Idempotency guard: a double-clicked "Oluştur" (or a retried request) must
	# not open a second identical Work Order + Job Card. Only a very recent,
	# still untouched order for the same workstation/type/part is reused.
	existing = _find_recent_adhoc_job(
		workstation=workstation,
		islem_tipi=islem_tipi,
		parca_item=parca_item,
		parca_text=parca_text,
		qty=qty,
	)
	if existing:
		return existing

	wo = frappe.new_doc("Work Order")
	wo.company = company
	wo.production_item = item_code
	wo.bom_no = bom
	wo.qty = qty
	# no material transfer for ad-hoc jobs (the BOM raw material is a placeholder)
	wo.skip_transfer = 1
	meta = frappe.get_meta("Work Order")
	for field, value in (
		("custom_islem_tipi", islem_tipi),
		("custom_parca_item", parca_item),
		("custom_parca", parca_text),
		("custom_isteyen", isteyen),
		("custom_musteri_tedarikci", musteri_tedarikci),
		("custom_gelen_parca", gelen_parca),
		("custom_ilgili_uretim_emri", ilgili_uretim_emri),
		("custom_ilgili_is_emri", ilgili_is_emri),
		("custom_islem_aciklama", aciklama),
	):
		if meta.has_field(field):
			wo.set(field, value)

	# operation + workstation chosen at creation time (the BOM has no operations).
	# time_in_mins is a nominal value; the real machine time comes from the Job
	# Card time logs.
	wo.append("operations", {"operation": operation, "workstation": workstation, "time_in_mins": 1})
	wo.flags.ignore_permissions = True
	wo.insert(ignore_permissions=True)
	wo.submit()

	job_card = frappe.db.get_value(
		"Job Card", {"work_order": wo.name, "docstatus": ["<", 2]}, "name", order_by="creation asc"
	)
	if not job_card:
		jc = frappe.new_doc("Job Card")
		jc.work_order = wo.name
		jc.operation = operation
		jc.workstation = workstation
		jc.company = company
		jc.production_item = item_code
		jc.for_quantity = qty
		jc.flags.ignore_permissions = True
		jc.insert(ignore_permissions=True)
		job_card = jc.name

	return {"work_order": wo.name, "job_card": job_card}


# ---------------------------------------------------------------------------
# Satınalma Siparişi onay bildirimi — WhatsApp (wa.me) köprüsü
# ---------------------------------------------------------------------------
# Meta WhatsApp Business hesabı olmadan, hazır metni WhatsApp uygulamasında
# açan bir bağlantı üretir. Gönderimi kullanıcı kendisi tetikler.
# Onay linki ERP'ye götürür; onay yine yetkilinin kendi hesabıyla verilir.
# Alıcılar `Satınalma Onay Yetkilisi` rolünden dinamik okunur.

# Onay bekleyen siparişlerin durumu tek kaynaktan okunur (workflow tanımı).
from herdem_manufacturing.overrides.purchase_order import PENDING_STATE  # noqa: E402


def _po_approvers():
	from herdem_manufacturing.overrides.purchase_order import get_approvers

	return get_approvers()


def _default_po_approver() -> str:
	"""Roldeki cep telefonu tanımlı ilk yetkiliyi seçer."""
	approvers = [row for row in _po_approvers() if row.get("mobile_no")]
	if not approvers:
		frappe.throw(
			frappe._(
				"Satınalma Onay Yetkilisi rolünde cep telefonu tanımlı etkin kullanıcı yok. "
				"Kullanıcı kaydına cep telefonu ekleyin."
			)
		)
	return approvers[0].name


def _resolve_po_approver(to_user: str | None = None) -> str:
	"""Alıcıyı doğrular; verilmemişse roldeki uygun yetkiliyi döndürür."""
	if not to_user:
		return _default_po_approver()

	if not any(row.name == to_user for row in _po_approvers()):
		frappe.throw(
			frappe._("{0} kullanıcısı Satınalma Onay Yetkilisi rolünde değil.").format(to_user),
			frappe.PermissionError,
		)
	return to_user


def _site_url() -> str:
	"""Dış bağlantılar için site adresi (her zaman https)."""
	url = frappe.utils.get_url()
	if url.startswith("http://") and not frappe.conf.get("developer_mode"):
		url = "https://" + url[len("http://") :]
	return url.rstrip("/")


def _wa_number(user: str) -> str:
	"""Kullanıcının cep numarasını wa.me biçimine çevirir (ülke kodlu, + yok)."""
	mobile = frappe.db.get_value("User", user, "mobile_no")
	if not mobile:
		frappe.throw(
			frappe._("{0} kullanıcısının cep telefonu numarası tanımlı değil.").format(user)
		)
	return "".join(ch for ch in str(mobile) if ch.isdigit())


def _ensure_po_pending_for_whatsapp(doc) -> None:
	"""WhatsApp onay isteği yalnızca gerçekten onay kuyruğundaki sipariş için.

	Onaycının listesi `Onay Bekliyor` durumunu okur; taslak bir sipariş için
	gönderilen bağlantı onaycıyı listede bulamayacağı bir kayda götürür.
	"""
	from herdem_manufacturing.overrides.purchase_order import PENDING_STATE

	if doc.docstatus == 0 and doc.get("workflow_state") == PENDING_STATE:
		return

	if doc.docstatus == 1:
		frappe.throw(frappe._("Bu sipariş zaten onaylanmış; onay isteği gönderilemez."))
	if doc.docstatus == 2:
		frappe.throw(frappe._("İptal edilmiş sipariş için onay isteği gönderilemez."))

	frappe.throw(
		frappe._(
			"WhatsApp onay isteği yalnızca '{0}' durumundaki siparişler için gönderilebilir. "
			"Önce 'Onaya Gönder' işlemini kullanın."
		).format(frappe._(PENDING_STATE))
	)


def _log_whatsapp_request(doc, to_user: str, number: str, bulk: bool = False) -> None:
	"""Activity (zaman çizelgesi) kaydı: WhatsApp ile onay istendi.

	Timeline'da görünür, kullanıcı + zaman damgası Frappe tarafından eklenir.
	"""
	user_fullname = frappe.utils.get_fullname(to_user)
	try:
		doc.add_comment(
			comment_type="Info",
			text=(
				f"WhatsApp ile onay istendi → <b>{user_fullname}</b> "
				f"(+{number}). "
				+ ("Bekleyen siparişler özeti gönderildi." if bulk else "Sipariş onay bağlantısı gönderildi.")
			),
		)
	except Exception:
		# Activity kaydı başarısız olsa bile bağlantı üretimi durmasın.
		frappe.log_error(
			title="PO WhatsApp activity kaydı başarısız",
			message=frappe.get_traceback(),
		)


@frappe.whitelist()
def get_po_approvers():
	"""WhatsApp ile onay isteği gönderilebilecek yetkililer (rolden dinamik)."""
	frappe.has_permission("Purchase Order", "read", throw=True)

	return [
		{
			"user": row.name,
			"full_name": row.get("full_name") or row.name,
			"mobile_no": row.get("mobile_no"),
			"wa_number": "".join(ch for ch in str(row.get("mobile_no")) if ch.isdigit()),
			"has_mobile": bool(row.get("mobile_no")),
		}
		for row in _po_approvers()
	]


def _parse_to_users(to_users) -> list[str]:
	"""`to_users` istemciden liste, JSON metni veya tek kullanıcı olarak gelebilir."""
	if not to_users:
		return [_default_po_approver()]

	if isinstance(to_users, str):
		try:
			parsed = frappe.parse_json(to_users)
		except Exception:
			parsed = to_users
		to_users = parsed if isinstance(parsed, (list, tuple)) else [parsed]

	if isinstance(to_users, (list, tuple)):
		users = [str(u) for u in to_users if u]
	else:
		users = [str(to_users)]

	# Sıra korunarak tekilleştir.
	return list(dict.fromkeys(users)) or [_default_po_approver()]


def _wa_link(number: str, message: str) -> str:
	from urllib.parse import quote

	return f"https://wa.me/{number}?text={quote(message)}"


def _build_po_message(doc) -> str:
	"""Tek sipariş için WhatsApp onay mesajı metni."""
	from urllib.parse import quote

	link = f"{_site_url()}/app/purchase-order/{quote(doc.name)}"

	currency = doc.get("currency") or ""
	amount = frappe.utils.fmt_money(doc.get("grand_total") or 0, currency=currency, precision=2)

	lines = [
		"Merhaba, onayınızı bekleyen satınalma siparişi var.",
		"",
		f"Sipariş: {doc.name}",
		f"Tedarikçi: {doc.get('supplier_name') or doc.get('supplier') or '-'}",
		f"Tarih: {frappe.utils.formatdate(doc.get('transaction_date'))}",
		f"Tutar: {amount}",
	]

	# Revizyon siparişinde iptal edilen eski siparişin bilgileri ve fark özeti
	# de onay mesajına eklenir.
	from herdem_manufacturing.overrides.purchase_order import get_revision_info

	revision = get_revision_info(doc)
	if revision:
		lines += [
			"",
			f"REVİZYON: {revision['source']} numaralı iptal edilen siparişin yerine oluşturuldu.",
			f"Eski sipariş: {revision['supplier'] or '-'} — {revision['date'] or '-'} — {revision['total']}",
		]
		if revision["reason"]:
			lines.append(f"Revizyon gerekçesi: {revision['reason']}")
		if revision["changes"]:
			lines.append("Değişiklikler:")
			lines += [f"- {change}" for change in revision["changes"][:10]]
			if len(revision["changes"]) > 10:
				lines.append(f"- ... ve {len(revision['changes']) - 10} değişiklik daha")

	lines += ["", f"Onaylamak için: {link}"]
	return "\n".join(lines)


def _wa_payload(to_user: str, message: str) -> dict:
	number = _wa_number(to_user)
	return {
		"user": to_user,
		"full_name": frappe.utils.get_fullname(to_user),
		"number": number,
		"url": _wa_link(number, message),
		"message": message,
	}


@frappe.whitelist()
def get_po_whatsapp_link(po_name: str, to_user: str | None = None):
	"""Onay bekleyen sipariş için wa.me bağlantısı ve mesaj metnini döndürür."""
	doc = frappe.get_doc("Purchase Order", po_name)
	doc.check_permission("read")
	_ensure_po_pending_for_whatsapp(doc)

	to_user = _resolve_po_approver(to_user)
	payload = _wa_payload(to_user, _build_po_message(doc))
	_log_whatsapp_request(doc, to_user, payload["number"])

	payload["to_user"] = to_user
	return payload


@frappe.whitelist()
def get_po_whatsapp_links(po_name: str, to_users=None):
	"""Seçilen onay yetkililerinin her biri için ayrı wa.me bağlantısı üretir."""
	doc = frappe.get_doc("Purchase Order", po_name)
	doc.check_permission("read")
	_ensure_po_pending_for_whatsapp(doc)

	users = [_resolve_po_approver(u) for u in _parse_to_users(to_users)]
	message = _build_po_message(doc)

	links = []
	for user in users:
		payload = _wa_payload(user, message)
		_log_whatsapp_request(doc, user, payload["number"])
		links.append(payload)

	return {"po_name": doc.name, "message": message, "links": links}


def _pending_po_message() -> tuple[str, int]:
	rows = frappe.get_all(
		"Purchase Order",
		filters={"docstatus": 0, "workflow_state": PENDING_STATE},
		fields=[
			"name",
			"supplier_name",
			"grand_total",
			"currency",
			"transaction_date",
			"amended_from",
		],
		order_by="transaction_date asc",
		limit_page_length=50,
	)

	site_url = _site_url()
	if not rows:
		return "Onay bekleyen satınalma siparişi yok.", 0

	lines = [f"Onay bekleyen {len(rows)} satınalma siparişi:\n"]
	for r in rows:
		amount = frappe.utils.fmt_money(r.grand_total or 0, currency=r.currency or "", precision=2)
		revision = f" (revizyon: {r.amended_from})" if r.amended_from else ""
		lines.append(f"• {r.name}{revision} — {r.supplier_name or '-'} — {amount}")
	lines.append(
		f"\nListe: {site_url}/app/purchase-order/view/list?workflow_state={PENDING_STATE}"
	)

	return "\n".join(lines), len(rows)


@frappe.whitelist()
def get_pending_po_whatsapp_link(to_user: str | None = None):
	"""Onay bekleyen tüm siparişlerin özetini tek WhatsApp mesajı olarak hazırlar."""
	frappe.has_permission("Purchase Order", "read", throw=True)

	to_user = _resolve_po_approver(to_user)
	message, count = _pending_po_message()
	payload = _wa_payload(to_user, message)

	if count:
		# Her siparişin Activity'sine "WhatsApp ile onay istendi" kaydı düş.
		for name in frappe.get_all(
			"Purchase Order",
			filters={"docstatus": 0, "workflow_state": PENDING_STATE},
			pluck="name",
			limit_page_length=50,
		):
			try:
				po = frappe.get_doc("Purchase Order", name)
				_log_whatsapp_request(po, to_user, payload["number"], bulk=True)
			except Exception:
				frappe.log_error(
					title="PO WhatsApp toplu activity kaydı başarısız",
					message=f"{name}\n{frappe.get_traceback()}",
				)

	payload.update({"count": count, "to_user": to_user})
	return payload


@frappe.whitelist()
def get_pending_po_whatsapp_links(to_users=None):
	"""Seçilen yetkililerin her biri için bekleyen siparişler özeti üretir."""
	frappe.has_permission("Purchase Order", "read", throw=True)

	users = [_resolve_po_approver(u) for u in _parse_to_users(to_users)]
	message, count = _pending_po_message()

	links = []
	for user in users:
		payload = _wa_payload(user, message)
		links.append(payload)

		if count:
			for name in frappe.get_all(
				"Purchase Order",
				filters={"docstatus": 0, "workflow_state": PENDING_STATE},
				pluck="name",
				limit_page_length=50,
			):
				try:
					po = frappe.get_doc("Purchase Order", name)
					_log_whatsapp_request(po, user, payload["number"], bulk=True)
				except Exception:
					frappe.log_error(
						title="PO WhatsApp toplu activity kaydı başarısız",
						message=f"{name}\n{frappe.get_traceback()}",
					)

	return {"message": message, "count": count, "links": links}
