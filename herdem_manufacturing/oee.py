# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# İş merkezi verimliliği (OEE) ortak hesap modülü.
# -------------------------------------------------
# "İş Merkezi Verimlilik", "Verimlilik Trendi" ve "Verimlilik Bileşenleri"
# raporları ile OEE sayı kartları bu modülü kullanır.
#
#   Çalışma (run)     : Job Card Time Log.time_in_mins
#   Duruş             : Downtime Entry.downtime (planlı / plansız ayrımı ile)
#   Standart süre     : Work Order Operation.time_in_mins (üretime oranlanır)
#   Üretilen / Fire   : Job Card.total_completed_qty / process_loss_qty
#   Planlanan süre    : İş merkezinin vardiya tanımı (bkz. vardiya.py)
#
# Vardiya desteği
# ---------------
# Her iş merkezinin günlük planlanan süresi kendi vardiyalarından gelir:
# tek vardiya (gün içi 8 saat) veya 2-3 vardiya. Planlanan süre, vardiya
# süresinden planlı molalar düşülerek hesaplanır. Vardiya tanımı olmayan iş
# merkezleri için rapor filtresindeki "günlük çalışma saati" kullanılır.
#
# Planlı / plansız duruş
# ----------------------
# Durma Kodu'ndaki "Planlı Duruş" bayrağı Downtime Entry'ye kopyalanır.
#   * Planlı duruş (mola, planlı bakım, eğitim, vardiya sonu) üretim kaybı
#     sayılmaz; planlanan süreden düşülür.
#   * Plansız duruş (arıza, malzeme yok, personel yok ...) kullanılabilirliği
#     doğrudan düşürür.
# Vardiya dışına taşan duruş süreleri "Vardiya Dışı" olarak ayrı raporlanır ve
# OEE'ye dahil edilmez (ör. gece boyunca açık kalmış kayıt).
#
#   Net Planlanan     = Planlanan - Planlı Duruş
#   Kullanılabilirlik = min(Çalışma, Net Planlanan) / Net Planlanan
#   Performans        = Standart / Çalışma
#   Kalite            = (Üretilen - Fire) / Üretilen
#   OEE               = Kullanılabilirlik x Performans x Kalite
#
# Yalnızca erbend.herdem.com'da anlamlıdır (Downtime Entry custom alanları).

from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import add_days, add_months, cint, flt, get_datetime, getdate, now_datetime, nowdate

from herdem_manufacturing import vardiya

# Çalışma süresi bu eşiğin altındaysa (zaman kaydı tutulmamış) performans/OEE
# hesaplanmaz; "standart / sıfıra yakın süre" absürt değerler verir.
MIN_RUN_MINS = 1.0
# Vardiya tanımı olmayan iş merkezleri için yedek günlük net süre.
# Tek vardiya standardı 07:30-17:30, 60 dk mola => 9 saat.
DEFAULT_DAILY_HOURS = 9.0
# Tek bir zaman kaydı için azami süre (saat). "Unutulan" kayıtlar günler
# sürebildiği için varsayılan 24 saat ile sınırlanır.
DEFAULT_MAX_LOG_HOURS = 24.0
WEEKDAYS = (0, 1, 2, 3, 4)  # Pazartesi - Cuma


def is_enabled():
	return frappe.get_meta("Downtime Entry").has_field("custom_durma_saati")


def _has_planned_flag():
	return frappe.get_meta("Downtime Entry").has_field("custom_planli_durus")


def _as_filter_dict(filters):
	"""Filtreleri sözlüğe çevirir.

	Rapor doğrudan çağrıldığında sözlük gelir; pano grafiği (Dashboard Chart,
	chart_type=Report) üzerinden çağrıldığında ise Frappe filtre listesi
	([[doctype, fieldname, operator, value], ...]) gelebilir.
	"""
	if not filters:
		return {}
	if isinstance(filters, dict):
		return filters
	out = {}
	for spec in filters:
		if isinstance(spec, dict):
			out[spec.get("fieldname")] = spec.get("value")
		elif isinstance(spec, (list, tuple)) and len(spec) >= 4:
			out[spec[1]] = spec[3]
	return out


