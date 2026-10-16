// Copyright (c) 2026, Herdem
// License: GNU General Public License v3. See license.txt
//
// Desk freeze fix: dialogs that contain a Date control with a `default`, where
// `dialog.set_values(...)` is then called with a different value, could freeze
// the whole screen. The Dashboard Chart filter dialogs (report-backed charts)
// hit exactly this: their date fields come from the report's default filters,
// and the widget then applies the user's saved filters on top.
//
// Why it loops
// ------------
// Control.validate_and_set_in_model() decides whether a set is redundant with
//     is_value_same = this.get_model_value() === value
// Control.get_model_value() only returns a value when the control is bound to a
// document (`this.doc`); for plain dialog controls it returns `undefined`, so
// `is_value_same` is never true. ControlDate.set_formatted_input() then calls
// air-datepicker's selectDate(), whose onSelect handler triggers a `change`
// event. That change handler re-enters set_value() through frappe.run_serially
// (i.e. in the next microtask, after `inside_change_event` has already been
// reset), so the set -> selectDate -> change cycle never terminates: the event
// loop is starved and the page appears frozen/locked.
//
// Fix
// ---
// Treat "already has this exact value" as a no-op for controls that are not
// attached to a document/form (which is precisely the dialog case). This breaks
// the loop and leaves doctype forms untouched.

(function () {
	function install() {
		var ControlDate = frappe.ui.form && frappe.ui.form.ControlDate;
		if (!ControlDate || !ControlDate.prototype) {
			window.setTimeout(install, 200);
			return;
		}

		var prototype = ControlDate.prototype;
		if (prototype._herdem_same_value_guard) {
			return;
		}

		var original = prototype.validate_and_set_in_model;
		if (typeof original !== "function") {
			return;
		}

		prototype.validate_and_set_in_model = function (value, e, force_set_value) {
			// Only short-circuit detached (dialog) controls, and never when the
			// caller explicitly asks to force the value.
			if (
				!this.doc &&
				!this.frm &&
				!force_set_value &&
				this.value !== undefined &&
				this.value === value
			) {
				return Promise.resolve();
			}
			return original.apply(this, arguments);
		};

		prototype._herdem_same_value_guard = true;
	}

	install();
})();
