// Copyright (c) 2026, Herdem
// License: GNU General Public License v3. See license.txt
//
// Workstation dashboard customization.
//
// Adds Job Card "Pause" / "Resume" buttons and shows the Job Card `project`
// on the Workstation dashboard. This used to live directly in
// erpnext/manufacturing/doctype/workstation/workstation.js; it now patches
// `WorkstationDashboard.prototype` from outside erpnext core.
//
// Loaded through hooks.doctype_js = {"Workstation": "public/js/workstation_custom.js"}.

frappe.provide("frappe.templates");

const herdem_workstation_job_card_template = `
<style>
	.job-card-link {
		min-height: 100px;
	}

	.section-head-job-card {
		margin-bottom: 0px;
		padding-bottom: 0px;
	}
</style>

<div style = "max-height: 700px; overflow-y: auto;">
{% $.each(data, (idx, d) => { %}
	<div class="row form-dashboard-section job-card-link form-links border-gray-200" data-name="{{d.name}}">
		<div class="section-head section-head-job-card">
			{{ d.operation }} -
			{% if(d.islem_tipi) { %}
				{{ d.islem_tipi }}-({{ __("Parça / İş") }}): {{ d.parca || d.production_item }}
			{% } else { %}
				{{ d.production_item }}{% if (d.item_name && d.item_name !== d.production_item) { %} - {{ d.item_name }}{% } %}
			{% } %}
			{% if(d.project) { %} - {{ d.project }}{% } %}
			<span class="ml-2 collapse-indicator-job mb-1" style="">
				{{frappe.utils.icon("es-line-down", "sm", "mb-1")}}
			</span>
		</div>
		<div class="row form-section" style="width:100%;margin-bottom:10px">
			<div class="form-column col-sm-2">
				<div class="frappe-control" title="{{__('Job Card')}}" style="text-decoration:underline">
					{{ d.job_card_link }}
				</div>
				<div class="frappe-control" title="{{__('Work Order')}}" style="text-decoration:underline">
					{{ d.work_order_link }}
				</div>
				{% if(d.pdf_files) { %}
					{% $.each(d.pdf_files, (i, f) => { %}
					<div class="frappe-control herdem-pdf-link" title="{{__('Teknik Resim')}}" style="font-size:11px;">
						<a href="{{ f.file_url }}" target="_blank" rel="noopener">
							{{ "Teknik Resim : " + f.file_name }}
						</a>
					</div>
					{% }); %}
				{% } %}
			</div>
			<div class="form-column col-sm-2">
				<div class="frappe-control timer" title="{{__('Timer')}}" style="text-align:center;font-size:14px;" data-job-card = {{escape(d.name)}}>
					<span class="hours">00</span>
					<span class="colon">:</span>
					<span class="minutes">00</span>
					<span class="colon">:</span>
					<span class="seconds">00</span>
				</div>

				{% if(!d.time_logs || d.time_logs.length === 0) { %}
					<div class="frappe-control" title="{{__('Expected Start Date')}}" style="text-align:center;font-size:11px;padding-top: 4px;">
						{{ frappe.format(d.expected_start_date, { fieldtype: 'Datetime' }) }}
					</div>
				{% } else { %}
					<div class="frappe-control" title="{{__('Expected End Date')}}" style="text-align:center;font-size:11px;padding-top: 4px;">
						{{ frappe.format(d.expected_end_date, { fieldtype: 'Datetime' }) }}
					</div>
				{% } %}

			</div>
			<div class="form-column col-sm-2">
				<div class="frappe-control job-card-status" title="{{__('Status')}}" style="background:{{d.status_color}};text-align:center;border-radius:var(--border-radius-full)">
					{{ d.status }}
				</div>
			</div>
			<div class="form-column col-sm-2">
				<div class="frappe-control" title="{{__('Qty to Manufacture')}}">
					<div class="progress" title = "{{d.progress_title}}">
						<div class="progress-bar progress-bar-success" style="width: {{d.progress_percent}}%">
						</div>
					</div>
				</div>
				<div class="frappe-control" style="text-align: center; font-size: 10px;">
					{{ d.for_quantity }} / {{ d.total_completed_qty }}
				</div>
			</div>
			{% if(d.downtime) { %}
			<div class="form-column col-sm-2 text-center">
				<div class="frappe-control herdem-downtime-info" style="font-size:11px;line-height:1.4;color:var(--text-on-danger, #dd412e);word-break:break-word;">
					{% if(d.downtime.missing) { %}
						<div style="font-size:10px;color:var(--text-muted);">{{ __("Duruş kaydı yok") }}</div>
					{% } else { %}
						{% if(d.downtime.is_open === false) { %}
							<div style="font-size:10px;color:var(--text-muted);">{{ __("Son duruş") }}</div>
						{% } %}
						<div><strong>{{ d.downtime.durma_kodu }}</strong></div>
						<div>{{ d.downtime.remarks }}</div>
						{% if(d.downtime.from_time) { %}
							<div style="font-size:10px;color:var(--text-muted);">
								{{ frappe.datetime.str_to_user(d.downtime.from_time) }}
							</div>
						{% } %}
						<div>{{ d.downtime.link }}</div>
					{% } %}
				</div>
			</div>
			{% } else { %}
			<div class="form-column col-sm-2"></div>
			{% } %}
			<div class="form-column col-sm-2 text-center" data-job-card="{{escape(d.name)}}">
				<button style="width: 85px;" class="btn btn-default btn-start {% if(d.time_logs && d.time_logs.length > 0) { %} hide {% } %}" job-card="{{d.name}}"> {{__("Start")}} </button>
				<button style="width: 85px;" class="btn btn-default btn-complete {% if(!d.time_logs || d.time_logs.length === 0 || d.is_paused) { %} hide {% } %}" job-card="{{d.name}}" pending-qty="{{d.for_quantity - d.transferred_qty}}" data-qty="{{d.for_quantity - d.transferred_qty}}"> {{__("Complete")}} </button>
				<button style="width: 85px;" class="btn btn-default btn-pause {% if(!d.time_logs || d.time_logs.length === 0 || d.is_paused) { %} hide {% } %}" job-card="{{d.name}}"> {{__("Pause")}} </button>
				<button style="width: 85px;" class="btn btn-default btn-resume {% if(!d.is_paused || !d.time_logs || d.time_logs.length === 0) { %} hide {% } %}" job-card="{{d.name}}"> {{__("Resume")}} </button>
			</div>
		</div>

		<div class="section-body section-body-job-card form-section hide">
			<hr>
			<div class="row">
				<div class="form-column col-sm-2">
					{{ __("Raw Materials") }}
				</div>
				{% if(d.make_material_request) { %}
					<div class="form-column col-sm-10 text-right">
						<button class="btn btn-default btn-xs make-material-request" job-card="{{d.name}}">{{ __("Material Request") }}</button>
					</div>
				{% } %}
			</div>

			{% if(d.raw_materials) { %}
			<table class="table table-bordered table-condensed">
				<thead>
					<tr>
						<th style="width: 5%" class="table-sr">Sr</th>

						<th style="width: 15%">{{ __("Item") }}</th>
						<th style="width: 15%">{{ __("Warehouse") }}</th>
						<th style="width: 10%">{{__("UOM")}}</th>
						<th style="width: 15%">{{__("Item Group")}}</th>
						<th style="width: 20%" >{{__("Required Qty")}}</th>
						<th style="width: 20%" >{{__("Transferred Qty")}}</th>
					</tr>
				</thead>
				<tbody>

				{% $.each(d.raw_materials, (row_index, child_row) => { %}
					<tr>
						<td class="table-sr">{{ row_index+1 }}</td>
						{% if(child_row.item_code === child_row.item_name) { %}
							<td>{{ child_row.item_code }}</td>
						{% } else { %}
							<td>{{ child_row.item_code }}: {{child_row.item_name}}</td>
						{% } %}
						<td>{{ child_row.source_warehouse }}</td>
						<td>{{ child_row.uom }}</td>
						<td>{{ child_row.item_group }}</td>
						<td>{{ child_row.required_qty }}</td>
						<td>{{ child_row.transferred_qty }}</td>
					</tr>
				{% }); %}

				</tbody>
			{% } %}

			</table>
		</div>

	</div>
{% }); %}
</div>
`;