def normalize_filters(filters):
	filters = _as_filter_dict(filters)
	from_dt = getdate(filters.get("from_date") or add_months(nowdate(), -1))
	to_dt = getdate(filters.get("to_date") or nowdate())
	if from_dt > to_dt:
		from_dt, to_dt = to_dt, from_dt

	# Azami kayıt süresi: operatör kapatmayı unutunca tek bir zaman kaydı günler
	# sürebiliyor (ve "çalışma" süresini şişiriyor). Tek bir kayıt en fazla
	# max_log_hours saat sayılır; 0 girilirse sınır uygulanmaz.
	raw_max = filters.get("max_log_hours")
	max_log_hours = DEFAULT_MAX_LOG_HOURS if raw_max in (None, "") else flt(raw_max)

	planli = filters.get("planli_durus")
	if planli in ("", None, "Tümü"):
		planli = None
	elif str(planli).strip().lower() in ("planlı", "planli", "1"):
		planli = 1
	else:
		planli = 0

	return {
		"from_date": str(from_dt),
		"to_date": str(to_dt),
		"from_dt": from_dt,
		"to_dt": to_dt,
		"daily_hours": flt(filters.get("daily_hours")) or DEFAULT_DAILY_HOURS,
		"max_log_hours": max_log_hours,
		"max_log_mins": (max_log_hours * 60.0) if max_log_hours > 0 else 10**9,
		"workstation": filters.get("workstation") or None,
		"operation": filters.get("operation") or None,
		"include_open": 1 if cint(filters.get("include_open")) else 0,
		"planli_durus": planli,
	}


def planned_minutes(from_dt, to_dt, daily_hours):
	"""Vardiya tanımı olmayan iş merkezleri için yedek hesap (Pzt-Cum)."""
	days = 0
	day = from_dt
	while day <= to_dt:
		if day.weekday() in WEEKDAYS:
			days += 1
		day = add_days(day, 1)
	return days * flt(daily_hours) * 60.0


def _safe_ratio(numerator, denominator):
	if not denominator:
		return None
	return round(flt(numerator) / flt(denominator) * 100.0, 1)


def apply_ratios(row, planned, planned_downtime=0.0):
	run = flt(row.get("run_mins"))
	std = flt(row.get("std_mins"))
	produced = flt(row.get("produced_qty"))
	loss = flt(row.get("loss_qty"))
	planned = flt(planned)
	planned_downtime = min(flt(planned_downtime), planned)
	effective = max(planned - planned_downtime, 0.0)

	row["planned_mins"] = round(planned, 1)
	row["planned_downtime_mins"] = round(planned_downtime, 1)
	row["effective_planned_mins"] = round(effective, 1)
	# Plan üstü çalışma (vardiya dışı / fazla mesai): kullanılabilirlik %100'de
	# sınırlanır, aşan süre ayrı gösterilir (aksi hâlde OEE %100'ü aşardı).
	row["over_mins"] = round(max(run - effective, 0.0), 1)
	row["availability"] = round(min(run, effective) / effective * 100.0, 1) if effective else None
	row["quality"] = _safe_ratio(produced - loss, produced)
	# Performans da %100'de sınırlanır (standart süreden hızlı üretim OEE'yi
	# %100 üstüne taşımasın); aksi hâlde OEE 100'ü aşardı.
	performance = _safe_ratio(std, run) if run >= MIN_RUN_MINS else None
	row["performance"] = min(performance, 100.0) if performance is not None else None

	if (
		row["availability"] is not None
		and row["performance"] is not None
		and row["quality"] is not None
	):
		row["oee"] = round(row["availability"] * row["performance"] * row["quality"] / 10000.0, 1)
	else:
		row["oee"] = None
	return row


def _new_bucket(key, key_field):
	return {
		key_field: key,
		"planned_mins": 0.0,
		"planned_downtime_mins": 0.0,
		"effective_planned_mins": 0.0,
		"unplanned_downtime_mins": 0.0,
		"downtime_outside_mins": 0.0,
		"run_mins": 0.0,
		"downtime_mins": 0.0,
		"std_mins": 0.0,
		"produced_qty": 0.0,
		"loss_qty": 0.0,
		"suspicious_logs": 0,
		"clipped_mins": 0.0,
		"shift_hours": 0.0,
		"top_reason": None,
	}


