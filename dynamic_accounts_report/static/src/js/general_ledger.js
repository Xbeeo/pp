/** @odoo-module */
const { Component } = owl;
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import {useRef, useState, markRaw} from "@odoo/owl";
import { BlockUI } from "@web/core/ui/block_ui";
import { download } from "@web/core/network/download";
import {expandedGroups, formatAmount, saveFilters, loadFilters, toggleId} from "./report_utils";
const actionRegistry = registry.category("actions");
const FILTER_KEY = "general_ledger_filters";

class GeneralLedger extends owl.Component {
    fmt(value) {
        return formatAmount(value);
    }

    saveFilters() {
        const s = this.state;
        saveFilters(FILTER_KEY, {
            date_range: s.date_range, options: s.options, method: s.method,
            selected_journal_list: s.selected_journal_list,
            selected_analytic_list: s.selected_analytic_list,
        });
    }

    setup() {
        super.setup(...arguments);
        this.initial_render = true;
        this.orm = useService('orm');
        this.action = useService('action');
        this.tbody = useRef('tbody');
        this.unfoldButton = useRef('unfoldButton');
        this.state = useState({
            expanded: {},   // groups (accounts / partners) that are open; only their lines are drawn
            account: null,
            account_data: null,
            account_data_list: null,
            account_total: null,
            total_debit: null,
            total_debit_display : null,
            total_credit_display : null,
            total_credit: null,
            currency: null,
            journals: null,
            selected_journal_list: [],
            analytics: null,
            selected_analytic_list: [],
            title: null,
            filter_applied: null,
            account_list: null,
            account_total_list: null,
            date_range: null,
            options: null,
            method: {
                        'accural': true
                    },
        });
        // put back the filters used before opening a record, then load ONCE
        const saved = loadFilters(FILTER_KEY);
        if (saved) {
            this.state.date_range = saved.date_range || null;
            this.state.options = saved.options || null;
            this.state.method = saved.method || this.state.method;
            this.state.selected_journal_list = saved.selected_journal_list || [];
            this.state.selected_analytic_list = saved.selected_analytic_list || [];
        }
        this.load_data();
    }
    formatNumberWithSeparators(number) {
        const parsedNumber = parseFloat(number);
        if (isNaN(parsedNumber)) {
            return "0.00"; // Fallback to 0.00 if the input is invalid
        }
        return parsedNumber.toLocaleString('en-US', {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        });
    }
    async load_data() {
        /**
         * Loads the general ledger with ONE server call (saved filters included).
         */
        const self = this;
        const st = self.state;
        try {
            const data = await self.orm.call("account.general.ledger", "get_filter_values",
                [st.selected_journal_list, st.date_range, st.options, st.selected_analytic_list, st.method]);
            const account_list = [];
            let totalDebitSum = 0;
            let totalCreditSum = 0;
            let currency;
            const account_totals = data['account_totals'] || {};
            for (const key of Object.keys(data)) {
                if (key !== 'account_totals' && key !== 'journal_ids' && key !== 'analytic_ids') {
                    account_list.push(key);
                }
            }
            for (const total of Object.values(account_totals)) {
                currency = total.currency_id;
                totalDebitSum += total.total_debit || 0;
                totalCreditSum += total.total_credit || 0;
                total.total_debit_display = formatAmount(total.total_debit || 0);
                total.total_credit_display = formatAmount(total.total_credit || 0);
                total.balance_display = formatAmount((total.total_debit || 0) - (total.total_credit || 0));
            }
            st.journals = data['journal_ids'];
            st.analytics = data['analytic_ids'];
            st.account = account_list;
            st.account_list = account_list;
            st.account_data = markRaw(data);
            st.account_data_list = st.account_data;
            st.account_total = account_totals;
            st.account_total_list = account_totals;
            st.currency = currency;
            st.total_debit = totalDebitSum.toFixed(2);
            st.total_debit_display = formatAmount(totalDebitSum);
            st.total_credit = totalCreditSum.toFixed(2);
            st.total_credit_display = formatAmount(totalCreditSum);
            st.title = self.props.action.display_name;
            if (self.unfoldButton.el && self.unfoldButton.el.classList.contains("selected-filter")) {
                self.unfoldButton.el.classList.remove("selected-filter");
            }
        } catch (error) {
            console.error("General Ledger: load_data error", error);
        }
    }