// Which action buttons a Job Card may show. ERPNext 16 renames the Job Card
// status "Open" to "Not Started" in workstation.get_job_cards(), and a Job
// Card can be "Material Transferred" before it is ever started. Checking the
// status label for "Open" therefore marked not-yet-started cards as started
// and offered Complete/Pause/Resume before Start. The presence of a time log
// is the reliable signal: no time log = nothing has been started yet.
function herdem_job_card_actions(data) {
	const has_time_logs = !!(data.time_logs && data.time_logs.length);
	// A card can carry status "On Hold" while `is_paused` is still 0 (records
	// created before the pause/resume overrides kept the flag in sync). Trust
	// either signal so those legacy cards can still be resumed.
	const paused = !!data.is_paused || data.status === "On Hold";
	const pending_qty =
		flt(data.for_quantity) +
		flt(data.process_loss_qty) -
		flt(data.total_completed_qty);
	const materials_ok =
		data.skip_material_transfer ||
		flt(data.transferred_qty) >= flt(data.for_quantity) + flt(data.process_loss_qty) ||
		!data.finished_good;

	return {
		// Start is the only action until the first timer has been started.
		start: !has_time_logs && pending_qty > 0 && materials_ok,
		resume: has_time_logs && paused,
		pause: has_time_logs && !paused && pending_qty > 0 && materials_ok,
		complete: has_time_logs && !paused && pending_qty > 0 && materials_ok,
	};
}

