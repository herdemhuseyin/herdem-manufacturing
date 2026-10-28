// Copyright (c) 2026, Herdem
// License: GNU General Public License v3. See license.txt

frappe.query_reports["Durma Analizi"] = {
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
			fieldname: "workstation",
			label: __("İş Merkezi"),
			fieldtype: "Link",
			options: "Workstation",
		},
		{
			fieldname: "job_card",
			label: __("Job Card"),
			fieldtype: "Link",
			options: "Job Card",
		},
		{
			fieldname: "work_order",
			label: __("İş Emri"),
			fieldtype: "Link",
			options: "Work Order",
		},
		{
			fieldname: "durma_kodu",
			label: __("Durma Kodu"),
			fieldtype: "Link",
			options: "Durma Kodu",
		},
		{
			fieldname: "planli_durus",
			label: __("Planlı / Plansız"),
			fieldtype: "Select",
			options: ["", "Plansız", "Planlı"],
			default: "",
		},
	],
};
