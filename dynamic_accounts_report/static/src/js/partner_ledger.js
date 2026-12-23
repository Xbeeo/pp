/** @odoo-module */
const {Component} = owl;
import {registry} from "@web/core/registry";
import {useService} from "@web/core/utils/hooks";
import {useRef, useState, markRaw} from "@odoo/owl";
import {BlockUI} from "@web/core/ui/block_ui";
import {download} from "@web/core/network/download";
// [NAYA] Odoo ka built-in multi partner selector (search + chips)
import {MultiRecordSelector} from "@web/core/record_selectors/multi_record_selector";
import {expandedGroups, formatAmount, saveFilters, loadFilters, fetchAnalytics, toggleId} from "./report_utils";

const actionRegistry = registry.category("actions");

// [NAYA] Browser ki sessionStorage mein filter jis naam se save hoga.
// Har report ka apna alag naam rakhna taake filters aapas mein na milein.
const FILTER_KEY = "partner_ledger_filters";

class PartnerLedger extends owl.Component {
    fmt(value) {
        return formatAmount(value);
    }

    // Analytic dropdown: click toggles an analytic account and reloads the report
    async toggleAnalytic(ev) {
        const id = parseInt(ev.currentTarget.dataset.id, 10);
        this.state.selected_analytic_list = toggleId(this.state.selected_analytic_list, id);
        await this.onAnalyticChange();
    }