function herdem_sync_job_card_buttons($card, data) {
	const actions = herdem_job_card_actions(data);
	["start", "resume", "pause", "complete"].forEach((action) => {
		$card.find(`.btn-${action}`).toggleClass("hide", !actions[action]);
	});
}

function herdem_patch_workstation_dashboard() {
	if (window.__herdem_workstation_patched || typeof WorkstationDashboard === "undefined") {
		return;
	}
	window.__herdem_workstation_patched = true;

	const proto = WorkstationDashboard.prototype;

	// Job Cards come from our API, which no longer caps the list at 10 rows.
	// Search therefore runs on the server: the browser only holds the matches
	// of the current term, so a Job Card beyond the first page is still found.
	proto.prepapre_dashboard = function () {
		this.herdem_search_term = "";
		this.herdem_load_job_cards();
	};

	proto.herdem_load_job_cards = function (search) {
		if (search === undefined) {
			search = this.herdem_search_term || "";
		}
		this.herdem_search_term = search;

		// Ignore responses of an earlier, slower request so quickly typed
		// terms cannot overwrite the list with stale results.
		const request_id = (this.herdem_request_id || 0) + 1;
		this.herdem_request_id = request_id;

		frappe.call({
			method: "herdem_manufacturing.api.get_job_cards",
			args: {
				workstation: this.frm.doc.name,
				search: search || null,
				limit: 500,
			},
			callback: (r) => {
				if (request_id !== this.herdem_request_id) {
					return;
				}
				this.job_cards = r.message || [];
				this.herdem_all_job_cards = this.job_cards;

				if (this.$wrapper.find(".herdem-job-card-list").length) {
					this.render_job_card_list();
				} else {
					this.render_job_cards();
				}
			},
		});
	};

	proto.render_job_cards = function () {
		const me = this;
		const $input = this.$wrapper.find(".herdem-job-card-search");

		// Build the shell once; later renders only replace the list so the
		// search box keeps its value and focus while typing.
		if (!$input.length) {
			this.$wrapper.html(
				`<div class="mb-3">
					<input type="text" class="form-control herdem-job-card-search" autocomplete="off"
						placeholder="${__("Ara: İş Emri No / Üretim Emri No / Ürün Kodu / Ürün Adı / Proje No")}"
						value="${escape(this.herdem_search_term || "")}">
					<div class="text-muted small mt-1 herdem-job-card-count"></div>
				</div>
				<div class="herdem-job-card-list"></div>`
			);
			this.$wrapper
				.find(".herdem-job-card-search")
				.on(
					"input",
					frappe.utils.debounce(function () {
						me.herdem_load_job_cards(
							me.$wrapper.find(".herdem-job-card-search").val() || ""
						);
					}, 300)
				);
		}

		this.render_job_card_list();
	};

	// Stop the stopwatches of the previous render before replacing the list.
	// The timers keep firing against detached DOM otherwise, and a re-render
	// (search / status change) would start a second interval per card.
	proto.herdem_clear_timers = function () {
		Object.values(this.timer_job_cards || {}).forEach((timer) => clearInterval(timer));
		this.timer_job_cards = {};
	};

	proto.render_job_card_list = function () {
		const cards = this.job_cards || [];

		if (!cards.length) {
			this.$wrapper
				.find(".herdem-job-card-list")
				.html(
					`<div class="text-muted text-center p-4">${__(
						"İş emri bulunamadı."
					)}</div>`
				);
		} else {
			let template = frappe.render_template(herdem_workstation_job_card_template, {
				data: cards,
			});

			this.$wrapper.find(".herdem-job-card-list").html(template);
			cards.forEach((data) => {
				herdem_sync_job_card_buttons(
					this.$wrapper.find(`[data-name='${data.name}']`),
					data
				);
			});
		}

		this.$wrapper
			.find(".herdem-job-card-count")
			.text(
				this.herdem_search_term
					? __("{0} sonuç", [cards.length])
					: __("{0} açık iş emri", [cards.length])
			);

		// Core render_job_cards() resets the interval registry before the
		// timers are created. This method replaces it, so the registry must be
		// reset here too: prepare_timer() writes into `timer_job_cards`, and
		// without the reset it throws "Cannot set properties of undefined"
		// before toggle_job_card()/bind_events() run - which left every action
		// button (Start / Pause / Resume / Complete) without a click handler
		// as soon as one Job Card was running.
		this.herdem_clear_timers();
		this.herdem_clear_timers();
		this.prepare_timer();
		this.toggle_job_card();
		this.bind_events();
	};

	// `toggle_job_card()` (core) also binds `.collapse-indicator-job` with a
	// plain `.on("click")`; re-rendering stacked handlers so one click toggled
	// the card twice (looked like "nothing happens"). Bind only once.
	const original_toggle_job_card = proto.toggle_job_card;
	proto.toggle_job_card = function () {
		this.$wrapper.find(".collapse-indicator-job").off("click");
		original_toggle_job_card.call(this);
	};

	// Core's `prepare_timer()` starts a fresh setInterval per card without
	// clearing the previous one, and it runs on every re-render. The stacked
	// intervals made the on-screen stopwatch tick several times per second.
	// Drop the old timers first.
	proto.herdem_clear_timers = function () {
		Object.values(this.timer_job_cards || {}).forEach((timer) => clearInterval(timer));
		this.timer_job_cards = {};
	};

	const original_bind_events = proto.bind_events;
	proto.bind_events = function () {
		original_bind_events.call(this);

		// `bind_events()` runs again on every re-render (search typing, after
		// Start/Pause/Complete, form reload). ERPNext's own handlers are added
		// with a plain `.on("click")`, so without `.off()` each render stacked
		// another handler on the same button. One Start click then ran
		// `start_job` several times and produced several time logs / dialogs.
		// `.off("click")` first keeps exactly one handler per action.
		this.$wrapper.find(".btn-start").off("click").on("click", (e) => {
			this.start_job($(e.currentTarget).closest("div").attr("data-job-card"));
		});

		this.$wrapper.find(".btn-complete").off("click").on("click", (e) => {
			this.complete_job(
				$(e.currentTarget).closest("div").attr("data-job-card"),
				$(e.currentTarget).attr("data-qty")
			);
		});

		this.$wrapper.find(".make-material-request").off("click").on("click", (e) => {
			this.make_material_request($(e.currentTarget).attr("job-card"));
		});

		this.$wrapper.find(".btn-pause").off("click").on("click", (e) => {
			let job_card = $(e.currentTarget).attr("job-card");
			this.pause_job(job_card);
		});

		this.$wrapper.find(".btn-resume").off("click").on("click", (e) => {
			let job_card = $(e.currentTarget).attr("job-card");
			this.resume_job(job_card);
		});
	};

	// The Reason dropdown is filled from the `Durma Kodu` DocType, so a new
	// downtime code added there shows up in the dialog without a code change.
	// The feature is erbend-only (see overrides/workstation.py); other sites
	// keep the previous Link field.
	// Same host move as HERDEM_ADHOC_SITES below: erbend.herdem.com now serves
	// erb.herdem.com, so `frappe.boot.sitename` is "erb.herdem.com" on both
	// hostnames. Without it the pause dialog fell back to a plain Link field
	// that also listed inactive codes (e.g. D12), and choosing one made the
	// server reject the pause.
	const HERDEM_DURMA_KODU_SITES = ["erbend.herdem.com", "erb.herdem.com"];

	function herdem_reason_field() {
		if (!HERDEM_DURMA_KODU_SITES.includes(frappe.boot.sitename)) {
			return Promise.resolve({
				fieldtype: "Link",
				label: __("Reason"),
				fieldname: "reason",
				reqd: 1,
				default: "",
				options: "Durma Kodu",
			});
		}

		return frappe.db
			.get_list("Durma Kodu", {
				fields: ["name"],
				filters: { custom_aktif: 1 },
				limit: 0,
				order_by: "name asc",
			})
			.then((records) => ({
				fieldtype: "Select",
				label: __("Reason"),
				fieldname: "reason",
				reqd: 1,
				default: "",
				// Leading empty option forces an explicit choice.
				options: [""].concat((records || []).map((d) => d.name)).join("\n"),
			}));
	}

	// Minimum length of the pause explanation. Kept in sync with
	// overrides/workstation.py (MIN_DOWNTIME_EXPLANATION); the dialog prints the
	// limit under the field so the operator is not surprised by the error.
	const HERDEM_MIN_EXPLANATION = 3;

	proto.pause_job = function (job_card) {
		frappe.model.with_doctype("Job Card Time Log").then(() => {
			herdem_reason_field().then((reason_field) => {
				const me = this;

				// Start of the currently running timer: an end time before it
				// would produce a negative/zero duration time log.
				const card = (this.job_cards || []).find((d) => d.name === job_card);
				const open_log = ((card && card.time_logs) || [])
					.filter((row) => row.from_time && !row.to_time)
					.pop();
				const open_log_start = open_log && open_log.from_time;

				const dialog = new frappe.ui.Dialog({
					title: __("İşi Duraklat"),
					fields: [
						reason_field,
						{
							label: __("Açıklama"),
							fieldname: "explanation",
							fieldtype: "Data",
							reqd: 1,
							description: __(
								"Duruş nedenini birkaç kelimeyle yazın. En az {0} karakter zorunludur.",
								[HERDEM_MIN_EXPLANATION]
							),
						},
						{
							fieldtype: "Datetime",
							label: __("Bitiş Saati (Duruş Başlangıcı)"),
							fieldname: "end_time",
							reqd: 1,
							default: frappe.datetime.now_datetime(),
							description: __(
								"Seçtiğiniz saat işin bitişi ve duruşun başlangıcı olarak kaydedilir."
							),
						},
					],
					primary_action_label: __("Duraklat"),
					primary_action(values) {
						// Read from the dialog controls as well: get_values()
						// can omit a field whose control has not been marked
						// "Write" yet, which used to make a filled explanation
						// look empty.
						const reason =
							values.reason || dialog.get_value("reason") || "";
						const explanation = String(
							values.explanation ?? dialog.get_value("explanation") ?? ""
						).trim();
						const end_time =
							values.end_time || dialog.get_value("end_time") || "";

						// Mark the offending field and keep the dialog open, so
						// the operator sees what is missing without losing the
						// values already entered.
						const flag_error = (fieldname, message) => {
							dialog.fields_dict &&
								Object.values(dialog.fields_dict).forEach((field) => {
									if (field.df && field.df.invalid) {
										field.df.invalid = false;
										field.set_invalid && field.set_invalid();
									}
								});
							const field = dialog.fields_dict && dialog.fields_dict[fieldname];
							if (field) {
								field.df.invalid = true;
								field.set_invalid && field.set_invalid();
								field.$input && field.$input.focus();
							}
							frappe.msgprint({
								title: __("Eksik bilgi"),
								message: message,
								indicator: "orange",
							});
						};

						if (!reason) {
							flag_error("reason", __("Duruş nedeni seçin."));
							return;
						}
						if (explanation.length < HERDEM_MIN_EXPLANATION) {
							flag_error(
								"explanation",
								__("Açıklama en az {0} karakter olmalıdır.", [
									HERDEM_MIN_EXPLANATION,
								])
							);
							return;
						}
						if (!end_time) {
							flag_error("end_time", __("Bitiş saatini girin."));
							return;
						}

						const end_dt = frappe.datetime.str_to_obj(end_time);
						const now_dt = frappe.datetime.str_to_obj(
							frappe.datetime.now_datetime()
						);
						// 2 minutes of tolerance for a workstation clock that
						// runs slightly ahead of the server; the server clamps
						// such a value to "now".
						if (end_dt - now_dt > 2 * 60 * 1000) {
							flag_error("end_time", __("Bitiş saati gelecekte olamaz."));
							return;
						}
						if (
							open_log_start &&
							end_dt <= frappe.datetime.str_to_obj(open_log_start)
						) {
							flag_error(
								"end_time",
								__(
									"Bitiş saati işin başlangıcından ({0}) sonra olmalıdır.",
									[frappe.datetime.str_to_user(open_log_start)]
								)
							);
							return;
						}

						dialog.hide();
						me.frm.call({
							method: "pause_job",
							doc: me.frm.doc,
							args: {
								job_card: job_card,
								complete_time: end_time,
								status: "On Hold",
								completed_qty: 0,
								durma_nedeni: "Duruş",
								durma_kodu: reason,
								explanation: explanation,
							},
							callback: function (r) {
								if (r.message) {
									me.job_cards = [r.message];
									me.prepare_timer();
									me.update_job_card_details();
									me.frm.reload_doc();
								}
							},
						});
					},
				});

				dialog.show();
			});
		});
	};

	proto.resume_job = function (job_card) {
		let me = this;
		frappe.prompt(
			[
				{
					fieldtype: "Datetime",
					label: __("Start Time"),
					fieldname: "start_time",
					reqd: 1,
					default: frappe.datetime.now_datetime(),
				},
				{
					label: __("Operator"),
					fieldname: "employee",
					fieldtype: "Link",
					options: "Employee",
				},
			],
			(data) => {
				this.frm.call({
					method: "resume_job",
					doc: this.frm.doc,
					args: {
						job_card: job_card,
						from_time: data.start_time,
						employee: data.employee,
					},
					callback(r) {
						if (r.message) {
							me.job_cards = [r.message];
							me.prepare_timer();
							me.update_job_card_details();
							me.frm.reload_doc();
						}
					},
				});
			},
			__("Enter Value"),
			__("Resume Job")
		);
	};

	// Completion asks for the end time as well. Core only asks for the qty and
	// silently uses "now"; the operators close a job when the machine actually
	// stopped, which can be a few minutes earlier.
	proto.complete_job = function (job_card, for_quantity) {
		const me = this;
		const card = (this.job_cards || []).find((d) => d.name === job_card) || {};

		const remaining = Math.max(
			flt(card.for_quantity) - flt(card.total_completed_qty),
			0
		);
		const open_log = ((card && card.time_logs) || [])
			.filter((row) => row.from_time && !row.to_time)
			.pop();
		const open_log_start = open_log && open_log.from_time;
		const last_to_time = ((card && card.time_logs) || [])
			.map((row) => row.to_time)
			.filter(Boolean)
			.sort()
			.pop();

		const dialog = new frappe.ui.Dialog({
			title: __("İşi Bitir"),
			fields: [
				{
					label: __("Tamamlanan Miktar"),
					fieldname: "qty",
					fieldtype: "Float",
					reqd: 1,
					default: remaining || flt(for_quantity || 0),
					description: __("Kalan miktar: {0}", [remaining]),
				},
				{
					label: __("Bitiş Saati"),
					fieldname: "end_time",
					fieldtype: "Datetime",
					reqd: 1,
					default: frappe.datetime.now_datetime(),
					description: __(
						"İşin gerçekten bittiği saat. Bu saat time log'a işlenir."
					),
				},
			],
			primary_action_label: __("Tamamla"),
			primary_action(values) {
				const qty = flt(values.qty ?? dialog.get_value("qty"));
				const end_time =
					values.end_time || dialog.get_value("end_time") || "";

				const flag_error = (fieldname, message) => {
					const field = dialog.fields_dict && dialog.fields_dict[fieldname];
					if (field) {
						field.df.invalid = true;
						field.set_invalid && field.set_invalid();
						field.$input && field.$input.focus();
					}
					frappe.msgprint({
						title: __("Eksik bilgi"),
						message: message,
						indicator: "orange",
					});
				};

				if (qty <= 0) {
					flag_error("qty", __("Miktar 0'dan büyük olmalıdır."));
					return;
				}
				if (remaining && Math.abs(qty - remaining) > 0.0001) {
					flag_error(
						"qty",
						__(
							"Bu iş emri için tamamlanacak miktar {0} olmalıdır. Kısmi tamamlama için Job Card formunu kullanın.",
							[remaining]
						)
					);
					return;
				}
				if (!end_time) {
					flag_error("end_time", __("Bitiş saatini girin."));
					return;
				}

				const end_dt = frappe.datetime.str_to_obj(end_time);
				const now_dt = frappe.datetime.str_to_obj(
					frappe.datetime.now_datetime()
				);
				if (end_dt - now_dt > 2 * 60 * 1000) {
					flag_error("end_time", __("Bitiş saati gelecekte olamaz."));
					return;
				}
				if (
					open_log_start &&
					end_dt <= frappe.datetime.str_to_obj(open_log_start)
				) {
					flag_error(
						"end_time",
						__("Bitiş saati işin başlangıcından ({0}) sonra olmalıdır.", [
							frappe.datetime.str_to_user(open_log_start),
						])
					);
					return;
				}
				if (
					!open_log_start &&
					last_to_time &&
					end_dt < frappe.datetime.str_to_obj(last_to_time)
				) {
					flag_error(
						"end_time",
						__("Bitiş saati son kayıttan ({0}) önce olamaz.", [
							frappe.datetime.str_to_user(last_to_time),
						])
					);
					return;
				}

				dialog.hide();
				me.update_job_card(job_card, "complete_job_card", {
					qty: qty,
					end_time: end_time,
					auto_submit: 1,
				});
			},
		});

		dialog.show();
	};

	// Keep all four action buttons in sync when a job card status changes.
	const original_update_job_card_details = proto.update_job_card_details;
	proto.update_job_card_details = function () {
		original_update_job_card_details.call(this);

		(this.job_cards || []).forEach((data) => {
			let $card = this.$wrapper.find(`[data-name='${data.name}']`);
			herdem_sync_job_card_buttons($card, data);
		});
	};
}

