/** @odoo-module **/
const { Component } = owl;
const now = new Date();
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { useRef, useState, onPatched } from "@odoo/owl";
import { saveFilters, loadFilters } from "./report_utils";
import { BlockUI } from "@web/core/ui/block_ui";
import { download } from "@web/core/network/download";
const actionRegistry = registry.category("actions");
const FILTER_KEY = "balance_sheet_filters";

class BalanceSheet extends owl.Component {
    async setup() {
        super.setup(...arguments);
        this.initial_render = true;
        this.orm = useService('orm');
        this.action = useService('action');
        this.tbody = useRef('tbody');
        this.posted = useRef('posted');
        this.period = useRef('periods');
        this.period_year = useRef('period_year');
        this.draft = useRef('draft');
        this.date_from_ref = useRef('date_from');
        this.date_to_ref = useRef('date_to');
        this.state = useState({
            data: null,
            filter_data: null,
            year : [now.getFullYear()],
            comparison: false,
            comparison_type: null,
        });
        // hooks must be registered before the first await in setup()
        onPatched(() => {
            if (this.saved && !this.savedShown && this.state.filter_data) {
                this.savedShown = true;
                this.showSavedFilters();
            }
        });
        // The filters live on the server in the "wizard" record. Reuse the SAME record
        // when coming back to the report, so every filter is still there.
        const saved = loadFilters(FILTER_KEY);
        this.wizard_id = null;
        if (saved && saved.wizard_id) {
            try {
                const found = await this.orm.search("dynamic.balance.sheet.report", [["id", "=", saved.wizard_id]]);
                if (found.length) {
                    this.wizard_id = saved.wizard_id;
                    this.state.comparison = saved.comparison || false;
                    this.state.comparison_type = saved.comparison_type || null;
                    this.state.year = saved.year || [now.getFullYear()];
                    this.saved = saved;
                }
            } catch (e) {
                console.error("Balance Sheet: could not reuse the saved filters", e);
            }
        }
        if (!this.wizard_id) {
            this.wizard_id = await this.orm.call("dynamic.balance.sheet.report", "create", [{}]) | null;
        }
        this.load_data(self.initial_render = true);
    }

    // Draw the filter labels / highlights again (they are plain HTML, not state)
    async showSavedFilters() {
        if (!this.saved) {
            return;
        }
        try {
            const [w] = await this.orm.read("dynamic.balance.sheet.report", [this.wizard_id],
                ["date_from", "date_to", "journal_ids", "account_ids", "analytic_ids", "target_move"]);
            if (!w) {
                return;
            }
            const root = this.date_to_ref.el && this.date_to_ref.el.closest('.fin_report');
            if (!root) {
                return;
            }
            const start = this.date_from_ref.el && this.date_from_ref.el.querySelector('input');
            const end = this.date_to_ref.el && this.date_to_ref.el.querySelector('input');
            if (start) { start.value = w.date_from || ''; }
            if (end) { end.value = w.date_to || ''; }
            const fill = async (model, ids, field, cssLabel, cssMenu) => {
                if (!ids.length) { return; }
                const recs = await this.orm.read(model, ids, [field]);
                const label = root.querySelector(cssLabel);
                if (label) { label.innerHTML = recs.map((r) => r[field]).join(','); }
                root.querySelectorAll(cssMenu + ' .dropdown-item').forEach((item) => {
                    const idEl = item.querySelector('span.d-none');
                    if (idEl && ids.includes(parseInt(idEl.textContent, 10))) {
                        item.classList.add('selected-filter');
                    }
                });
            };
            await fill("account.journal", w.journal_ids, "code", ".code", ".journals_filter");
            await fill("account.account", w.account_ids, "name", ".account", ".accounts_filter");
            await fill("account.analytic.account", w.analytic_ids, "name", ".analytic", ".analytic_filter");
            const target = root.querySelector('.target');
            if (target) { target.innerHTML = w.target_move; }
            const btn = w.target_move === 'draft' ? this.draft.el : this.posted.el;
            if (btn) { btn.classList.add('selected-filter'); }
        } catch (e) {
            console.error("Balance Sheet: could not show the saved filters", e);
        }
    }

