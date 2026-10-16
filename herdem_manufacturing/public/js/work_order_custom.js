// Copyright (c) 2026, Herdem
// License: GNU General Public License v3. See license.txt
//
// Work Order form tweaks for ad-hoc ("Fason İşlem" / "Acil İşlem") orders.
//
// Those orders are opened by api.create_adhoc_job; their item is non-stock and
// they have no material bill, so the stock actions the core form offers do not
// apply:
//   * "Start" / "Create Pick List" / "Material Consumption" -> nothing to move
//   * "Finish" -> tries to build a Manufacture Stock Entry for a non-stock item
//     and fails with "<item> is not a stock Item".
//
// The order is completed together with its Job Card (see
// overrides/work_order.py + overrides/workstation.py), so the stock buttons are
// simply hidden here.
//
// Loaded through hooks.doctype_js = {"Work Order": "public/js/work_order_custom.js"}.

const HERDEM_ADHOC_STOCK_BUTTONS = [
	"Finish",
	"Start",
	"Create Pick List",
	"Material Consumption",
	"Return Components",
];

// Non-stock pseudo-items of the off-plan orders (see api.create_adhoc_job).
const HERDEM_ADHOC_ITEMS = ["FASON İŞLEM", "ACİL İŞLEM"];

function herdem_is_adhoc_work_order(frm) {
	return HERDEM_ADHOC_ITEMS.includes(frm.doc.production_item);
}

function herdem_hide_adhoc_stock_buttons(frm) {
	HERDEM_ADHOC_STOCK_BUTTONS.forEach((label) => {
		frm.remove_custom_button(__(label));
	});
}

// The core form adds its buttons inside erpnext.work_order.set_custom_buttons.
// Wrap it so an ad-hoc order never shows the stock actions, whatever the
// refresh order is.
function herdem_patch_work_order_buttons() {
	if (!erpnext.work_order || erpnext.work_order.__herdem_adhoc_patched) {
		return;
	}
	const original = erpnext.work_order.set_custom_buttons;
	if (typeof original !== "function") {
		return;
	}
	erpnext.work_order.set_custom_buttons = function (frm) {
		original.call(this, frm);
		if (herdem_is_adhoc_work_order(frm)) {
			herdem_hide_adhoc_stock_buttons(frm);
		}
	};
	erpnext.work_order.__herdem_adhoc_patched = true;
}

frappe.ui.form.on("Work Order", {
	onload(frm) {
		herdem_patch_work_order_buttons();
	},
	refresh(frm) {
		herdem_patch_work_order_buttons();
		if (herdem_is_adhoc_work_order(frm)) {
			herdem_hide_adhoc_stock_buttons(frm);
		}
	},
});