// Off-plan / ad-hoc work is requested for erbend only (see
// setup.ensure_adhoc_job_setup). The buttons open a Work Order + Job Card for
// the "FASON İŞLEM" / "ACİL İŞLEM" item of the current workstation.
//
// erbend.herdem.com now shares the erb.herdem.com site (nginx rewrites the Host
// header to erb.herdem.com), so frappe.boot.sitename is "erb.herdem.com" on
// both hostnames. Both are listed to keep the buttons visible after the move.
const HERDEM_ADHOC_SITES = ["erbend.herdem.com", "erb.herdem.com"];

function herdem_add_adhoc_buttons(frm) {
	if (!HERDEM_ADHOC_SITES.includes(frappe.boot.sitename)) {
		return;
	}
	const group = __("Fason / Acil İşlem");
	if (!frm.custom_buttons || !frm.custom_buttons[__("Fason İşlem")]) {
		frm.add_custom_button(
			__("Fason İşlem"),
			() => herdem_open_adhoc_dialog(frm, "Fason İşlem"),
			group
		);
	}
	if (!frm.custom_buttons || !frm.custom_buttons[__("Acil İşlem")]) {
		frm.add_custom_button(
			__("Acil İşlem"),
			() => herdem_open_adhoc_dialog(frm, "Acil İşlem"),
			group
		);
	}
}