    saveFilters() {
        saveFilters(FILTER_KEY, {
            wizard_id: this.wizard_id,
            comparison: this.state.comparison,
            comparison_type: this.state.comparison_type,
            year: this.state.year,
        });
    }
    async load_data() {
    /**
     * Loads the data for the balance sheet report.
     */
        var self = this;
        var action_title = self.props.action.display_name;
        try {
            var self = this;
            let data = await self.orm.call("dynamic.balance.sheet.report", "view_report", [this.wizard_id,this.state.comparison,this.state.comparison_type]);
            self.state.data = data[0]
            self.state.datas = data[2]
            self.state.filter_data = data[1]
            self.state.title = action_title
            self.saveFilters()
        }
        catch (el) {
            window.location.href
        }
    }
    async show_gl(ev) {
    /**
        * Shows the General Ledger view by triggering an action.
        *
        * @param {Event} ev - The event object triggered by the action.
        * @returns {Promise} - A promise that resolves to the result of the action.
        */
        return this.action.doAction({
            type: 'ir.actions.client',
            name: 'General Ledger',
            tag: 'gen_l',
        });
    }
    async print_pdf(ev) {
        /**
        * Print PDF Method
        * This method is triggered when the "Print PDF" button is clicked.
        * It retrieves the report data and performs an action to generate and download a PDF report.
        */
        ev.preventDefault();
        var self = this;
        let data = await self.orm.call("dynamic.balance.sheet.report", "view_report", [this.wizard_id,this.state.comparison,this.state.comparison_type]);
        self.state.data = data[0]
        self.state.datas = data[2]
        return self.action.doAction({
            'type': 'ir.actions.report',
            'report_type': 'qweb-pdf',
            'report_name': 'dynamic_accounts_report.balance_sheet',
            'report_file': 'dynamic_accounts_report.balance_sheet',
            'data': {
                'data': self.state,
                'report_name': self.props.action.display_name
            },
            'display_name': self.props.action.display_name,
        });
    }
    async print_xlsx(ev) {
         /**
         * Generates and downloads an XLSX report based on the profit and loss data.
         *
         * @param {Event} ev - The event object triggered by the action.
         */
        var self = this;
        let data = await self.orm.call("dynamic.balance.sheet.report", "view_report", [this.wizard_id,this.state.comparison,this.state.comparison_type]);
        self.state.data = data[0]
        self.state.datas = data[2]
        var action = {
            'data': {
                'model': 'dynamic.balance.sheet.report',
                'data': JSON.stringify(self.state),
                'output_format': 'xlsx',
                'report_name': self.props.action.display_name,
                'report_action': self.props.action.xml_id,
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
    async apply_journal(ev) {
     /**
        * Applies journal filtering based on the selected option in an event target.
        *
        * @param {Event} ev - The event object triggered by the action.
        */
        self = this
        if (ev.target.classList.contains("selected-filter")) {
            ev.target.classList.remove('selected-filter')
        }
        else {
            ev.target.classList.add('selected-filter')
        }
        this.filter = ({
            'journal_ids': ev.target.querySelector('span').textContent,
        })
        let res = await self.orm.call("dynamic.balance.sheet.report", "filter", [this.wizard_id, this.filter,]);
        ev.delegateTarget.querySelector('.code').innerHTML = res[0].journal_ids;
        self.initial_render = false;
        self.load_data(self.initial_render);
    }
    async apply_account(ev) {
     /**
        * Applies account filtering based on the selected option in an event target.
        *
        * @param {Event} ev - The event object triggered by the action.
        */
        self = this
        if (ev.target.classList.contains("selected-filter")) {
            ev.target.classList.remove('selected-filter')
        }
        else {
            ev.target.classList.add('selected-filter')
        }
        this.filter = ({
            'account_ids': ev.target.querySelector('span').textContent,
        })
        let res = await self.orm.call("dynamic.balance.sheet.report", "filter", [this.wizard_id, this.filter,]);
        ev.delegateTarget.querySelector('.account').innerHTML = res[0].account_ids;
        self.initial_render = false;
        self.load_data(self.initial_render);
    }
    async apply_analytic_accounts(ev) {
    /**
     * Applies analytic accounts filtering based on the selected option in an event target.
     *
     * @param {Event} ev - The event object triggered by the action.
     */
        self = this
        if (ev.target.classList.contains("selected-filter")) {
            ev.target.classList.remove('selected-filter')
        }
        else {
            ev.target.classList.add('selected-filter')
        }
        this.filter = ({
            'analytic_ids': ev.target.querySelector('span').textContent,
        })
        let res = await self.orm.call("dynamic.balance.sheet.report", "filter", [this.wizard_id, this.filter,]);
        ev.delegateTarget.querySelector('.analytic').innerHTML = res[0].analytic_ids;
        self.initial_render = false;
        self.load_data(self.initial_render);
    }
    async apply_entries(ev) {
    /**
     * Applies the selected entries filter and triggers data loading based on the selected filter class.
     * @param {Event} ev - The event object triggered by the entries filter selection.
     * @returns {Promise<void>} - A promise that resolves when the data is loaded.
     */
        self = this;
        ev.target.classList.add('selected-filter')
        if (ev.target.value == 'draft') {
            this.posted.el.classList.remove('selected-filter')
        } else {
            this.draft.el.classList.remove('selected-filter')
        }
        this.filter = ({
            'target': ev.target.value
        })
        let res = await self.orm.call("dynamic.balance.sheet.report", "filter", [this.wizard_id, this.filter,]);
        ev.delegateTarget.querySelector('.target').innerHTML = res[0].target_move;
        self.initial_render = false;
        self.load_data(self.initial_render);
    }
    async unfoldAll(ev) {
    /**
     * Unfolds or collapses all table rows based on the selected filter class.
     * @param {Event} ev - The event object triggered by the unfolding action.
     * @returns {void}
     */
        if (!ev.target.classList.contains("selected-filter")) {
            for (var length = 0; length < this.tbody.el.children.length; length++) {
                  this.tbody.el.children[length].classList.add('show')
            }
            ev.target.classList.add("selected-filter");
        } else {
            for (var length = 0; length < this.tbody.el.children.length; length++) {
                this.tbody.el.children[length].classList.remove('show')
            }
            ev.target.classList.remove("selected-filter");
        }
    }
    async apply_date(ev){
    /**
     * Applies the selected date filter and triggers data loading based on the selected filter value.
     * @param {Event} ev - The event object triggered by the date selection.
     * @returns {Promise<void>} - A promise that resolves when the data is loaded.
     */
        self = this
        if (ev.target.name === 'start_date') {
                this.filter = {
                    ...this.filter,
                    date_from: ev.target.value
                };
        } else if (ev.target.name === 'end_date') {
                this.filter = {
                    ...this.filter,
                    date_to: ev.target.value
                };
        } else if (ev.target.attributes["data-value"].value == 'month') {
                this.filter = ev.target.attributes["data-value"].value
        } else if (ev.target.attributes["data-value"].value == 'year') {
                this.filter = ev.target.attributes["data-value"].value
        } else if (ev.target.attributes["data-value"].value == 'quarter') {
            this.filter = ev.target.attributes["data-value"].value
        } else if (ev.target.attributes["data-value"].value == 'last-month') {
            this.filter = ev.target.attributes["data-value"].value
        } else if (ev.target.attributes["data-value"].value == 'last-year') {
            this.filter = ev.target.attributes["data-value"].value
        } else if (ev.target.attributes["data-value"].value == 'last-quarter') {
            this.filter = ev.target.attributes["data-value"].value
        }
        let res = await self.orm.call("dynamic.balance.sheet.report", "filter", [this.wizard_id, this.filter]);
        self.initial_render = false;
        await self.load_data(self.initial_render);
    }
    onPeriodChange(ev){
        this.period_year.el.value = ev.target.value
    }
    onPeriodYearChange(ev){
        this.period.el.value = ev.target.value
    }
    async applyComparisonPeriod(){
        this.state.comparison  = this.period.el.value
        this.state.comparison_type = "month"
        let monthNamesShort = [ "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec" ]
        let res = await this.orm.call("dynamic.balance.sheet.report", "comparison_filter", [this.wizard_id, this.state.comparison]);
        this.state.year = [monthNamesShort[now.getMonth()]+'  ' + now.getFullYear()]
        for (var length = 0; length < res.length; length++) {
                const dateObject = new Date(res[length]['date_to']);
                this.state.year.push(monthNamesShort[dateObject.getMonth()]+'  ' + dateObject.getFullYear())
            }
        this.load_data(self.initial_render);
    }
    async applyComparisonYear(){
        this.state.comparison = this.period_year.el.value
        this.state.comparison_type = "year"
        let res = await this.orm.call("dynamic.balance.sheet.report", "comparison_filter_year", [this.wizard_id, this.state.comparison]);
        this.state.year = [now.getFullYear()]
        for (var length = 0; length < res.length; length++) {
                const dateObject = new Date(res[length]['date_to']);
                this.state.year.push(dateObject.getFullYear())
            }
        this.load_data(self.initial_render);
    }
    apply_comparison() {
        this.state.comparison = false
        this.state.comparison_type = null
        this.state.year = [now.getFullYear()]
        this.load_data();
    }

}
BalanceSheet.template = 'bls_template_new';
actionRegistry.add("bl_s", BalanceSheet);