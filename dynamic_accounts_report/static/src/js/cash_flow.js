/** @odoo-module */
const {Component} = owl;
import {registry} from "@web/core/registry";
import {useService} from "@web/core/utils/hooks";
import {useRef, useState, markRaw} from "@odoo/owl";
import {BlockUI} from "@web/core/ui/block_ui";
import {download} from "@web/core/network/download";
import {expandedGroups, formatAmount, fetchAnalytics, toggleId} from "./report_utils";

const actionRegistry = registry.category("actions");

class CashBook extends owl.Component {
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
        this.dialog = useService("dialog");
        this.tbody = useRef('tbody');
        this.unfoldButton = useRef('unfoldButton');
        this.state = useState({
            expanded: {},   // groups (accounts / partners) that are open; only their lines are drawn
            move_line: null,
            data: null,
            total: null,
            accounts: null,
            filter_applied: null,
            selected_partner: [],
            selected_partner_rec: [],
            date_range: null,
            options: null,
            selected_account_list: [],
            total_debit: null,
            total_debit_display: null,
            total_credit: null,
            total_credit_display: null,
            currency: null,
            message_list: [],
            analytics: [],
            selected_analytic_list: [],
        });
        fetchAnalytics(this.orm).then((list) => { this.state.analytics = list; });
        this.restoreFilters();
        await this.load_data();

    }

    saveFilters() {
        const filters = {
            selected_partner: this.state.selected_partner || [],
            selected_partner_rec: this.state.selected_partner_rec || [],
            date_range: this.state.date_range || null,
            options: this.state.options || {},
            selected_account_list: this.state.selected_account_list || [],
            selected_analytic_list: this.state.selected_analytic_list || [],
            filter_applied: this.state.filter_applied || false,
        };

        sessionStorage.setItem(
            "cash_book_filters",
            JSON.stringify(filters)
        );
    }

    restoreFilters() {
        const savedFilters = sessionStorage.getItem("cash_book_filters");

        if (!savedFilters) {
            return;
        }

        try {
            const filters = JSON.parse(savedFilters);

            this.state.selected_partner = filters.selected_partner || [];
            this.state.selected_partner_rec = filters.selected_partner_rec || [];
            this.state.date_range = filters.date_range || null;
            this.state.options = filters.options || {};
            this.state.selected_account_list = filters.selected_account_list || [];
            this.state.selected_analytic_list = filters.selected_analytic_list || [];
            this.state.filter_applied = filters.filter_applied || false;
        } catch (error) {
            console.error("Cash Book filters restore error:", error);
            sessionStorage.removeItem("cash_book_filters");
        }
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
         * Loads the cash book. ONE data call: with the saved filters when
         * there are any, otherwise the default view.
         */
        const self = this;
        const model = "cash.book.report";
        try {
            let data;
            if (self.state.filter_applied) {
                data = await self.orm.call(model, "get_filter_values", [
                    self.state.selected_partner,
                    self.state.date_range,
                    self.state.selected_account_list,
                    self.state.options,
                    self.state.selected_analytic_list,
                ]);
                self.state.accounts = await self.orm.call(model, "get_accounts", []);
            } else {
                data = await self.orm.call(model, "view_report", []);
                self.state.accounts = data.accounts || [];
            }
            const move_line_list = [];
            let totals = {};
            let totalDebitSum = 0;
            let totalCreditSum = 0;
            let currency;
            for (const key in data) {
                if (key === 'move_lines_total') {
                    totals = data[key];
                } else if (key !== 'accounts') {
                    move_line_list.push(key);
                }
            }
            for (const moveLine of Object.values(totals)) {
                currency = moveLine.currency_id;
                totalDebitSum += moveLine.total_debit || 0;
                totalCreditSum += moveLine.total_credit || 0;
            }
            self.state.data = markRaw(data);
            self.state.move_line = move_line_list;
            self.state.total = totals;
            self.state.currency = currency;
            self.state.total_debit = totalDebitSum.toFixed(2);
            self.state.total_debit_display = formatAmount(totalDebitSum);
            self.state.total_credit = totalCreditSum.toFixed(2);
            self.state.total_credit_display = formatAmount(totalCreditSum);
            if (self.unfoldButton.el && self.unfoldButton.el.classList.contains("selected-filter")) {
                self.unfoldButton.el.classList.remove("selected-filter");
            }
        } catch (error) {
            console.error("Cash Book: load_data error", error);
        }
    }

    async onAnalyticChange() {
        this.state.filter_applied = true;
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

    getDomain() {
        return [];
    }

    async printPdf(ev) {
        /**
         * Generates and displays a PDF report for the cash book.
         *
         * @param {Event} ev - The event object triggered by the action.
         * @returns {Promise} - A promise that resolves to the result of the action.
         */
        ev.preventDefault();
        var self = this;
        let totals = {
            'total_debit': this.state.total_debit,
            'total_debit_display': this.state.total_debit_display,
            'total_credit': this.state.total_credit,
            'total_credit_display': this.state.total_credit_display,
            'currency': this.state.currency,
        }
        var action_title = self.props.action.display_name;
        return self.action.doAction({
            'type': 'ir.actions.report',
            'report_type': 'qweb-pdf',
            'report_name': 'dynamic_accounts_report.bank_book',
            'report_file': 'dynamic_accounts_report.bank_book',
            'data': {
                'move_lines': self.state.move_line,
                'filters': this.filter(),
                'expanded': expandedGroups(this.state.move_line, this.state.expanded),
                'grand_total': totals,
                'data': self.state.data,
                'total': self.state.total,
                'title': action_title,
                'report_name': self.props.action.display_name
            },
            'display_name': self.props.action.display_name,
        });
    }

    filter() {
        var self = this;
        let startDate, endDate;
        let startYear, startMonth, startDay, endYear, endMonth, endDay;
        if (self.state.date_range) {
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
            } else {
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
        const selectedAccountIDs = Object.values(self.state.selected_account_list);
        const selectedAccountNames = selectedAccountIDs.map((accountID) => {
            const matchingAccount = Object.values(self.state.accounts).find(account => account.id === accountID);
            return matchingAccount ? matchingAccount.display_name : '';
        });
        let filters = {
            'partner': self.state.selected_partner_rec,
            'account': selectedAccountNames,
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

    async print_xlsx() {
        /**
         * Generates and downloads an XLSX report for the cash book.
         */
        var self = this;
        var action_title = self.props.action.display_name;
        let totals = {
            'total_debit': this.state.total_debit,
            'total_debit_display': this.state.total_debit_display,
            'total_credit': this.state.total_credit,
            'total_credit_display': this.state.total_credit_display,
            'currency': this.state.currency,
        }
        var datas = {
            'move_lines': self.state.move_line,
            'data': self.state.data,
            'total': self.state.total,
            'title': action_title,
            'filters': this.filter(),
            'expanded': expandedGroups(this.state.move_line, this.state.expanded),
            'grand_total': totals,
        }
        var action = {
            'data': {
                'model': 'cash.book.report',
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

    async applyFilter(val, ev, is_delete = false) {
        /**
         * Applies filters to the cash book report based on the provided values.
         *
         * @param {any} val - The value of the filter.
         * @param {Event} ev - The event object triggered by the action.
         * @param {boolean} is_delete - Indicates whether the filter value is being deleted.
         * @returns {void}
         */
        let move_line_list = []
        let move_line_value = []
        let move_line_totals = ''
        this.state.move_line = null
        this.state.data = null
        this.state.total = null
        this.state.filter_applied = true;
        let totalDebitSum = 0;
        let totalCreditSum = 0;
        if (ev) {
            if (ev.input && ev.input.attributes.placeholder.value == 'Partner' && !is_delete) {
                this.state.selected_partner.push(val[0].id)
                this.state.selected_partner_rec.push(val[0])
            } else if (is_delete) {
                let index = this.state.selected_partner_rec.indexOf(val)
                this.state.selected_partner_rec.splice(index, 1)
                this.state.selected_partner = this.state.selected_partner_rec.map((rec) => rec.id)
            }
        } else {
            if (val.target.name === 'start_date') {
                this.state.date_range = {
                    ...this.state.date_range,
                    start_date: val.target.value
                };
            } else if (val.target.name === 'end_date') {
                this.state.date_range = {
                    ...this.state.date_range,
                    end_date: val.target.value
                };
            } else if (val.target.attributes["data-value"].value == 'month') {
                this.state.date_range = val.target.attributes["data-value"].value
            } else if (val.target.attributes["data-value"].value == 'year') {
                this.state.date_range = val.target.attributes["data-value"].value
            } else if (val.target.attributes["data-value"].value == 'quarter') {
                this.state.date_range = val.target.attributes["data-value"].value
            } else if (val.target.attributes["data-value"].value == 'last-month') {
                this.state.date_range = val.target.attributes["data-value"].value
            } else if (val.target.attributes["data-value"].value == 'last-year') {
                this.state.date_range = val.target.attributes["data-value"].value
            } else if (val.target.attributes["data-value"].value == 'last-quarter') {
                this.state.date_range = val.target.attributes["data-value"].value
            } else if (val.target.attributes["data-value"].value === 'draft') {
                if (this.state.options && this.state.options.draft) {
                    const {draft, ...updatedOptions} = this.state.options;
                    this.state.options = updatedOptions;
                } else {
                    this.state.options = {...this.state.options, 'draft': true};
                }
            } else if (val.target.attributes["data-value"].value == 'account') {
                this.state.selected_account_list = toggleId(
                    this.state.selected_account_list, parseInt(val.target.attributes["data-id"].value, 10));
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
        const names = this.state.move_line || [];
        const allOpen = names.length > 0 && names.every((n) => this.state.expanded[n]);
        const expanded = {};
        if (!allOpen) {
            names.forEach((n) => { expanded[n] = true; });
        }
        this.state.expanded = expanded;
        ev.target.classList.toggle("selected-filter", !allOpen);
    }
}

CashBook.defaultProps = {
    resIds: [],
};
CashBook.template = 'csh_b_template_new';
actionRegistry.add("csh_b", CashBook);