function herdem_open_adhoc_dialog(frm, islem_tipi) {
	const is_fason = islem_tipi === "Fason İşlem";

	const fields = [
		{
			fieldtype: "Link",
			fieldname: "operation",
			options: "Operation",
			label: __("Operasyon"),
			reqd: 1,
		},
		{
			// The part is a real material from the Item table, not free text.
			// Its code + name are copied into `parca` below and printed on the
			// Workstation card as "<İşlem Tipi>-(Parça / İş)".
			fieldtype: "Link",
			fieldname: "parca_item",
			options: "Item",
			label: __("Parça / İş (Malzeme)"),
			reqd: 1,
			get_query: () => ({
				query: "herdem_manufacturing.api.get_adhoc_parca_items",
			}),
		},
		{
			fieldtype: "Data",
			fieldname: "parca",
			label: __("Parça / İş"),
			read_only: 1,
			description: __("Seçilen malzemenin kodu ve adı otomatik yazılır."),
		},
		{ fieldtype: "Float", fieldname: "qty", label: __("Adet"), default: 1, reqd: 1 },
	];

	if (is_fason) {
		fields.push(
			{ fieldtype: "Data", fieldname: "musteri_tedarikci", label: __("Müşteri / Tedarikçi") },
			{ fieldtype: "Data", fieldname: "gelen_parca", label: __("Gelen Parça") }
		);
	} else {
		fields.push(
			{
				fieldtype: "Link",
				fieldname: "ilgili_uretim_emri",
				options: "Work Order",
				label: __("İlgili Üretim Emri"),
			},
			{
				fieldtype: "Link",
				fieldname: "ilgili_is_emri",
				options: "Job Card",
				label: __("İlgili İş Emri"),
			}
		);
	}

	fields.push(
		{ fieldtype: "Data", fieldname: "isteyen", label: __("İsteyen Kişi") },
		{ fieldtype: "Small Text", fieldname: "aciklama", label: __("Açıklama") }
	);

	const dialog = new frappe.ui.Dialog({
		title: `${islem_tipi} - ${frm.doc.name}`,
		fields: fields,
		primary_action_label: __("Oluştur"),
		primary_action(values) {
			// Two rapid clicks used to open two identical Work Orders + Job
			// Cards. The button is locked on the first click; the server also
			// rejects a repeat of the same job (see create_adhoc_job).
			if (dialog.__herdem_submitting) {
				return;
			}
			dialog.__herdem_submitting = true;
			const $btn = dialog.get_primary_btn();
			$btn.prop("disabled", true);

			frappe.call({
				method: "herdem_manufacturing.api.create_adhoc_job",
				args: Object.assign({ workstation: frm.doc.name, islem_tipi: islem_tipi }, values),
				freeze: true,
				freeze_message: __("İş emri oluşturuluyor..."),
				callback: (r) => {
					if (!r.message) {
						dialog.__herdem_submitting = false;
						$btn.prop("disabled", false);
						return;
					}
					dialog.hide();
					frappe.show_alert({
						message: r.message.duplicate
							? __("Bu iş emri az önce oluşturulmuş: {0}", [r.message.job_card])
							: __("Oluşturuldu: İş Emri {0}", [r.message.job_card]),
						indicator: r.message.duplicate ? "orange" : "green",
					});
					frm.reload_doc();
				},
				error: () => {
					dialog.__herdem_submitting = false;
					$btn.prop("disabled", false);
				},
			});
		},
	});

	herdem_wire_parca_preview(dialog);

	dialog.show();
}