# ---------------------------------------------------------------------------
# SQL (iş merkezi bazında)
# ---------------------------------------------------------------------------


def _run_rows(params, group_expr, key_alias):
	# Tek bir zaman kaydı %(max_log_mins)s dakikada kırpılır; kırpılan kısım
	# "şüpheli" olarak sayılır (operatör kapatmayı unutmuş demektir).
	return frappe.db.sql(
		f"""
		SELECT g.grp AS {key_alias},
			SUM(LEAST(g.dur, %(max_log_mins)s)) AS run_mins,
			SUM(CASE WHEN g.dur > %(max_log_mins)s THEN 1 ELSE 0 END) AS suspicious_logs,
			SUM(GREATEST(g.dur - %(max_log_mins)s, 0)) AS clipped_mins
		FROM (
			SELECT {group_expr} AS grp,
				CASE
					WHEN tl.to_time IS NOT NULL THEN
						IFNULL(NULLIF(tl.time_in_mins, 0), TIMESTAMPDIFF(MINUTE, tl.from_time, tl.to_time))
					WHEN %(include_open)s THEN TIMESTAMPDIFF(MINUTE, tl.from_time, NOW())
					ELSE 0
				END AS dur
			FROM `tabJob Card Time Log` tl
			JOIN `tabJob Card` jc ON jc.name = tl.parent
			WHERE jc.docstatus < 2
				AND IFNULL(jc.workstation, '') <> ''
				AND jc.posting_date >= %(from_date)s AND jc.posting_date <= %(to_date)s
				AND (%(workstation)s IS NULL OR jc.workstation = %(workstation)s)
				AND (%(operation)s IS NULL OR jc.operation = %(operation)s)
		) g
		GROUP BY g.grp
		""",
		params,
		as_dict=True,
	)


def _job_card_rows(params, group_expr, key_alias):
	return frappe.db.sql(
		f"""
		SELECT {group_expr} AS {key_alias},
			SUM(IFNULL(jc.total_completed_qty, 0)) AS produced_qty,
			SUM(IFNULL(jc.process_loss_qty, 0)) AS loss_qty,
			SUM(
				CASE
					WHEN IFNULL(w.qty, 0) > 0 THEN
						IFNULL(wo.time_in_mins, 0) * IFNULL(jc.total_completed_qty, 0) / w.qty
					WHEN IFNULL(jc.for_quantity, 0) > 0 THEN
						IFNULL(jc.time_required, 0) * IFNULL(jc.total_completed_qty, 0) / jc.for_quantity
					ELSE IFNULL(jc.time_required, 0)
				END
			) AS std_mins
		FROM `tabJob Card` jc
		LEFT JOIN `tabWork Order Operation` wo ON wo.name = jc.operation_id
		LEFT JOIN `tabWork Order` w ON w.name = jc.work_order
		WHERE jc.docstatus < 2
			AND IFNULL(jc.workstation, '') <> ''
			AND jc.posting_date >= %(from_date)s AND jc.posting_date <= %(to_date)s
			AND (%(workstation)s IS NULL OR jc.workstation = %(workstation)s)
			AND (%(operation)s IS NULL OR jc.operation = %(operation)s)
		GROUP BY {group_expr}
		""",
		params,
		as_dict=True,
	)


def _reason_rows(params, group_expr, key_alias):
	return frappe.db.sql(
		f"""
		SELECT {group_expr} AS {key_alias},
			IFNULL(custom_durma_kodu, IFNULL(stop_reason, %(other)s)) AS reason,
			SUM(IFNULL(custom_durma_saati, 0)) AS hours
		FROM `tabDowntime Entry`
		WHERE docstatus < 2
			AND IFNULL(workstation, '') <> ''
			AND DATE(from_time) >= %(from_date)s AND DATE(from_time) <= %(to_date)s
			AND (%(workstation)s IS NULL OR workstation = %(workstation)s)
		GROUP BY {group_expr}, reason
		ORDER BY hours DESC
		""",
		dict(params, other=_("Belirsiz")),
		as_dict=True,
	)


