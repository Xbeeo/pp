/** @odoo-module */
const { Component } = owl;
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import {useRef, useState, markRaw} from "@odoo/owl";
import { BlockUI } from "@web/core/ui/block_ui";
import { download } from "@web/core/network/download";
import { formatFloat } from "@web/core/utils/numbers";
import {expandedGroups, formatAmount, saveFilters, loadFilters, fetchAnalytics, toggleId} from "./report_utils";
const actionRegistry = registry.category("actions");
const today = luxon.DateTime.now();

class AgedReceivable extends owl.Component {
    fmt(value) {
        return formatAmount(value);
    }

    // Analytic dropdown: click toggles an analytic account and reloads the report
    async toggleAnalytic(ev) {
        const id = parseInt(ev.currentTarget.dataset.id, 10);
        this.state.selected_analytic_list = toggleId(this.state.selected_analytic_list, id);
        await this.onAnalyticChange();
    }

    async setup() {
        super.setup(...arguments);
        this.initial_render = true;
        this.orm = useService('orm');
        this.action = useService('action');
        this.tbody = useRef('tbody');
        this.date_range = useRef('date_to');
        this.unfoldButton = useRef('unfoldButton');
        this.state = useState({
            expanded: {},   // groups (accounts / partners) that are open; only their lines are drawn
            move_line: null,
            data: null,
            total: null,
            currency: null,
            total_debit: null,
            diff0_sum: null,
            diff1_sum: null,
            diff2_sum: null,
            diff3_sum: null,
            diff4_sum: null,
            diff5_sum: null,
            selected_partner: [],
            selected_partner_rec: [],
            end_date: '',
            analytics: [],
            selected_analytic_list: [],
        });
        fetchAnalytics(this.orm).then((list) => { this.state.analytics = list; });
        // put back the filters used before opening a record, then load ONCE
        const saved = loadFilters("aged_receivable_filters");
        if (saved) {
            this.state.end_date = saved.end_date || '';
            this.state.selected_partner = saved.selected_partner || [];
            this.state.selected_partner_rec = saved.selected_partner_rec || [];
            this.state.selected_analytic_list = saved.selected_analytic_list || [];
        }
        this.load_data();
    }
    saveFilters() {
        saveFilters("aged_receivable_filters", {
            end_date: this.state.end_date,
            selected_partner: this.state.selected_partner,
            selected_partner_rec: this.state.selected_partner_rec,
            selected_analytic_list: this.state.selected_analytic_list,
        });
    }

    async load_data() {
        /**
         * Loads the report with ONE server call (saved filters included).
         */
        const self = this;
        const model = "age.receivable.report";
        try {
            const st = self.state;
            const filtered = st.end_date || st.selected_partner.length || st.selected_analytic_list.length;
            const data = filtered
                ? await self.orm.call(model, "get_filter_values", [st.end_date || false, st.selected_partner, st.selected_analytic_list])
                : await self.orm.call(model, "view_report", []);
            const move_line_list = [];
            let totals = {};
            const sums = [0, 0, 0, 0, 0, 0];
            let total = 0;
            let currency;
            for (const index in data) {
                if (index !== 'partner_totals') {
                    move_line_list.push(index);
                } else {
                    totals = data[index];
                }
            }
            for (const moveLine of Object.values(totals)) {
                currency = moveLine.currency_id;
                for (let i = 0; i < 6; i++) {
                    sums[i] += moveLine['diff' + i + '_sum'] || 0;
                }
                total += moveLine.debit_sum || 0;
            }
            st.data = markRaw(data);
            st.move_line = move_line_list;
            st.total = totals;
            st.currency = currency;
            st.total_debit = total;
            for (let i = 0; i < 6; i++) {
                st['diff' + i + '_sum'] = sums[i];
            }
            st.diff0_sum_display = formatAmount(sums[0]);
            st.diff1_sum_display = formatAmount(sums[1]);
            st.diff2_sum_display = formatAmount(sums[2]);
            st.diff3_sum_display = formatAmount(sums[3]);
            st.diff4_sum_display = formatAmount(sums[4]);
            st.diff5_sum_display = formatAmount(sums[5]);
            st.total_debit_display = formatAmount(total);
        } catch (error) {
            console.error("AgedReceivable: load_data error", error);
        }
    }

    async onAnalyticChange() {
        this.saveFilters();
        await this.load_data();
    }

    gotoJournalEntry(ev) {
        /**
         * Navigates to the journal entry form view based on the selected event target.
         *
         * @param {Event} ev - The event object triggered by the action.
         * @returns {Promise} - A promise that resolves to the result of the action.
         */
        return this.action.doAction({
            type: "ir.actions.act_window",
            res_model: 'account.move',
            res_id: parseInt(ev.target.attributes["data-id"].value, 10),
            views: [[false, "form"]],
            target: "current",
        });
    }
    gotoJournalItem(ev) {
        /**
         * Navigates to the journal items list view based on the selected event target.
         *
         * @param {Event} ev - The event object triggered by the action.
         * @returns {Promise} - A promise that resolves to the result of the action.
         */
        return this.action.doAction({
            type: "ir.actions.act_window",
            res_model: 'account.move.line',
            name: "Journal Items",
            views: [[false, "list"]],
            domain: [["partner_id", "=", parseInt(ev.target.attributes["data-id"].value, 10)], ['account_type', 'in', ['asset_receivable']]],
            target: "current",
        });
    }
    openPartner(ev) {
        /**
         * Opens the partner form view based on the selected event target.
         *
         * @param {Event} ev - The event object triggered by the action.
         * @returns {Promise} - A promise that resolves to the result of the action.
         */
        return this.action.doAction({
            type: "ir.actions.act_window",
            res_model: 'res.partner',
            res_id: parseInt(ev.target.attributes["data-id"].value, 10),
            views: [[false, "form"]],
            target: "current",
        });
    }
    toggleGroup(name) {
        this.state.expanded = {...this.state.expanded, [name]: !this.state.expanded[name]};
    }