// Copy "<malzeme kodu> - <malzeme adı>" into the read-only "Parça / İş" field
// as soon as an Item is picked. The server repeats this when the job is
// created, so the value is correct even if the preview never ran.
function herdem_wire_parca_preview(dialog) {
	const control = dialog.fields_dict.parca_item;
	if (!control) {
		return;
	}

	const refresh = () => {
		const item_code = dialog.get_value("parca_item");
		if (!item_code) {
			dialog.set_value("parca", "");
			return;
		}
		frappe.db.get_value("Item", item_code, ["item_name"], (r) => {
			// Ignore a response for a value the operator already changed.
			if (dialog.get_value("parca_item") !== item_code) {
				return;
			}
			// v16 hands the dict itself to the callback (older builds wrapped
			// it in `message`), so accept both shapes.
			const row = (r && (r.message || r)) || {};
			const item_name = row.item_name || item_code;
			dialog.set_value("parca", `${item_code} - ${item_name}`);
		});
	};

	// Fired after picking an item from the awesomplete dropdown.
	control.$input.on("awesomplete-selectcomplete", refresh);
	// A code typed by hand / pasted (applied on blur, Enter or change).
	control.$input.on("blur", refresh).on("change", refresh);
}

frappe.ui.form.on("Workstation", {
	onload(frm) {
		herdem_patch_workstation_dashboard();
	},
	refresh(frm) {
		herdem_patch_workstation_dashboard();
		herdem_add_adhoc_buttons(frm);
		herdem_show_shift_summary(frm);
		herdem_gate_save_button(frm);
	},
	validate(frm) {
		herdem_validate_shift(frm);
	},
});