def _downtime_entries(params):
	"""Dönemdeki duruş kayıtları (başlangıç/bitiş ve planlı bayrağı ile)."""
	fields = ["name", "workstation", "from_time", "to_time", "downtime", "custom_durma_kodu"]
	if _has_planned_flag():
		fields.append("custom_planli_durus")

	return frappe.get_all(
		"Downtime Entry",
		filters={
			"docstatus": ["<", 2],
			"workstation": ["is", "set"],
			"from_time": ["between", [str(params["from_dt"]), f"{params['to_date']} 23:59:59"]],
		},
		fields=fields,
		order_by="from_time asc",
		limit_page_length=0,
	)


def _entry_bounds(row, include_open, now):
	start = get_datetime(row.get("from_time"))
	if row.get("to_time"):
		minutes = flt(row.get("downtime"))
		end = get_datetime(row["to_time"])
		if minutes <= 0:
			minutes = max((end - start).total_seconds() / 60.0, 0.0)
		else:
			end = start + timedelta(minutes=minutes)
		return start, end, minutes
	if include_open:
		end = now
		return start, end, max((end - start).total_seconds() / 60.0, 0.0)
	return start, start, 0.0


def _downtime_split(params):
	"""Duruşları iş merkezi ve gün bazında planlı/plansız/vardiya dışı ayırır.

	Returns (by_workstation, by_workstation_day, by_day) sözlükleri.
	"""
	by_ws = {}
	by_ws_day = {}
	by_day = {}

	if not frappe.db.exists("DocType", "Downtime Entry"):
		return by_ws, by_ws_day, by_day

	rows = _downtime_entries(params)
	if not rows:
		return by_ws, by_ws_day, by_day

	if params.get("workstation"):
		rows = [r for r in rows if r.workstation == params["workstation"]]
	if params.get("planli_durus") is not None:
		wanted = cint(params["planli_durus"])
		rows = [r for r in rows if cint(r.get("custom_planli_durus")) == wanted]

	book = vardiya.ShiftBook(params["daily_hours"])
	now = now_datetime()

	for row in rows:
		start, end, total = _entry_bounds(row, params["include_open"], now)
		if total <= 0:
			continue

		windows = book.windows(
			row.workstation, add_days(getdate(start), -1), add_days(getdate(end), 1)
		)
		within, outside = vardiya.overlap_minutes(start, end, windows)
		is_planned = bool(cint(row.get("custom_planli_durus")))

		ws_bucket = by_ws.setdefault(
			row.workstation, {"planned": 0.0, "unplanned": 0.0, "outside": 0.0, "within": 0.0}
		)
		ws_bucket["within"] += within
		ws_bucket["outside"] += outside
		ws_bucket["planned" if is_planned else "unplanned"] += within

		day_key = (row.workstation, str(getdate(start)))
		day_bucket = by_ws_day.setdefault(
			day_key, {"planned": 0.0, "unplanned": 0.0, "outside": 0.0, "within": 0.0}
		)
		day_bucket["within"] += within
		day_bucket["outside"] += outside
		day_bucket["planned" if is_planned else "unplanned"] += within

		day_total = by_day.setdefault(
			str(getdate(start)), {"planned": 0.0, "unplanned": 0.0, "outside": 0.0, "within": 0.0}
		)
		day_total["within"] += within
		day_total["outside"] += outside
		day_total["planned" if is_planned else "unplanned"] += within

	return by_ws, by_ws_day, by_day


# ---------------------------------------------------------------------------
# İş merkezi bazında satırlar
# ---------------------------------------------------------------------------


