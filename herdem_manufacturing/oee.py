# Copyright (c) 2026, Herdem
# License: GNU General Public License v3. See license.txt
#
# İş merkezi verimliliği (OEE) ortak hesap modülü.
# -------------------------------------------------
# "İş Merkezi Verimlilik", "Verimlilik Trendi" ve "Verimlilik Bileşenleri"
# raporları ile OEE sayı kartları bu modülü kullanır.
#
#   Çalışma (run)     : Job Card Time Log.time_in_mins
#   Durma             : Downtime Entry.downtime
#   Standart süre     : Work Order Operation.time_in_mins (üretime oranlanır)
#   Üretilen / Fire   : Job Card.total_completed_qty / process_loss_qty
#   Planlanan süre    : Pazartesi-Cuma günleri x günlük çalışma saati (varsayılan 8)
#
#   Kullanılabilirlik = Çalışma / Planlanan
#   Performans        = Standart / Çalışma
#   Kalite            = (Üretilen - Fire) / Üretilen
#   OEE               = Kullanılabilirlik x Performans x Kalite
#
# Yalnızca erbend.herdem.com'da anlamlıdır (Downtime Entry custom alanları).

import frappe
from frappe import _
from frappe.utils import add_days, add_months, cint, flt, getdate, nowdate

# Çalışma süresi bu eşiğin altındaysa (zaman kaydı tutulmamış) performans/OEE
# hesaplanmaz; "standart / sıfıra yakın süre" absürt değerler verir.
MIN_RUN_MINS = 1.0
DEFAULT_DAILY_HOURS = 8.0
# Tek bir zaman kaydı için azami süre (saat). "Unutulan" kayıtlar günler
# sürebildiği için varsayılan 24 saat ile sınırlanır.
DEFAULT_MAX_LOG_HOURS = 24.0
WEEKDAYS = (0, 1, 2, 3, 4)  # Pazartesi - Cuma


def is_enabled():
	return frappe.get_meta("Downtime Entry").has_field("custom_durma_saati")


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
	}


def planned_minutes(from_dt, to_dt, daily_hours):
	"""Pazartesi-Cuma gün sayısı x günlük çalışma saati (dakika)."""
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


def apply_ratios(row, planned):
	run = flt(row.get("run_mins"))
	std = flt(row.get("std_mins"))
	produced = flt(row.get("produced_qty"))
	loss = flt(row.get("loss_qty"))
	planned = flt(planned)

	row["planned_mins"] = round(planned, 1)
	# Plan üstü çalışma (standart 8 saatten fazla): kullanılabilirlik %100'de
	# sınırlanır, aşan süre ayrı gösterilir (aksi hâlde OEE %100'ü aşardı).
	row["over_mins"] = round(max(run - planned, 0.0), 1)
	row["availability"] = round(min(run, planned) / planned * 100.0, 1) if planned else None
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
		"run_mins": 0.0,
		"downtime_mins": 0.0,
		"std_mins": 0.0,
		"produced_qty": 0.0,
		"loss_qty": 0.0,
		"suspicious_logs": 0,
		"clipped_mins": 0.0,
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


def _downtime_rows(params, group_expr, key_alias):
	return frappe.db.sql(
		f"""
		SELECT {group_expr} AS {key_alias},
			SUM(
				CASE
					WHEN to_time IS NOT NULL THEN
						IFNULL(NULLIF(downtime, 0), TIMESTAMPDIFF(MINUTE, from_time, to_time))
					WHEN %(include_open)s THEN TIMESTAMPDIFF(MINUTE, from_time, NOW())
					ELSE 0
				END
			) AS downtime_mins
		FROM `tabDowntime Entry`
		WHERE docstatus < 2
			AND IFNULL(workstation, '') <> ''
			AND DATE(from_time) >= %(from_date)s AND DATE(from_time) <= %(to_date)s
			AND (%(workstation)s IS NULL OR workstation = %(workstation)s)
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


# ---------------------------------------------------------------------------
# İş merkezi bazında satırlar
# ---------------------------------------------------------------------------


def workstation_rows(filters):
	if not is_enabled():
		return []

	params = normalize_filters(filters)
	planned = planned_minutes(params["from_dt"], params["to_dt"], params["daily_hours"])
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

	for r in _downtime_rows(params, "workstation", "workstation"):
		bucket(r.workstation)["downtime_mins"] = flt(r.downtime_mins)

	for r in _reason_rows(params, "workstation", "workstation"):
		row = data.get(r.workstation)
		if row and not row["top_reason"]:
			row["top_reason"] = r.reason

	for row in data.values():
		apply_ratios(row, planned)

	rows = list(data.values())
	# en düşük OEE üstte (sorunlu iş merkezleri öne çıksın)
	rows.sort(
		key=lambda r: (r["oee"] is None, r["oee"] if r["oee"] is not None else 0, r["workstation"] or "")
	)
	return rows


def total_row(rows, filters):
	"""Toplam satırı: yüzde oranlar toplamlardan yeniden hesaplanır.

	Planlanan süre iş merkezi başına 8 saat/gün olduğu için toplamda iş merkezi
	sayısıyla çarpılır.
	"""
	params = normalize_filters(filters)
	per_workstation = planned_minutes(params["from_dt"], params["to_dt"], params["daily_hours"])
	total = _new_bucket(_("TOPLAM"), "workstation")
	for row in rows:
		for field in ("run_mins", "downtime_mins", "std_mins", "produced_qty", "loss_qty", "clipped_mins"):
			total[field] += flt(row.get(field))
		total["suspicious_logs"] += cint(row.get("suspicious_logs"))
	for field in ("run_mins", "downtime_mins", "std_mins", "produced_qty", "loss_qty", "clipped_mins"):
		total[field] = round(total[field], 1)
	total["top_reason"] = None
	apply_ratios(total, per_workstation * len(rows))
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
	Planlanan süre, o gün işi olan iş merkezi sayısı x günlük çalışma saatidir.
	"""
	if not is_enabled():
		return []

	params = normalize_filters(filters)
	daily_hours = params["daily_hours"]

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

	for r in _downtime_rows(params, "DATE(from_time)", "date"):
		day = str(r.date)
		row = data.setdefault(day, _new_bucket(day, "date"))
		row["downtime_mins"] = flt(r.downtime_mins)

	rows = []
	day = params["from_dt"]
	while day <= params["to_dt"]:
		if day.weekday() in WEEKDAYS:
			key = str(day)
			row = data.setdefault(key, _new_bucket(key, "date"))
			apply_ratios(row, len(active.get(key, ())) * daily_hours * 60.0)
			rows.append(row)
		day = add_days(day, 1)
	return rows