// Workstation is not a submittable DocType and has no workflow, so Frappe's
// toolbar logic (toolbar.js get_action_status -> can_save() === docstatus 0)
// shows the primary "Save" button even when nothing was changed. Pressing it
// on a clean form still rewrites the record, which bumps `modified` /
// `modified_by` without any real change (no Version entry) and makes audit
// trails misleading.
//
// Show the button only while the form is actually dirty:
//   * on refresh of a clean, saved document -> disable_save() (hides it)
//   * on the first edit -> re-enable it and re-render the toolbar action
// New documents keep the default behaviour, they must be saveable right away.
function herdem_gate_save_button(frm) {
	if (!frm || frm.is_new()) {
		return;
	}

	// refresh() runs on every reload; keep a single handler per form.
	$(frm.wrapper).off("dirty.herdem_save");
	$(frm.wrapper).on("dirty.herdem_save", () => {
		frm.save_disabled = false;
		// `true` = dirty, so set_primary_action() must not clear the custom
		// buttons ("Fason İşlem" / "Acil İşlem") added above.
		frm.toolbar.set_primary_action(true);
	});

	if (!frm.is_dirty()) {
		// `true` keeps the "Not Saved" indicator working for later edits.
		frm.disable_save(true);
	}
}

// Vardiya tipi ve çalışma saatleri zorunlu: yeni bir iş merkezi vardiyasız
// kaydedilirse kapasite/OEE hesapları sessizce yedeğe düşer. Sunucu tarafında
// da aynı kontrol vardır (overrides/workstation.py); buradaki kontrol, boş
// bırakılan satırı sunucu "şimdiki saat" ile doldurmadan önce yakalar.
function herdem_validate_shift(frm) {
	if (!frm.doc.custom_vardiya_tipi) {
		frappe.throw(__("Vardiya Tipi zorunludur."));
	}

	const rows = (frm.doc.working_hours || []).filter(
		(r) => r.enabled === undefined || r.enabled
	);
	if (!rows.length) {
		frappe.throw(
			__(
				"En az bir çalışma saati girmelisiniz. Working Hours tablosuna vardiyanın başlangıç ve bitiş saatini ekleyin."
			)
		);
	}

	rows.forEach((r) => {
		if (!r.start_time || !r.end_time) {
			frappe.throw(
				__("Row #{0}: Başlangıç ve bitiş saati zorunludur.", [r.idx])
			);
		}
	});
}

