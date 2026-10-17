// Copyright (c) 2026, Herdem
// License: GNU General Public License v3. See license.txt

frappe.query_reports["İş Merkezi Verimlilik"] = {
	filters: [
		{
			fieldname: "from_date",
			label: __("Başlangıç Tarihi"),
			fieldtype: "Date",
			default: frappe.datetime.add_months(frappe.datetime.get_today(), -1),
			reqd: 1,
		},
		{
			fieldname: "to_date",
			label: __("Bitiş Tarihi"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
		{
			fieldname: "daily_hours",
			label: __("Günlük Çalışma Saati"),
			fieldtype: "Float",
			default: 8,
			precision: 1,
		},
		{
			fieldname: "max_log_hours",
			label: __("Azami Kayıt Süresi (saat)"),
			fieldtype: "Float",
			default: 24,
			precision: 1,
			description: __("Unutulan uzun kayıtlar bu süreye kırpılır; 0 = sınırsız"),
		},
		{
			fieldname: "workstation",
			label: __("İş Merkezi"),
			fieldtype: "Link",
			options: "Workstation",
		},
		{
			fieldname: "operation",
			label: __("Operasyon"),
			fieldtype: "Link",
			options: "Operation",
		},
		{
			fieldname: "include_open",
			label: __("Açık zaman kayıtları dahil"),
			fieldtype: "Check",
			default: 0,
		},
	],
};