def workstation_rows(filters):
	if not is_enabled():
		return []

	params = normalize_filters(filters)
	book = vardiya.ShiftBook(params["daily_hours"])
	data = {}

	def bucket(workstation):
		return data.setdefault(workstation, _new_bucket(workstation, "workstation"))

	for r in _run_rows(params, "jc.workstation", "workstation"):
		row = bucket(r.workstation)
		row["run_mins"] = flt(r.run_mins)
		row["suspicious_logs"] = cint(r.suspicious_logs)
		row["clipped_mins"] = flt(r.clipped_mins)

	for r in _job_card_rows(params, "jc.workstation", "workstation"):
		row = bucket(r.workstation)
		row["std_mins"] = flt(r.std_mins)
		row["produced_qty"] = flt(r.produced_qty)
		row["loss_qty"] = flt(r.loss_qty)

	by_ws, _by_ws_day, _by_day = _downtime_split(params)
	for workstation, split in by_ws.items():
		row = bucket(workstation)
		row["planned_downtime_mins"] = split["planned"]
		row["unplanned_downtime_mins"] = split["unplanned"]
		row["downtime_outside_mins"] = split["outside"]
		row["downtime_mins"] = split["within"]

	for r in _reason_rows(params, "workstation", "workstation"):
		row = data.get(r.workstation)
		if row and not row["top_reason"]:
			row["top_reason"] = r.reason

	for row in data.values():
		planned = book.planned_minutes(row["workstation"], params["from_dt"], params["to_dt"])
		row["shift_hours"] = round(planned / 60.0 / _working_day_count(book, row["workstation"], params), 2) if planned else 0.0
		apply_ratios(row, planned, row["planned_downtime_mins"])

	rows = list(data.values())
	# en düşük OEE üstte (sorunlu iş merkezleri öne çıksın)
	rows.sort(
		key=lambda r: (r["oee"] is None, r["oee"] if r["oee"] is not None else 0, r["workstation"] or "")
	)
	return rows


def _working_day_count(book, workstation, params):
	from frappe.utils import getdate as _getdate

	days = 0
	day = params["from_dt"]
	while day <= params["to_dt"]:
		if day.weekday() in book.days(workstation):
			days += 1
		day = add_days(day, 1)
	return days or 1


def total_row(rows, filters):
	"""Toplam satırı: oranlar toplam sürelerden yeniden hesaplanır.

	Planlanan süre artık iş merkezi başına sabit bir değer değil, her iş
	merkezinin kendi vardiya tanımından gelir; bu yüzden satırların toplamı
	kullanılır.
	"""
	total = _new_bucket(_("TOPLAM"), "workstation")
	fields = (
		"planned_mins",
		"planned_downtime_mins",
		"unplanned_downtime_mins",
		"downtime_outside_mins",
		"downtime_mins",
		"run_mins",
		"std_mins",
		"produced_qty",
		"loss_qty",
		"clipped_mins",
	)
	for row in rows:
		for field in fields:
			total[field] += flt(row.get(field))
		total["suspicious_logs"] += cint(row.get("suspicious_logs"))

	for field in fields:
		total[field] = round(total[field], 1)
	total["top_reason"] = None
	apply_ratios(total, total["planned_mins"], total["planned_downtime_mins"])
	return total


def summary(filters):
	"""Dönem toplamı (sayı kartları için)."""
	return total_row(workstation_rows(filters), filters)


# ---------------------------------------------------------------------------
# Günlük satırlar (trend)
# ---------------------------------------------------------------------------