// Vardiya özeti: günlük net planlanan süre ve vardiya sayısı.
// OEE "Planlanan" süresi bu tanımdan gelir (bkz. herdem_manufacturing/vardiya.py).
function herdem_show_shift_summary(frm) {
	if (!frm.doc || frm.doc.__islocal) return;

	const rows = (frm.doc.working_hours || []).filter(
		(r) => r.start_time != null && r.end_time != null && (r.enabled === undefined || r.enabled)
	);
	if (!rows.length) {
		frm.dashboard.add_indicator(__("Vardiya tanımı yok - OEE yedek süresi kullanılır"), "orange");
		return;
	}

	let net = 0;
	rows.forEach((r) => {
		const gross = herdem_time_to_minutes(r.end_time) - herdem_time_to_minutes(r.start_time);
		net += (gross > 0 ? gross : 0) - (r.custom_planli_mola_dk || 0);
	});
	const hours = Math.max(net, 0) / 60;

	let label = __("Vardiya: {0} x {1} sa", [rows.length, flt(hours, 1)]);
	frm.dashboard.add_indicator(label, rows.length > 1 ? "purple" : "blue");

	if (frm.doc.custom_vardiya_tipi === "Çoklu Vardiya" && rows.length < 2) {
		frm.dashboard.add_indicator(__("Çoklu vardiya seçili ama tek satır var"), "orange");
	}
}

function herdem_time_to_minutes(value) {
	if (!value) return 0;
	const parts = String(value).split(":");
	return (parseInt(parts[0], 10) || 0) * 60 + (parseInt(parts[1], 10) || 0);
}
