# -*- coding: utf-8 -*-
################################################################################
#
#    Cybrosys Technologies Pvt. Ltd.
#
#    Copyright (C) 2025-TODAY Cybrosys Technologies(<https://www.cybrosys.com>).
#    Author: Swetha Anand (odoo@cybrosys.com)
#
#    You can modify it under the terms of the GNU LESSER
#    GENERAL PUBLIC LICENSE (LGPL v3), Version 3.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU LESSER GENERAL PUBLIC LICENSE (LGPL v3) for more details.
#
#    You should have received a copy of the GNU LESSER GENERAL PUBLIC LICENSE
#    (LGPL v3) along with this program.
#    If not, see <http://www.gnu.org/licenses/>.
#
################################################################################
import io
import json
import datetime
import xlsxwriter
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError
from odoo.tools.date_utils import get_month, get_fiscal_year, get_quarter, \
    subtract
from .report_utils import sums_by


class ProfitLossReport(models.TransientModel):
    """For creating Profit and Loss and Balance sheet report."""
    _name = 'dynamic.balance.sheet.report'
    _description = 'Profit Loss Report'

    company_id = fields.Many2one('res.company', required=True,
                                 default=lambda self: self.env.company,
                                 help='Select the company to which this'
                                      'record belongs.')
    journal_ids = fields.Many2many('account.journal',
                                   string='Journals', required=True,
                                   default=[],
                                   help='Select one or more journals.')
    account_ids = fields.Many2many("account.account", string="Accounts",
                                   help='Select one or more accounts.')
    analytic_ids = fields.Many2many(
        "account.analytic.account", string="Analytic Accounts",
        help="Analytic accounts associated with the current record.")
    target_move = fields.Selection([('posted', 'Posted'), ('draft', 'Draft')],
                                   string='Target Move', required=True,
                                   default='posted',
                                   help='Select the target move status.')
    date_from = fields.Date(string="Start date",
                            help="Specify the start date.")
    date_to = fields.Date(string="End date", help="Specify the end date.")

    @api.model_create_multi
    def create(self, vals):
        """Create one or more records of ProfitLossReport.
        :param vals: A dictionary or a list of dictionaries containing the field values for the records to be created.
        :return: A recordset of the created ProfitLossReport records."""
        return super(ProfitLossReport, self).create({})

    ACCOUNT_TYPES = [
        'income', 'income_other', 'expense', 'expense_depreciation',
        'expense_direct_cost', 'asset_receivable', 'asset_cash',
        'asset_current', 'asset_non_current', 'asset_prepayments',
        'asset_fixed', 'liability_payable', 'liability_credit_card',
        'liability_current', 'liability_non_current', 'equity',
        'equity_unaffected']
    # these account types show credit - debit (sign is flipped)
    CREDIT_TYPES = ('income', 'income_other', 'liability_payable',
                    'liability_current', 'liability_non_current', 'equity',
                    'equity_unaffected')

    def _period_data(self, report, target_move, date_from, date_to):
        """Numbers of ONE period.

        FAST version: one GROUP BY query for all balances and one search for
        all accounts (the old code filtered every move line in Python once
        per account, and searched accounts once per account type).
        """
        domain = [('parent_state', 'in', target_move),
                  ('date', '>=', date_from), ('date', '<=', date_to)]
        if report.date_from:
            domain.append(('date', '>=', report.date_from))
        if report.date_to:
            domain.append(('date', '<=', report.date_to))
        if report.journal_ids:
            domain.append(('journal_id', 'in', report.journal_ids.ids))
        if report.account_ids:
            domain.append(('account_id', 'in', report.account_ids.ids))
        if report.analytic_ids:
            domain.append(('analytic_distribution', 'in',
                           report.analytic_ids.ids))
        balances = sums_by(self.env, domain, 'account_id')
        accounts = self.env['account.account'].search(
            [('account_type', 'in', self.ACCOUNT_TYPES)])
        entries = {t: [] for t in self.ACCOUNT_TYPES}
        values = {t: [] for t in self.ACCOUNT_TYPES}
        for account in accounts:
            debit, credit = balances.get(account.id, (0.0, 0.0))
            amount = round(
                (credit - debit) if account.account_type in self.CREDIT_TYPES
                else (debit - credit), 2)
            entries[account.account_type].append({
                'name': "{} - {}".format(account.code, account.name),
                'amount': "{:,.2f}".format(amount)})
            values[account.account_type].append(amount)

        def total_of(*types):
            return sum(sum(values[t]) for t in types)

        account_entries = {
            t: (entries[t], "{:,.2f}".format(sum(values[t])))
            for t in self.ACCOUNT_TYPES}
        total_income = total_of('income', 'income_other') \
            - total_of('expense_direct_cost')
        total_expense = total_of('expense', 'expense_depreciation')
        total_current_asset = total_of('asset_receivable', 'asset_current',
                                       'asset_cash', 'asset_prepayments')
        total_assets = total_current_asset + total_of('asset_fixed',
                                                      'asset_non_current')
        total_current_liability = total_of('liability_current',
                                           'liability_payable')
        total_liability = total_current_liability + total_of(
            'liability_non_current')
        total_unallocated_earning = (total_income - total_expense) \
            + total_of('equity_unaffected')
        total_equity = total_unallocated_earning + total_of('equity')
        return {
            'total': total_income - total_expense,
            'total_expense': "{:,.2f}".format(total_expense),
            'total_income': "{:,.2f}".format(total_income),
            'total_current_asset': "{:,.2f}".format(total_current_asset),
            'total_assets': "{:,.2f}".format(total_assets),
            'total_current_liability': "{:,.2f}".format(
                total_current_liability),
            'total_liability': "{:,.2f}".format(total_liability),
            'total_earnings': "{:,.2f}".format(total_income - total_expense),
            'total_unallocated_earning': "{:,.2f}".format(
                total_unallocated_earning),
            'total_equity': "{:,.2f}".format(total_equity),
            'total_balance': "{:,.2f}".format(total_liability + total_equity),
            **account_entries}

    @api.model
    def view_report(self, option, comparison, comparison_type):
        report = self.browse(option)
        target_move = ['posted', 'draft'] if report.target_move == 'draft' \
            else ['posted']
        today = fields.Date.today()
        datas = []
        if comparison:
            for count in range(0, int(comparison) + 1):
                if comparison_type == "month":
                    date_from, date_to = get_month(
                        subtract(today, months=count))
                else:
                    date_from, date_to = get_fiscal_year(
                        subtract(today, years=count))
                datas.append(self._period_data(
                    report, target_move, date_from, date_to))
        else:
            datas.append(self._period_data(
                report, target_move,
                report.date_from or f'{today.year}-01-01',
                report.date_to or f'{today.year}-12-31'))
        return datas[-1], self._get_filter_data(), datas

    def filter(self, vals):
        """
            Update the filter criteria based on the provided values.
            :param vals: A dictionary containing the filter values to update.
            :return: The updated record.
            """
        filter = []
        today = fields.Date.today()
        if vals == 'month':
            vals = {
                'date_from': get_month(today)[0].strftime("%Y-%m-%d"),
                'date_to': get_month(today)[1].strftime("%Y-%m-%d"),
            }
        elif vals == 'quarter':
            vals = {
                'date_from': get_quarter(today)[0].strftime("%Y-%m-%d"),
                'date_to': get_quarter(today)[1].strftime("%Y-%m-%d"),
            }
        elif vals == 'year':
            vals = {
                'date_from': get_fiscal_year(today)[0].strftime("%Y-%m-%d"),
                'date_to': get_fiscal_year(today)[1].strftime("%Y-%m-%d"),
            }
        elif vals == 'last-month':
            last_month_date = subtract(today, months=1)
            vals = {
                'date_from': get_month(last_month_date)[0].strftime(
                    "%Y-%m-%d"),
                'date_to': get_month(last_month_date)[1].strftime("%Y-%m-%d"),
            }
        elif vals == 'last-quarter':
            last_quarter_date = subtract(today, months=3)
            vals = {
                'date_from': get_quarter(last_quarter_date)[0].strftime(
                    "%Y-%m-%d"),
                'date_to': get_quarter(last_quarter_date)[1].strftime(
                    "%Y-%m-%d"),
            }
        elif vals == 'last-year':
            last_year_date = subtract(today, years=1)
            vals = {
                'date_from': get_fiscal_year(last_year_date)[0].strftime(
                    "%Y-%m-%d"),
                'date_to': get_fiscal_year(last_year_date)[1].strftime(
                    "%Y-%m-%d"),
            }
        if 'date_from' in vals:
            self.write({'date_from': vals['date_from']})
        if 'date_to' in vals:
            self.write({'date_to': vals['date_to']})
        if 'journal_ids' in vals:
            if int(vals['journal_ids']) in self.journal_ids.mapped('id'):
                self.update({'journal_ids': [(3, int(vals['journal_ids']))]})
            else:
                self.write({'journal_ids': [(4, int(vals['journal_ids']))]})
            filter.append({'journal_ids': self.journal_ids.mapped('code')})
        if 'account_ids' in vals:
            if int(vals['account_ids']) in self.account_ids.mapped('id'):
                self.update(
                    {'account_ids': [(3, int(vals['account_ids']))]})
            else:
                self.write({'account_ids': [(4, int(vals['account_ids']))]})
            filter.append({'account_ids': self.account_ids.mapped('name')})
        if 'analytic_ids' in vals:
            if int(vals['analytic_ids']) in self.analytic_ids.mapped('id'):
                self.update(
                    {'analytic_ids': [(3, int(vals['analytic_ids']))]})
            else:
                self.write({'analytic_ids': [(4, int(vals['analytic_ids']))]})
            filter.append({'analytic_ids': self.analytic_ids.mapped('name')})
        if 'target' in vals:
            self.write({'target_move': vals['target']})
            filter.append({'target_move': self.target_move})
        return filter

    def _get_filter_data(self):
        """
            Retrieve the filter data for journals and accounts.

            :return: A dictionary containing the filter data.
            """
        journal_ids = self.env['account.journal'].search([])
        journal = [{'id': journal.id, 'name': journal.name} for journal in
                   journal_ids]

        account_ids = self.env['account.account'].search([])
        account = [{'id': account.id, 'name': account.name} for account in
                   account_ids]

        analytic_ids = self.env['account.analytic.account'].search([])
        analytic = [{'id': analytic.id, 'name': analytic.name} for analytic in
                    analytic_ids]

        filter = {
            'journal': journal,
            'account': account,
            'analytic': analytic
        }
        return filter

    @api.model
    def comparison_filter(self, options, count):
        today = fields.Date.today()
        if not count:
            raise ValidationError(_("Please select the count."))
        last_month_date_list = []
        for i in range(1, int(count) + 1):
            last_month_date = subtract(today, months=i)
            vals = {
                'date_from': get_month(last_month_date)[0].strftime(
                    "%Y-%m-%d"),
                'date_to': get_month(last_month_date)[1].strftime("%Y-%m-%d"),
            }
            last_month_date_list.append(vals)
        return last_month_date_list

    @api.model
    def comparison_filter_year(self, options, count):
        today = fields.Date.today()
        if not count:
            raise ValidationError(_("Please select the count."))
        last_year_date_list = []
        for i in range(1, int(count) + 1):
            last_year_date = subtract(today, years=i)
            vals = {
                'date_from': get_fiscal_year(last_year_date)[0].strftime(
                    "%Y-%m-%d"),
                'date_to': get_fiscal_year(last_year_date)[1].strftime(
                    "%Y-%m-%d"),
            }
            last_year_date_list.append(vals)
        return last_year_date_list

    @api.model
    def get_xlsx_report(self, data, response, report_name, report_action):
        """Generate and return an XLSX report based on the provided data.
            :param data: The report data in JSON format.
            :param report_name: Name of the report.
            :param response: The response object to write the generated report to.
            """
        data = json.loads(data)
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {'in_memory': True})
        sheet = workbook.add_worksheet()
        sub_heading = workbook.add_format(
            {'align': 'center', 'bold': True, 'font_size': '10px',
             'border': 1,
             'border_color': 'black'})
        side_heading_sub = workbook.add_format(
            {'align': 'left', 'bold': True, 'font_size': '10px',
             'border': 1,
             'border_color': 'black'})
        side_heading_sub.set_indent(1)
        # Filter formats
        filter_heading = workbook.add_format(
            {'align': 'center', 'bold': True, 'font_size': '9px', 'border': 1,
             'bg_color': '#D3D3D3'})
        filter_text = workbook.add_format(
            {'align': 'left', 'font_size': '9px', 'border': 1})
        txt_name = workbook.add_format({'font_size': '10px', 'border': 1})
        txt_name_left = workbook.add_format(
            {'align': 'left', 'font_size': '10px', 'border': 1})
        txt_name.set_indent(2)
        sheet.set_column(0, 0, 30)
        sheet.set_column(1, 1, 20)
        sheet.set_column(2, 2, 15)
        sheet.set_column(3, 3, 15)
        col = 0
        sheet.write('A3:b4', report_name, sub_heading)
        sheet.write(5, col, '', sub_heading)
        for date in data['year']:
            sheet.write(4, col + 1, date, sub_heading)
            sheet.write(5, col + 1, 'Balance', sub_heading)
            col += 1
        col = 0
        current_row = 0

        # Report Title
        sheet.merge_range(current_row, 0, current_row, 5, report_name, sub_heading)
        current_row += 1
        if data:
            if report_action == 'dynamic_accounts_report.action_dynamic_profit_and_loss':

                # --- FILTERS TABLE BELOW REPORT NAME ---
                # Filter table headers
                sheet.write(current_row, 0, 'Date Range', filter_heading)
                sheet.write(current_row, 1, 'Comparison', filter_heading)
                sheet.write(current_row, 2, 'Account', filter_heading)
                sheet.write(current_row, 3, 'Journal', filter_heading)
                sheet.write(current_row, 4, 'Analytic Account', filter_heading)
                sheet.write(current_row, 5, 'Target move', filter_heading)
                current_row += 1

                # Filter values
                # Date Range
                date_range = ''
                if data.get('date_from') and data.get('date_to'):
                    date_range = f"{data.get('date_from')} – {data.get('date_to')}"
                elif data.get('date_range'):
                    date_range = data.get('date_range')
                else:
                    date_range = 'All'
                sheet.write(current_row, 0, date_range, filter_text)

                # Comparison
                comparison = data.get('comparison', '-') if data.get('comparison') else '-'
                sheet.write(current_row, 1, comparison, filter_text)

                # Account
                account_ids = data.get('account_ids')
                account_text = ', '.join(map(str, account_ids)) if account_ids else 'All'
                sheet.write(current_row, 2, account_text,filter_text)

                # Journal
                journal_ids = data.get('journal_ids')
                journal_text = ', '.join(map(str, journal_ids)) if journal_ids else 'All'
                sheet.write(current_row, 3, journal_text,filter_text)

                # Analytic Account
                analytic_ids = data.get('analytic_ids')
                analytic_text = ', '.join(map(str, analytic_ids)) if analytic_ids else 'All'
                sheet.write(current_row, 4, analytic_text,filter_text)

                # Target move
                target_text = data.get('target', 'All') if data.get('target') else 'All'
                sheet.write(current_row, 5, target_text, filter_text)

                current_row += 2  # Leave a blank row

                # --- REPORT TITLE ---

                sheet.write(current_row, col, 'Net Profit', sub_heading)
                for datas in data['datas']:
                    sheet.write(current_row, col + 1, datas['total'], side_heading_sub)
                    current_row += 1
                    col += 1
                col = 0
                sheet.write(current_row, col, 'Income', side_heading_sub)
                sheet.write(current_row, col + 1, ' ', side_heading_sub)
                current_row += 1
                sheet.write(current_row, col, 'Operating Income', txt_name_left)
                for datas in data['datas']:
                    sheet.write(current_row, col + 1, datas['income'][1], txt_name)
                    current_row += 1
                    col += 1
                row = current_row
                index = 0
                for datas in data['datas']:
                    if index == 0:
                        for accounts in datas['income'][0]:
                            account_name = accounts['name']
                            account_value = 0
                            for datas in data['datas']:
                                for account in datas['income'][0]:
                                    if account_name == account['name'] and \
                                            account['amount'] != '0.00':
                                        account_value = 1
                            if account_value == 1:
                                row += 1
                                col = 0
                                sheet.write(row, col, accounts['name'],
                                            txt_name)
                                for datas in data['datas']:
                                    for account in datas['income'][0]:
                                        if account_name == account['name']:
                                            sheet.write(row, col + 1,
                                                        account['amount'],
                                                        txt_name)
                                            col += 1
                    index += 1
                row += 1
                col = 0
                sheet.write(row, col, 'Cost of Revenue', txt_name_left)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['expense_direct_cost'][1],
                                txt_name)
                    col += 1
                index = 0
                for datas in data['datas']:
                    if index == 0:
                        for accounts in datas['expense_direct_cost'][0]:
                            account_name = accounts['name']
                            account_value = 0
                            for datas in data['datas']:
                                for account in datas['expense_direct_cost'][0]:
                                    if account_name == account['name'] and \
                                            account['amount'] != '0.00':
                                        account_value = 1
                            if account_value == 1:
                                row += 1
                                col = 0
                                sheet.write(row, col, accounts['name'],
                                            txt_name)
                                for datas in data['datas']:
                                    for account in \
                                            datas['expense_direct_cost'][0]:
                                        if account_name == account['name']:
                                            sheet.write(row, col + 1,
                                                        account['amount'],
                                                        txt_name)
                                            col += 1
                    index += 1
                row += 1
                col = 0
                sheet.write(row, col, 'Other Income', txt_name_left)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['income_other'][1],
                                txt_name)
                    col += 1
                index = 0
                for datas in data['datas']:
                    if index == 0:
                        for accounts in datas['income_other'][0]:
                            account_name = accounts['name']
                            account_value = 0
                            for datas in data['datas']:
                                for account in datas['income_other'][0]:
                                    if account_name == account['name'] and \
                                            account['amount'] != '0.00':
                                        account_value = 1
                            if account_value == 1:
                                row += 1
                                col = 0
                                sheet.write(row, col, accounts['name'],
                                            txt_name)
                                for datas in data['datas']:
                                    for account in datas['income_other'][0]:
                                        if account_name == account['name']:
                                            sheet.write(row, col + 1,
                                                        account['amount'],
                                                        txt_name)
                                            col += 1
                    index += 1
                row += 1
                col = 0
                sheet.write(row, col, 'Total Income', side_heading_sub)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['total_income'],
                                side_heading_sub)
                    col += 1
                row += 1
                col = 0
                sheet.write(row, col, 'Expense', side_heading_sub)
                sheet.write(row, col + 1, '', side_heading_sub)
                row += 1
                col = 0
                sheet.write(row, col, 'Expense', txt_name_left)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['expense'][1], txt_name)
                    col += 1
                index = 0
                for datas in data['datas']:
                    if index == 0:
                        for accounts in datas['expense'][0]:
                            account_name = accounts['name']
                            account_value = 0
                            for datas in data['datas']:
                                for account in datas['expense'][0]:
                                    if account_name == account['name'] and \
                                            account['amount'] != '0.00':
                                        account_value = 1
                            if account_value == 1:
                                row += 1
                                col = 0
                                sheet.write(row, col, accounts['name'],
                                            txt_name)
                                for datas in data['datas']:
                                    for account in datas['expense'][0]:
                                        if account_name == account['name']:
                                            sheet.write(row, col + 1,
                                                        account['amount'],
                                                        txt_name)
                                            col += 1
                    index += 1
                row += 1
                col = 0
                sheet.write(row, col, 'Depreciation', txt_name_left)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['expense_depreciation'][1],
                                txt_name)
                    col += 1
                index = 0
                for datas in data['datas']:
                    if index == 0:
                        for accounts in datas['expense_depreciation'][0]:
                            account_name = accounts['name']
                            account_value = 0
                            for datas in data['datas']:
                                for account in datas['expense_depreciation'][
                                    0]:
                                    if account_name == account['name'] and \
                                            account['amount'] != '0.00':
                                        account_value = 1
                            if account_value == 1:
                                row += 1
                                col = 0
                                sheet.write(row, col, accounts['name'],
                                            txt_name)
                                for datas in data['datas']:
                                    for account in \
                                            datas['expense_depreciation'][
                                                0]:
                                        if account_name == account['name']:
                                            sheet.write(row, col + 1,
                                                        account['amount'],
                                                        txt_name)
                                            col += 1
                    index += 1
                row += 1
                col = 0
                sheet.write(row, col, 'Total Expenses', side_heading_sub)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['total_expense'],
                                side_heading_sub)
                    col += 1
            else:
                sheet.write(6, col, 'ASSETS', sub_heading)
                sheet.write(6, col + 1, ' ', side_heading_sub)
                sheet.write(7, col, 'Current Assets', side_heading_sub)
                sheet.write(7, col + 1, ' ', side_heading_sub)
                sheet.write(8, col, 'Bank and Cash Accounts', txt_name_left)
                for datas in data['datas']:
                    sheet.write(8, col + 1, datas['asset_cash'][1], txt_name)
                    col += 1
                row = 8
                index = 0
                for datas in data['datas']:
                    if index == 0:
                        for accounts in datas['asset_cash'][0]:
                            account_name = accounts['name']
                            account_value = 0
                            for datas in data['datas']:
                                for account in datas['asset_cash'][0]:
                                    if account_name == account['name'] and \
                                            account['amount'] != '0.00':
                                        account_value = 1
                            if account_value == 1:
                                row += 1
                                col = 0
                                sheet.write(row, col, accounts['name'],
                                            txt_name)
                                for datas in data['datas']:
                                    for account in datas['asset_cash'][0]:
                                        if account_name == account['name']:
                                            sheet.write(row, col + 1,
                                                        account['amount'],
                                                        txt_name)
                                            col += 1
                    index += 1
                row += 1
                col = 0
                sheet.write(row, col, 'Receivables', txt_name_left)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['asset_receivable'][1],
                                txt_name)
                    col += 1
                index = 0
                for datas in data['datas']:
                    if index == 0:
                        for accounts in datas['asset_receivable'][0]:
                            account_name = accounts['name']
                            account_value = 0
                            for datas in data['datas']:
                                for account in datas['asset_receivable'][0]:
                                    if account_name == account['name'] and \
                                            account['amount'] != '0.00':
                                        account_value = 1
                            if account_value == 1:
                                row += 1
                                col = 0
                                sheet.write(row, col, accounts['name'],
                                            txt_name)
                                for datas in data['datas']:
                                    for account in datas['asset_receivable'][
                                        0]:
                                        if account_name == account['name']:
                                            sheet.write(row, col + 1,
                                                        account['amount'],
                                                        txt_name)
                                            col += 1
                    index += 1
                row += 1
                col = 0
                sheet.write(row, col, 'Current Assets', txt_name_left)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['asset_current'][1],
                                txt_name)
                    col += 1
                index = 0
                for datas in data['datas']:
                    if index == 0:
                        for accounts in datas['asset_current'][0]:
                            account_name = accounts['name']
                            account_value = 0
                            for datas in data['datas']:
                                for account in datas['asset_current'][0]:
                                    if account_name == account['name'] and \
                                            account['amount'] != '0.00':
                                        account_value = 1
                            if account_value == 1:
                                row += 1
                                col = 0
                                sheet.write(row, col, accounts['name'],
                                            txt_name)
                                for datas in data['datas']:
                                    for account in datas['asset_current'][0]:
                                        if account_name == account['name']:
                                            sheet.write(row, col + 1,
                                                        account['amount'],
                                                        txt_name)
                                            col += 1
                    index += 1
                row += 1
                col = 0
                sheet.write(row, col, 'Prepayments', txt_name_left)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['asset_prepayments'][1],
                                txt_name)
                    col += 1
                index = 0
                for datas in data['datas']:
                    if index == 0:
                        for accounts in datas['asset_prepayments'][0]:
                            account_name = accounts['name']
                            account_value = 0
                            for datas in data['datas']:
                                for account in datas['asset_prepayments'][0]:
                                    if account_name == account['name'] and \
                                            account['amount'] != '0.00':
                                        account_value = 1
                            if account_value == 1:
                                row += 1
                                col = 0
                                sheet.write(row, col, accounts['name'],
                                            txt_name)
                                for datas in data['datas']:
                                    for account in datas['asset_prepayments'][
                                        0]:
                                        if account_name == account['name']:
                                            sheet.write(row, col + 1,
                                                        account['amount'],
                                                        txt_name)
                                            col += 1
                    index += 1
                row += 1
                col = 0
                sheet.write(row, col, 'Total Current Assets', side_heading_sub)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['total_current_asset'],
                                side_heading_sub)
                    col += 1
                row += 1
                col = 0
                sheet.write(row, col, 'Plus Fixed Assets', txt_name_left)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['asset_fixed'][1],
                                txt_name)
                    col += 1
                index = 0
                for datas in data['datas']:
                    if index == 0:
                        for accounts in datas['asset_fixed'][0]:
                            account_name = accounts['name']
                            account_value = 0
                            for datas in data['datas']:
                                for account in datas['asset_fixed'][0]:
                                    if account_name == account['name'] and \
                                            account['amount'] != '0.00':
                                        account_value = 1
                            if account_value == 1:
                                row += 1
                                col = 0
                                sheet.write(row, col, accounts['name'],
                                            txt_name)
                                for datas in data['datas']:
                                    for account in datas['asset_fixed'][
                                        0]:
                                        if account_name == account['name']:
                                            sheet.write(row, col + 1,
                                                        account['amount'],
                                                        txt_name)
                                            col += 1
                    index += 1
                row += 1
                col = 0
                sheet.write(row, col, 'Plus Non-current Assets', txt_name_left)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['asset_non_current'][1],
                                txt_name)
                    col += 1
                index = 0
                for datas in data['datas']:
                    if index == 0:
                        for accounts in datas['asset_non_current'][0]:
                            account_name = accounts['name']
                            account_value = 0
                            for datas in data['datas']:
                                for account in datas['asset_non_current'][0]:
                                    if account_name == account['name'] and \
                                            account['amount'] != '0.00':
                                        account_value = 1
                            if account_value == 1:
                                row += 1
                                col = 0
                                sheet.write(row, col, accounts['name'],
                                            txt_name)
                                for datas in data['datas']:
                                    for account in datas['asset_non_current'][
                                        0]:
                                        if account_name == account['name']:
                                            sheet.write(row, col + 1,
                                                        account['amount'],
                                                        txt_name)
                                            col += 1
                    index += 1
                row += 1
                col = 0
                sheet.write(row, col, 'Total Assets', side_heading_sub)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['total_assets'],
                                side_heading_sub)
                    col += 1
                col = 0
                row += 1
                sheet.write(row, col, 'LIABILITIES', sub_heading)
                sheet.write(row, col + 1, '', sub_heading)
                row += 1
                sheet.write(row, col, 'Current Liabilities', side_heading_sub)
                sheet.write(row, col + 1, ' ', side_heading_sub)
                row += 1
                sheet.write(row, col, 'Current Liabilities', txt_name_left)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['liability_current'][1],
                                txt_name)
                    col += 1
                index = 0
                for datas in data['datas']:
                    if index == 0:
                        for accounts in datas['liability_current'][0]:
                            account_name = accounts['name']
                            account_value = 0
                            for datas in data['datas']:
                                for account in datas['liability_current'][0]:
                                    if account_name == account['name'] and \
                                            account['amount'] != '0.00':
                                        account_value = 1
                            if account_value == 1:
                                row += 1
                                col = 0
                                sheet.write(row, col, accounts['name'],
                                            txt_name)
                                for datas in data['datas']:
                                    for account in datas['liability_current'][
                                        0]:
                                        if account_name == account['name']:
                                            sheet.write(row, col + 1,
                                                        account['amount'],
                                                        txt_name)
                                            col += 1
                    index += 1
                row += 1
                col = 0
                sheet.write(row, col, 'Payables', txt_name_left)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['liability_payable'][1],
                                txt_name)
                    col += 1
                index = 0
                for datas in data['datas']:
                    if index == 0:
                        for accounts in datas['liability_payable'][0]:
                            account_name = accounts['name']
                            account_value = 0
                            for datas in data['datas']:
                                for account in datas['liability_payable'][0]:
                                    if account_name == account['name'] and \
                                            account['amount'] != '0.00':
                                        account_value = 1
                            if account_value == 1:
                                row += 1
                                col = 0
                                sheet.write(row, col, accounts['name'],
                                            txt_name)
                                for datas in data['datas']:
                                    for account in datas['liability_payable'][
                                        0]:
                                        if account_name == account['name']:
                                            sheet.write(row, col + 1,
                                                        account['amount'],
                                                        txt_name)
                                            col += 1
                    index += 1
                row += 1
                col = 0
                sheet.write(row, col, 'Total Current Liabilities',
                            side_heading_sub)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['total_current_liability'],
                                side_heading_sub)
                    col += 1
                col = 0
                row += 1
                sheet.write(row, col, 'Plus Non-current Liabilities',
                            txt_name_left)
                for datas in data['datas']:
                    sheet.write(row, col + 1,
                                datas['liability_non_current'][1],
                                txt_name)
                    col += 1
                index = 0
                for datas in data['datas']:
                    if index == 0:
                        for accounts in datas['liability_non_current'][0]:
                            account_name = accounts['name']
                            account_value = 0
                            for datas in data['datas']:
                                for account in datas['liability_non_current'][
                                    0]:
                                    if account_name == account['name'] and \
                                            account['amount'] != '0.00':
                                        account_value = 1
                            if account_value == 1:
                                row += 1
                                col = 0
                                sheet.write(row, col, accounts['name'],
                                            txt_name)
                                for datas in data['datas']:
                                    for account in \
                                            datas['liability_non_current'][
                                                0]:
                                        if account_name == account['name']:
                                            sheet.write(row, col + 1,
                                                        account['amount'],
                                                        txt_name)
                                            col += 1
                    index += 1
                row += 1
                col = 0
                sheet.write(row, col, 'Total Liabilities',
                            side_heading_sub)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['total_liability'],
                                side_heading_sub)
                    col += 1
                col = 0
                row += 1
                sheet.write(row, col, 'EQUITY', sub_heading)
                sheet.write(row, col + 1, '', sub_heading)
                row += 1
                sheet.write(row, col, 'Unallocated Earnings', side_heading_sub)
                sheet.write(row, col + 1, ' ', side_heading_sub)
                row += 1
                sheet.write(row, col, 'Current Earnings', txt_name)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['total_earnings'],
                                txt_name)
                    col += 1
                col = 0
                row += 1
                sheet.write(row, col, 'Current Allocated Earnings',
                            txt_name_left)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['equity_unaffected'][1],
                                txt_name)
                    col += 1
                index = 0
                for datas in data['datas']:
                    if index == 0:
                        for accounts in datas['equity_unaffected'][0]:
                            account_name = accounts['name']
                            account_value = 0
                            for datas in data['datas']:
                                for account in datas['equity_unaffected'][
                                    0]:
                                    if account_name == account['name'] and \
                                            account['amount'] != '0.00':
                                        account_value = 1
                            if account_value == 1:
                                row += 1
                                col = 0
                                sheet.write(row, col, accounts['name'],
                                            txt_name)
                                for datas in data['datas']:
                                    for account in \
                                            datas['equity_unaffected'][
                                                0]:
                                        if account_name == account['name']:
                                            sheet.write(row, col + 1,
                                                        account['amount'],
                                                        txt_name)
                                            col += 1
                    index += 1
                row += 1
                col = 0
                sheet.write(row, col, 'Total Unallocated Earnings',
                            side_heading_sub)
                for datas in data['datas']:
                    sheet.write(row, col + 1,
                                datas['total_unallocated_earning'],
                                side_heading_sub)
                    col += 1
                col = 0
                row += 1
                sheet.write(row, col, 'Retained Earnings', txt_name_left)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['equity'][1],
                                txt_name)
                    col += 1
                index = 0
                for datas in data['datas']:
                    if index == 0:
                        for accounts in datas['equity'][0]:
                            account_name = accounts['name']
                            account_value = 0
                            for datas in data['datas']:
                                for account in datas['equity'][
                                    0]:
                                    if account_name == account['name'] and \
                                            account['amount'] != '0.00':
                                        account_value = 1
                            if account_value == 1:
                                row += 1
                                col = 0
                                sheet.write(row, col, accounts['name'],
                                            txt_name)
                                for datas in data['datas']:
                                    for account in datas['equity'][0]:
                                        if account_name == account['name']:
                                            sheet.write(row, col + 1,
                                                        account['amount'],
                                                        txt_name)
                                            col += 1
                    index += 1
                row += 1
                col = 0
                sheet.write(row, col, 'Total EQUITY', side_heading_sub)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['total_equity'],
                                side_heading_sub)
                    col += 1
                col = 0
                row += 1
                sheet.write(row, col, 'LIABILITIES + EQUITY', side_heading_sub)
                for datas in data['datas']:
                    sheet.write(row, col + 1, datas['total_balance'],
                                side_heading_sub)
                    col += 1
        workbook.close()
        output.seek(0)
        response.stream.write(output.read())
        output.close()
