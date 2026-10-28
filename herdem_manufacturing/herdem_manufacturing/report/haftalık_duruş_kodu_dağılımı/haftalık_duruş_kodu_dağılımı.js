// Copyright (c) 2026, Herdem
// License: GNU General Public License v3. See license.txt

frappe.query_reports["Haftalık Duruş Kodu Dağılımı"] = {
	filters: [
		{
			fieldname: "from_date",
			label: __("Başlangıç Tarihi"),
			fieldtype: "Date",
			default: frappe.datetime.add_months(frappe.datetime.get_today(), -3),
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
	],
	onload(report) {
		report.page.add_inner_button(__("Bu hafta"), () => {
			const today = frappe.datetime.get_today();
			report.set_filter_value("from_date", frappe.datetime.add_days(today, -6));
			report.set_filter_value("to_date", today);
			report.refresh();
		});
		report.page.add_inner_button(__("Son 4 hafta"), () => {
			const today = frappe.datetime.get_today();
			report.set_filter_value("from_date", frappe.datetime.add_days(today, -27));
			report.set_filter_value("to_date", today);
			report.refresh();
		});
	},
};