    async unfoldAll(ev) {
        // open every group, or close them all when all are already open
        const names = this.state.move_line || [];
        const allOpen = names.length > 0 && names.every((n) => this.state.expanded[n]);
        const expanded = {};
        if (!allOpen) {
            names.forEach((n) => { expanded[n] = true; });
        }
        this.state.expanded = expanded;
        ev.target.classList.toggle("selected-filter", !allOpen);
    }
    async printPdf(ev) {
        /**
         * Generates and displays a PDF report for the partner ledger.
         *
         * @param {Event} ev - The event object triggered by the action.
         * @returns {Promise} - A promise that resolves to the result of the action.
         */
        ev.preventDefault();
        var self = this;
        var action_title = self.props.action.display_name;
        let totals = {
            'diff0_sum':this.state.diff0_sum,
            'diff0_sum_display':this.state.diff0_sum_display,
            'diff1_sum':this.state.diff1_sum,
            'diff1_sum_display':this.state.diff1_sum_display,
            'diff2_sum':this.state.diff2_sum,
            'diff2_sum_display':this.state.diff2_sum_display,
            'diff3_sum':this.state.diff3_sum,
            'diff3_sum_display':this.state.diff3_sum_display,
            'diff4_sum':this.state.diff4_sum,
            'diff4_sum_display':this.state.diff4_sum_display,
            'diff5_sum':this.state.diff5_sum,
            'diff5_sum_display':this.state.diff5_sum_display,
            'total_debit':this.state.total_debit,
            'total_debit_display':this.state.total_debit_display,
            'currency':this.state.currency,
        }
        return self.action.doAction({
            'type': 'ir.actions.report',
            'report_type': 'qweb-pdf',
            'report_name': 'dynamic_accounts_report.aged_receivable',
            'report_file': 'dynamic_accounts_report.aged_receivable',
            'data': {
                'move_lines': self.state.move_line,
                'data': self.state.data,
                'total': self.state.total,
                'filters': this.filter(),
                'expanded': expandedGroups(this.state.move_line, this.state.expanded),
                'grand_total': totals,
                'title': action_title,
                'report_name': self.props.action.display_name
            },
            'display_name': self.props.action.display_name,
        });
    }
    filter() {
        let filters = {
            'partner': this.state.selected_partner_rec,
            'end_date': this.state.end_date,
        };
        return filters
    }
    async print_xlsx() {
        /**
         * Generates and downloads an XLSX report for the partner ledger.
         */
        var self = this;
        var action_title = self.props.action.display_name;
        let totals = {
            'diff0_sum':this.state.diff0_sum,
            'diff1_sum':this.state.diff1_sum,
            'diff2_sum':this.state.diff2_sum,
            'diff3_sum':this.state.diff3_sum,
            'diff4_sum':this.state.diff4_sum,
            'diff5_sum':this.state.diff5_sum,
            'total_debit':this.state.total_debit,
        }
        var datas = {
            'move_lines': self.state.move_line,
            'data': self.state.data,
            'total': self.state.total,
            'filters': this.filter(),
            'expanded': expandedGroups(this.state.move_line, this.state.expanded),
            'grand_total': totals,
            'title': action_title,
        }
        var action = {
            'data': {
                'model': 'age.receivable.report',
                'data': JSON.stringify(datas),
                'output_format': 'xlsx',
                'report_action': self.props.action.xml_id,
                'report_name': action_title,
            },
        };
        BlockUI;
        await download({
            url: '/xlsx_report',
            data: action.data,
            complete: () => unblockUI,
            error: (error) => self.call('crash_manager', 'rpc_error', error),
        });
    }
    async applyFilter(ev, e, is_delete = false) {
        /**
         * Date buttons / date box -> end date. Then save the filters and reload.
         */
        const target = ev && ev.target;
        const value = target && target.attributes && target.attributes["data-value"]
            ? target.attributes["data-value"].value : null;
        if (value === 'today') {
            this.state.end_date = today.toFormat('yyyy-MM-dd');
        } else if (value === 'last-month-end') {
            this.state.end_date = today.startOf('month').minus({ days: 1 }).toFormat('yyyy-MM-dd');
        } else if (value === 'last-quarter-end') {
            this.state.end_date = today.startOf('quarter').minus({ days: 1 }).toFormat('yyyy-MM-dd');
        } else if (value === 'last-year-end') {
            this.state.end_date = today.startOf('year').minus({ days: 1 }).toFormat('yyyy-MM-dd');
        } else if (target && target.name === 'end_date') {
            this.state.end_date = target.value || '';
        } else if (e && e.input && e.input.attributes.placeholder.value == 'Partner' && !is_delete) {
            this.state.selected_partner.push(ev[0].id);
            this.state.selected_partner_rec.push(ev[0]);
        } else if (is_delete) {
            const index = this.state.selected_partner_rec.indexOf(ev);
            this.state.selected_partner_rec.splice(index, 1);
            this.state.selected_partner = this.state.selected_partner_rec.map((rec) => rec.id);
        }
        this.saveFilters();
        await this.load_data();
    }

    getDomain() {
        return [];
    }
}
AgedReceivable.template = 'age_r_template_new';
AgedReceivable.defaultProps = {
    resIds: [],
};
actionRegistry.add("age_r", AgedReceivable);
