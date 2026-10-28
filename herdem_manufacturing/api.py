# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt

import frappe
from frappe.utils import get_link_to_form


@frappe.whitelist()
def get_job_cards(workstation):
	"""Job cards for a workstation, enriched for display and search.

	Wraps erpnext's own `get_job_cards` so any upstream improvements are
	inherited, and additionally provides:

	* `item_name`  - product name of the Job Card / Work Order
	* `project`    - Job Card project, falling back to the Work Order project
	* `pdf_files`  - technical drawing (.pdf) attachments of the Job Card /
	  Work Order / Item, shown on the Workstation dashboard
	"""
	from erpnext.manufacturing.doctype.workstation.workstation import (
		get_job_cards as core_get_job_cards,
	)

	from herdem_manufacturing.overrides.item_pdfs import get_pdf_files_batch

	data = core_get_job_cards(workstation)
	if not data:
		return data

	names = [d.name for d in data]
	jc_info = {
		row["name"]: row
		for row in frappe.get_all(
			"Job Card",
			filters={"name": ["in", names]},
			fields=["name", "project", "item_name"],
		)
	}

	work_orders = list({d.work_order for d in data if d.work_order})
	wo_info = {}
	if work_orders:
		wo_info = {
			row["name"]: row
			for row in frappe.get_all(
				"Work Order",
				filters={"name": ["in", work_orders]},
				fields=["name", "project", "item_name", "production_item"],
			)
		}

	for d in data:
		jc = jc_info.get(d.name) or {}
		wo = wo_info.get(d.work_order) or {}

		d["item_name"] = jc.get("item_name") or wo.get("item_name") or d.get("production_item")
		d["project"] = jc.get("project") or wo.get("project")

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
		d["downtime"] = downtime

	# Ordering: Work In Progress -> On Hold -> Open (then any other status);
	# within each group the core ordering (expected_start_date,
	# expected_end_date) is kept via Python's stable sort.
	data.sort(key=lambda d: {"Work In Progress": 0, "On Hold": 1, "Open": 2}.get(d.get("status"), 3))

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

	fields = ["custom_job_card", "remarks", "name"]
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
			},
		)
	return out


def _last_pause_map(job_card_names):
	"""Last pause reason of each Job Card, from its own time logs.

	Downtime Entries are closed when production resumes, so a Job Card that is
	still ``On Hold`` may no longer have an open entry. The pause reason and
	the operator's note are kept on the Job Card Time Log, and this is what the
	Workstation card shows in that case.
	"""
	if not job_card_names:
		return {}

	log_meta = frappe.get_meta("Job Card Time Log")
	fields = ["parent", "idx", "from_time", "to_time", "durma_nedeni"]
	for field in ("custom_table_durma_kodu", "durma_kodu", "aciklama_operasyon"):
		if log_meta.has_field(field):
			fields.append(field)

	rows = frappe.get_all(
		"Job Card Time Log",
		filters={"parent": ["in", job_card_names]},
		fields=fields,
		order_by="parent asc, idx desc",
	)

	out = {}
	for row in rows:
		# keep the most recent time log only; if it is not a pause, there is
		# nothing to show for this Job Card
		if row.parent in out:
			continue
		out[row.parent] = None
		if row.get("durma_nedeni") and row.get("durma_nedeni") != "Duruş":
			continue

		code = row.get("custom_table_durma_kodu") or row.get("durma_kodu") or ""
		remarks = row.get("aciklama_operasyon") or ""
		if not code and not remarks:
			continue

		out[row.parent] = {
			"name": "",
			"link": "",
			"durma_kodu": code,
			"remarks": remarks,
			"is_open": False,
			"from_time": str(row.get("to_time") or row.get("from_time") or ""),
		}

	return {name: entry for name, entry in out.items() if entry}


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
def create_adhoc_job(
	workstation,
	islem_tipi,
	parca,
	qty=1,
	operation=None,
	musteri_tedarikci=None,
	gelen_parca=None,
	ilgili_uretim_emri=None,
	ilgili_is_emri=None,
	aciklama=None,
	isteyen=None,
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
		("custom_parca", parca),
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