    setup() {
        super.setup(...arguments);
        this.initial_render = true;
        this.orm = useService('orm');
        this.action = useService('action');
        this.tbody = useRef('tbody');
        this.unfoldButton = useRef('unfoldButton');
        this.dialog = useService("dialog");
        this.state = useState({
            expanded: {},   // groups (accounts / partners) that are open; only their lines are drawn
            partners: null,
            data: null,
            total: null,
            title: null,
            currency: null,
            filter_applied: null,
            selected_partner: [],
            selected_partner_rec: [],
            total_debit: null,
            total_debit_display: null,
            total_credit: null,
            partner_list: null,
            total_list: null,
            date_range: null,
            account: null,
            options: null,
            message_list: [],
            analytics: [],
            selected_analytic_list: [],
        });
        fetchAnalytics(this.orm).then((list) => { this.state.analytics = list; });
        // [NAYA] Pehle purana filter state mein wapis daalo...
        this.restoreFilters();
        // ...phir data mangwao (taake data usi filter ke hisab se aaye)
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

    // [NAYA] Filter state ko tab ki storage mein JSON bana kar rakhta hai.
    // Record kholne ke baad component destroy hota hai, lekin sessionStorage bachi rehti hai.
    saveFilters() {
        try {
            sessionStorage.setItem(FILTER_KEY, JSON.stringify({
                date_range: this.state.date_range,
                account: this.state.account,
                options: this.state.options,
                selected_partner: this.state.selected_partner,
                selected_partner_rec: this.state.selected_partner_rec,
                selected_analytic_list: this.state.selected_analytic_list,
            }));
        } catch (e) {
            console.error("Partner Ledger: filter save nahi hua", e);
        }
    }

    // [NAYA] Storage se purana filter parh kar state mein wapis daalta hai.
    restoreFilters() {
        try {
            const saved = JSON.parse(sessionStorage.getItem(FILTER_KEY) || "null");
            if (saved) {
                this.state.date_range = saved.date_range || null;
                this.state.account = saved.account || null;
                this.state.options = saved.options || null;
                this.state.selected_partner = saved.selected_partner || [];
                this.state.selected_partner_rec = saved.selected_partner_rec || [];
                this.state.selected_analytic_list = saved.selected_analytic_list || [];
            }
        } catch (e) {
            // Storage kharab ho to report phir bhi bina filter ke khul jaye
            console.error("Partner Ledger: filter restore nahi hua", e);
        }
    }

    // [NAYA] True tab hoga jab koi bhi filter laga ho.
    // Isse load_data tay karta hai ke filtered method call kare ya normal.
    hasActiveFilter() {
        const s = this.state;
        return !!(
            s.date_range ||
            (s.account && Object.keys(s.account).length) ||
            (s.options && Object.keys(s.options).length) ||
            s.selected_partner.length ||
            s.selected_analytic_list.length
        );
    }

    // [NAYA] Partner box mein kaun se partners dikhne chahiyen, yeh domain tay karta hai.
    // Sirf Payable laga ho -> sirf vendors (supplier_rank > 0)
    // Sirf Receivable laga ho -> sirf customers (customer_rank > 0)
    // Dono ya koi nahi -> sab partners (khali domain)
    get partnerDomain() {
        const acc = this.state.account || {};
        if (acc.Payable && !acc.Receivable) {
            return [["supplier_rank", ">", 0]];
        }
        if (acc.Receivable && !acc.Payable) {
            return [["customer_rank", ">", 0]];
        }
        return [];
    }

    async load_data() {
        /**
         * Loads the data for the partner ledger report.
         */
        let partner_list = []
        let partner_totals = ''
        let totalDebitSum = 0;
        let totalCreditSum = 0;
        let currency;
        var self = this;
        var action_title = self.props.action.display_name;
        try {
            // [BADLA] Filter laga ho to filtered data, warna normal data
            if (self.hasActiveFilter()) {
                self.rawData = await self.orm.call("account.partner.ledger", "get_filter_values",
                    [self.state.selected_partner, self.state.date_range, self.state.account, self.state.options, self.state.selected_analytic_list]);
            } else {
                self.rawData = await self.orm.call("account.partner.ledger", "view_report",
                    [[this.wizard_id], action_title,]);
            }
            self.state.data = markRaw(self.rawData);   // big, read-only: no deep reactive proxies
            const dataArray = self.rawData;
            Object.entries(dataArray).forEach(([key, value]) => {
                if (key !== 'partner_totals') {
                    partner_list.push(key);
                    value.forEach(entry => {
                        entry[0].debit_display = this.formatNumberWithSeparators(entry[0].debit || 0);
                        entry[0].credit_display = this.formatNumberWithSeparators(entry[0].credit || 0);
                        entry[0].amount_currency_display = this.formatNumberWithSeparators(entry[0].amount_currency || 0);
                    });
                } else {
                    partner_totals = value;
                }
            });
            Object.values(partner_totals).forEach(partner => {
                currency = partner.currency_id;
                totalDebitSum += partner.total_debit || 0;
                totalCreditSum += partner.total_credit || 0;
                partner.total_debit_display = this.formatNumberWithSeparators(partner.total_debit || 0)
                partner.total_credit_display = this.formatNumberWithSeparators(partner.total_credit || 0)
            });
            self.state.partners = partner_list
            self.state.partner_list = partner_list
            self.state.total_list = partner_totals
            self.state.total = partner_totals
            self.state.currency = currency
            self.state.total_debit = totalDebitSum
            self.state.total_debit_display = this.formatNumberWithSeparators(self.state.total_debit || 0)
            self.state.total_credit = totalCreditSum
            self.state.total_credit_display = this.formatNumberWithSeparators(self.state.total_credit || 0)
            self.state.title = action_title
        } catch (error) {
            // [BADLA] Pehle yahan error chup jata tha, ab Console mein nazar aayega
            console.error("Partner Ledger: load_data error", error);
        }
    }

    async printPdf(ev) {
        /**
         * Generates and displays a PDF report for the partner ledger.
         *
         * @param {Event} ev - The event object triggered by the action.
         * @returns {Promise} - A promise that resolves to the result of the action.
         */
        ev.preventDefault();
        let partner_list = []
        let partner_value = []
        let partner_totals = ''
        let totals = {
            'total_debit': this.state.total_debit,
            'total_debit_display': this.state.total_debit_display,
            'total_credit': this.state.total_credit,
            'total_credit_display': this.state.total_credit_display,
            'currency': this.state.currency,
        }
        var action_title = this.props.action.display_name;
        return this.action.doAction({
            'type': 'ir.actions.report',
            'report_type': 'qweb-pdf',
            'report_name': 'dynamic_accounts_report.partner_ledger',
            'report_file': 'dynamic_accounts_report.partner_ledger',
            'data': {
                'partners': this.state.partners,
                'filters': this.filter(),
                'expanded': expandedGroups(this.state.partners, this.state.expanded),
                'grand_total': totals,
                'data': this.state.data,
                'total': this.state.total,
                'title': action_title,
                'report_name': this.props.action.display_name
            },
            'display_name': this.props.action.display_name,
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
        let filters = {
            'partner': self.state.selected_partner_rec,
            'account': self.state.account,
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
         * Generates and downloads an XLSX report for the partner ledger.
         */
        var self = this;

        let partner_list = []
        let partner_value = []
        let partner_totals = ''
        let totals = {
            'total_debit': this.state.total_debit,
            'total_credit': this.state.total_credit,
            'currency': this.state.currency,
        }
        var action_title = self.props.action.display_name;
        var datas = {
            'partners': self.state.partners,
            'data': self.state.data,
            'total': self.state.total,
            'title': action_title,
            'filters': this.filter(),
            'expanded': expandedGroups(this.state.partners, this.state.expanded),
            'grand_total': totals,
        }
        var action = {
            'data': {
                'model': 'account.partner.ledger',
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
            domain: [["partner_id", "=", parseInt(ev.target.attributes["data-id"].value, 10)], ['account_type', 'in', ['liability_payable', 'asset_receivable']]],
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

    async applyFilter(val, ev, is_delete = false) {
        /**
         * Applies filters to the partner ledger report based on the provided values.
         *
         * @param {any} val - The value of the filter.
         * @param {Event} ev - The event object triggered by the action.
         * @param {boolean} is_delete - Indicates whether the filter value is being deleted.
         */
        let partner_list = []
        let partner_value = []
        let partner_totals = ''
        let month = null
        this.state.partners = null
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
            if (val.target.name === 'start_date' || val.target.name === 'end_date') {
                // [BADLA] Custom date: pehle purani range ki copy lo (agar woh object ho),
                // warna khali object. Pehle string ('month') ko spread kar dete the, jo ghalat tha.
                const range = (this.state.date_range && typeof this.state.date_range === 'object')
                    ? {...this.state.date_range}
                    : {};
                if (val.target.value) {
                    range[val.target.name] = val.target.value;   // date likhi gayi
                } else {
                    delete range[val.target.name];               // box khali kiya to key hata do
                }
                // Koi date na bachi ho to date_range null (python khali string par crash na kare)
                this.state.date_range = Object.keys(range).length ? range : null;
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
            } else if (val.target.attributes["data-value"].value === 'receivable') {
                // [BADLA] Class ki bajaye state se poocho: Receivable pehle se laga hai?
                if (this.state.account && this.state.account.Receivable) {
                    // Haan: hata do
                    const {Receivable, ...updatedAccount} = this.state.account;
                    this.state.account = updatedAccount;
                } else {
                    // Nahi: laga do (purani values bhi bachi rahengi)
                    this.state.account = {
                        ...this.state.account,
                        'Receivable': true
                    };
                }
            } else if (val.target.attributes["data-value"].value === 'payable') {
                // [BADLA] Payable ke liye bhi state se check
                if (this.state.account && this.state.account.Payable) {
                    const {Payable, ...updatedAccount} = this.state.account;
                    this.state.account = updatedAccount;
                } else {
                    this.state.account = {
                        ...this.state.account,
                        'Payable': true
                    };
                }
            } else if (val.target.attributes["data-value"].value === 'draft') {
                // [BADLA] Draft entries ka toggle bhi state se (options mein)
                if (this.state.options && this.state.options.draft) {
                    const {draft, ...updatedOptions} = this.state.options;
                    this.state.options = updatedOptions;
                } else {
                    this.state.options = {
                        ...this.state.options,
                        'draft': true
                    };
                }
            }
        }
        // [NAYA] Filter state badalte hi save, server call se pehle.
        // Is se baad mein koi error aaye tab bhi filter save ho chuka hota hai.
        this.saveFilters();

        // [BADLA] Server se data mangwane wala hissa ab alag method mein hai,
        // taake partner filter bhi isi ko dobara use kar sake
        await this.loadFilteredData();
    }

    // [NAYA] Partner box mein partner chunne ya hatane par chalta hai.
    // resIds = ab jitne partners chune hue hain unki ids ki list.
    async onPartnerChange(resIds) {
        this.state.selected_partner = resIds;
        // PDF/XLSX header ko partner ka naam chahiye (display_name), is liye naam bhi mangwate hain
        this.state.selected_partner_rec = resIds.length
            ? await this.orm.read("res.partner", resIds, ["display_name"])
            : [];
        this.state.filter_applied = true;
        this.saveFilters();             // partner bhi baqi filters ke saath save
        await this.loadFilteredData();  // naye filter ke hisab se data mangwao
    }

    async onAnalyticChange() {
        this.state.filter_applied = true;
        this.saveFilters();
        await this.loadFilteredData();
    }

    // [NAYA] Current filters bhej kar server se filtered data laata hai aur state bharta hai.
    async loadFilteredData() {
        let partner_list = []
        let partner_totals = ''
        let totalDebitSum = 0;
        let totalCreditSum = 0;
        // Loading ke dauran purana table hata do
        this.state.partners = null
        this.state.data = null
        this.state.total = null
        let filtered_data = await this.orm.call("account.partner.ledger", "get_filter_values", [this.state.selected_partner, this.state.date_range, this.state.account, this.state.options, this.state.selected_analytic_list]);
        for (let index in filtered_data) {
            const value = filtered_data[index];
            if (index !== 'partner_totals') {
                partner_list.push(index)
            } else {
                partner_totals = value
                Object.values(partner_totals).forEach(partner_list => {
                    totalDebitSum += partner_list.total_debit || 0;
                    totalCreditSum += partner_list.total_credit || 0;
                });
            }
        }
        this.state.partners = partner_list
        this.state.data = markRaw(filtered_data)
        this.state.total = partner_totals
        this.state.total_debit = totalDebitSum
        this.state.total_credit = totalCreditSum
        if (this.unfoldButton.el && this.unfoldButton.el.classList.contains("selected-filter")) {
            this.unfoldButton.el.classList.remove("selected-filter");
        }
        this.state.total_debit_display = this.formatNumberWithSeparators(totalDebitSum);
        this.state.total_credit_display = this.formatNumberWithSeparators(totalCreditSum);
    }

    getDomain() {
        return [];
    }

    toggleGroup(name) {
        this.state.expanded = {...this.state.expanded, [name]: !this.state.expanded[name]};
    }

    async unfoldAll(ev) {
        // open every group, or close them all when all are already open
        const names = this.state.partners || [];
        const allOpen = names.length > 0 && names.every((n) => this.state.expanded[n]);
        const expanded = {};
        if (!allOpen) {
            names.forEach((n) => { expanded[n] = true; });
        }
        this.state.expanded = expanded;
        ev.target.classList.toggle("selected-filter", !allOpen);
    }
}

PartnerLedger.defaultProps = {
    resIds: [],
};
PartnerLedger.template = 'pl_template_new';
// [NAYA] Template mein <MultiRecordSelector/> use karne ke liye register karna zaroori hai
PartnerLedger.components = {MultiRecordSelector};
actionRegistry.add("p_l", PartnerLedger);