def daily_rows(filters):
	"""Günlük trend.

	Zaman kayıtları gerçekleştiği güne (DATE(from_time)) yazılır. Bir iş kartının
	üretilen/fire/standart toplamları, o gün harcanan çalışma süresi oranında
	günlere dağıtılır; böylece tüm süre iş kartının başlangıç gününe yığılmaz.
	Planlanan süre, o gün kaydı olan iş merkezlerinin vardiya sürelerinin
	toplamıdır.
	"""
	if not is_enabled():
		return []

	params = normalize_filters(filters)
	book = vardiya.ShiftBook(params["daily_hours"])

	logs = frappe.db.sql(
		"""
		SELECT tl.parent AS job_card,
			DATE(tl.from_time) AS day,
			jc.workstation AS workstation,
			CASE
				WHEN tl.to_time IS NOT NULL THEN
					IFNULL(NULLIF(tl.time_in_mins, 0), TIMESTAMPDIFF(MINUTE, tl.from_time, tl.to_time))
				WHEN %(include_open)s THEN TIMESTAMPDIFF(MINUTE, tl.from_time, NOW())
				ELSE 0
			END AS run_min,
			IFNULL(jc.total_completed_qty, 0) AS jc_produced,
			IFNULL(jc.process_loss_qty, 0) AS jc_loss,
			CASE
				WHEN IFNULL(w.qty, 0) > 0 THEN IFNULL(wo.time_in_mins, 0) / w.qty
				WHEN IFNULL(jc.for_quantity, 0) > 0 THEN IFNULL(jc.time_required, 0) / jc.for_quantity
				ELSE 0
			END AS std_per_unit
		FROM `tabJob Card Time Log` tl
		JOIN `tabJob Card` jc ON jc.name = tl.parent
		LEFT JOIN `tabWork Order Operation` wo ON wo.name = jc.operation_id
		LEFT JOIN `tabWork Order` w ON w.name = jc.work_order
		WHERE jc.docstatus < 2
			AND IFNULL(jc.workstation, '') <> ''
			AND tl.from_time >= %(from_date)s
			AND tl.from_time <= CONCAT(%(to_date)s, ' 23:59:59')
			AND (%(workstation)s IS NULL OR jc.workstation = %(workstation)s)
			AND (%(operation)s IS NULL OR jc.operation = %(operation)s)
		""",
		params,
		as_dict=True,
	)

	# Her iş kartının TÜM zaman kayıtlarındaki toplam çalışma süresi (dağıtım paydası)
	total_run = {}
	job_cards = list({lg.job_card for lg in logs})
	if job_cards:
		for r in frappe.db.sql(
			"""
			SELECT parent AS job_card,
				SUM(
					CASE
						WHEN to_time IS NOT NULL THEN
							IFNULL(NULLIF(time_in_mins, 0), TIMESTAMPDIFF(MINUTE, from_time, to_time))
						WHEN %(include_open)s THEN TIMESTAMPDIFF(MINUTE, from_time, NOW())
						ELSE 0
					END
				) AS run_total
			FROM `tabJob Card Time Log`
			WHERE parent IN %(job_cards)s
			GROUP BY parent
			""",
			{"job_cards": job_cards, "include_open": params["include_open"]},
			as_dict=True,
		):
			total_run[r.job_card] = flt(r.run_total)

	data = {}
	active = {}
	max_log_mins = params["max_log_mins"]
	for lg in logs:
		raw = flt(lg.run_min)
		# Kırpılmış çalışma süresi OEE'ye girer; dağıtım payı ham süreye göre.
		run = min(raw, max_log_mins)
		denom = total_run.get(lg.job_card) or 0
		share = (raw / denom) if denom else 0
		day = str(lg.day)

		row = data.setdefault(day, _new_bucket(day, "date"))
		row["run_mins"] += run
		if raw > max_log_mins:
			row["suspicious_logs"] += 1
			row["clipped_mins"] += raw - max_log_mins
		row["produced_qty"] += flt(lg.jc_produced) * share
		row["std_mins"] += flt(lg.std_per_unit) * flt(lg.jc_produced) * share
		row["loss_qty"] += flt(lg.jc_loss) * share
		active.setdefault(day, set()).add(lg.workstation)

	_by_ws, _by_ws_day, by_day = _downtime_split(params)
	for (workstation, day), split in _by_ws_day.items():
		row = data.setdefault(day, _new_bucket(day, "date"))
		row["planned_downtime_mins"] += split["planned"]
		row["unplanned_downtime_mins"] += split["unplanned"]
		row["downtime_outside_mins"] += split["outside"]
		row["downtime_mins"] += split["within"]
		# duruşu olan iş merkezi o gün planlı sayılır (zaman kaydı olmasa bile)
		active.setdefault(day, set()).add(workstation)

	rows = []
	day = params["from_dt"]
	while day <= params["to_dt"]:
		if day.weekday() in WEEKDAYS:
			key = str(day)
			row = data.setdefault(key, _new_bucket(key, "date"))
			planned = 0.0
			for workstation in active.get(key, ()):
				for window in book.windows(workstation, day, day):
					planned += window["net_mins"]
			row["shift_hours"] = round(planned / 60.0, 2)
			apply_ratios(row, planned, row["planned_downtime_mins"])
			rows.append(row)
		day = add_days(day, 1)
	return rows