    async printPdf(ev) {
        ev.preventDefault();
        var self = this;
        let totals = {
            'total_debit':this.state.total_debit || false,
            'total_debit_display':this.state.total_debit_display || false,
            'total_credit':this.state.total_credit || false,
            'total_credit_display':this.state.total_credit_display || false,
            'currency':this.state.currency  || false,
        }
        var action_title = self.props.action.display_name;
        return self.action.doAction({
            'type': 'ir.actions.report',
            'report_type': 'qweb-pdf',
            'report_name': 'dynamic_accounts_report.general_ledger',
            'report_file': 'dynamic_accounts_report.general_ledger',
            'data': {
                'account': self.state.account,
                'account_data': self.state.account_data,
                'total': self.state.account_total,
                'title': action_title,
                'filters': this.filter(),
                'expanded': expandedGroups(Object.keys(this.state.account_total || {}), this.state.expanded),
                'grand_total': totals,
                'report_name': self.props.action.display_name
            },
            'display_name': self.props.action.display_name,
        });
    }
    async print_xlsx() {
        var self = this;
        let totals = {
            'total_debit':this.state.total_debit,
            'total_debit_display':this.state.total_debit_display || false,
            'total_credit':this.state.total_credit,
            'total_credit_display':this.state.total_credit_display || false,
            'currency':this.state.currency,
        }
        var action_title = self.props.action.display_name;
        var datas = {
            'account': self.state.account,
            'data': self.state.account_data,
            'total': self.state.account_total,
            'title': action_title,
            'filters': this.filter(),
            'expanded': expandedGroups(Object.keys(this.state.account_total || {}), this.state.expanded),
            'grand_total': totals,
        }
        var action = {
            'data': {
                'model': 'account.general.ledger',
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
    gotoJournalEntry(ev) {
        return this.action.doAction({
            type: "ir.actions.act_window",
            res_model: 'account.move',
            res_id: parseInt(ev.target.attributes["data-id"].value, 10),
            views: [[false, "form"]],
            target: "current",
        });
    }
    gotoJournalItem(ev) {
        return this.action.doAction({
            type: "ir.actions.act_window",
            res_model: 'account.move.line',
            name: "Journal Items",
            views: [[false, "list"]],
            domain: [["account_id", "=", parseInt(ev.target.attributes["data-id"].value, 10)]],
            target: "current",
        });
    }
    getDomain() {
        return [];
    }
    async applyFilter(val, ev, is_delete = false) {
        /**
         * Change one filter in the state, save all filters, reload the report.
         */
        this.state.filter_applied = true;
        if (!ev) {
            const target = val.target;
            const value = target.attributes["data-value"] ? target.attributes["data-value"].value : null;
            if (target.name === 'start_date' || target.name === 'end_date') {
                const range = (this.state.date_range && typeof this.state.date_range === 'object')
                    ? {...this.state.date_range} : {};
                if (target.value) {
                    range[target.name] = target.value;
                } else {
                    delete range[target.name];
                }
                this.state.date_range = Object.keys(range).length ? range : null;
            } else if (['month', 'year', 'quarter', 'last-month', 'last-year', 'last-quarter'].includes(value)) {
                this.state.date_range = value;
            } else if (value == 'journal') {
                this.state.selected_journal_list = toggleId(
                    this.state.selected_journal_list, parseInt(target.attributes["data-id"].value, 10));
            } else if (value == 'analytic') {
                this.state.selected_analytic_list = toggleId(
                    this.state.selected_analytic_list, parseInt(target.attributes["data-id"].value, 10));
            } else if (value === 'draft') {
                if (this.state.options && this.state.options.draft) {
                    const {draft, ...updatedOptions} = this.state.options;
                    this.state.options = updatedOptions;
                } else {
                    this.state.options = {...this.state.options, 'draft': true};
                }
            } else if (value === 'cash-basis') {
                this.state.method = (this.state.method && this.state.method.cash)
                    ? {'accrual': true} : {'cash': true};
            }
        }
        this.saveFilters();
        await this.load_data();
    }

    toggleGroup(name) {
        this.state.expanded = {...this.state.expanded, [name]: !this.state.expanded[name]};
    }

    async unfoldAll(ev) {
        // open every group, or close them all when all are already open
        const names = Object.keys(this.state.account_total || {});
        const allOpen = names.length > 0 && names.every((n) => this.state.expanded[n]);
        const expanded = {};
        if (!allOpen) {
            names.forEach((n) => { expanded[n] = true; });
        }
        this.state.expanded = expanded;
        ev.target.classList.toggle("selected-filter", !allOpen);
    }
    filter() {
    var self=this;
    let startDate, endDate;
    let startYear, startMonth, startDay, endYear, endMonth, endDay;
        if (self.state.date_range){
            const today = new Date();
            if (self.state.date_range === 'year') {
                startDate = new Date(today.getFullYear(), 0, 1);
                endDate = new Date(today.getFullYear(), 11, 31);
            } else if (self.state.date_range === 'quarter') {
                const currentQuarter = Math.floor(today.getMonth() / 3);
                startDate = new Date(today.getFullYear(), currentQuarter * 3, 1);
                endDate = new Date(today.getFullYear(), (currentQuarter + 1) * 3, 0);
            } else if (self.state.date_range === 'month') {
                startDate = new Date(today.getFullYear(), today.getMonth(), 1);
                endDate = new Date(today.getFullYear(), today.getMonth() + 1, 0);
            } else if (self.state.date_range === 'last-month') {
                startDate = new Date(today.getFullYear(), today.getMonth() - 1, 1);
                endDate = new Date(today.getFullYear(), today.getMonth(), 0);
            } else if (self.state.date_range === 'last-year') {
                startDate = new Date(today.getFullYear() - 1, 0, 1);
                endDate = new Date(today.getFullYear() - 1, 11, 31);
            } else if (self.state.date_range === 'last-quarter') {
                const lastQuarter = Math.floor((today.getMonth() - 3) / 3);
                startDate = new Date(today.getFullYear(), lastQuarter * 3, 1);
                endDate = new Date(today.getFullYear(), (lastQuarter + 1) * 3, 0);
            }
            else{
                startDate = new Date(self.state.date_range.start_date);
                endDate = new Date(self.state.date_range.end_date);
            }
        // Get the date components for start and end dates
        if (startDate) {
        startYear = startDate.getFullYear();
        startMonth = startDate.getMonth() + 1;
        startDay = startDate.getDate();
        }
        if (endDate) {
        endYear = endDate.getFullYear();
        endMonth = endDate.getMonth() + 1;
        endDay = endDate.getDate();
        }
        }
        const selectedJournalIDs = Object.values(self.state.selected_journal_list);
        const selectedJournalNames = selectedJournalIDs.map((journalID) => {
          const journal = self.state.journals.find((journal) => journal.id === journalID);
          return journal ? journal.name : '';
        });
        const selectedAnalyticIDs = Object.values(self.state.selected_analytic_list);
        const selectedAnalyticNames = selectedAnalyticIDs.map((analyticID) => {
          const analytic = self.state.analytics.find((analytic) => analytic.id === analyticID);
          return analytic ? analytic.name : '';
        });
        let filters = {
            'journal': selectedJournalNames,
            'analytic': selectedAnalyticNames,
            'account': self.state.selected_analytic_account_rec,
            'options': self.state.options,
            'start_date': null,
            'end_date': null,
        };
        // Check if start and end dates are available before adding them to the filters object
        if (startYear !== undefined && startMonth !== undefined && startDay !== undefined &&
            endYear !== undefined && endMonth !== undefined && endDay !== undefined) {
            filters['start_date'] = `${startYear}-${startMonth < 10 ? '0' : ''}${startMonth}-${startDay < 10 ? '0' : ''}${startDay}`;
            filters['end_date'] = `${endYear}-${endMonth < 10 ? '0' : ''}${endMonth}-${endDay < 10 ? '0' : ''}${endDay}`;
        }
        return filters
    }
}
GeneralLedger.defaultProps = {
    resIds: [],
};
GeneralLedger.template = 'gl_template_new';
actionRegistry.add("gen_l", GeneralLedger);
