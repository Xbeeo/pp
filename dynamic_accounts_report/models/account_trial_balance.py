# -*- coding: utf-8 -*-
################################################################################
#
#    Cybrosys Technologies Pvt. Ltd.
#
#    Copyright (C) 2025-TODAY Cybrosys Technologies(<https://www.cybrosys.com>)
#    Author: Swetha Anand (<https://www.cybrosys.com>)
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
import calendar
import io
import json
from datetime import datetime
import xlsxwriter
from odoo import api, fields, models
from odoo.tools.date_utils import get_month, get_fiscal_year, \
    get_quarter_number, subtract
from .report_utils import date_domain, parse_date, state_domain, sums_by


class AccountTrialBalance(models.TransientModel):
    """For creating Trial Balance report"""
    _name = 'account.trial.balance'
    _description = 'Trial Balance Report'

    def _tb_all_accounts(self):
        """Every account that has at least one move line (one query)."""
        rows = self.env['account.move.line']._read_group([], ['account_id'])
        accounts = self.env['account.account']
        for (account,) in rows:
            accounts |= account
        return sorted(accounts, key=lambda a: a.display_name or '')

    @api.model
    def view_report(self):
        """Default view: current month, posted entries only."""
        today = fields.Date.today()
        month_start, month_end = get_month(today)
        base = [('parent_state', '=', 'posted')]
        initial = sums_by(self.env, base + [('date', '<', month_start)],
                          'account_id')
        current = sums_by(self.env, base + date_domain(month_start, month_end),
                          'account_id')
        journals = self.env['account.journal'].search_read([], ['name'])
        move_line_list = []
        for account in self._tb_all_accounts():
            init_debit, init_credit = initial.get(account.id, (0.0, 0.0))
            init_debit, init_credit = round(init_debit, 2), round(init_credit, 2)
            debit, credit = current.get(account.id, (0.0, 0.0))
            debit, credit = round(debit, 2), round(credit, 2)
            diff = (init_debit + debit) - (init_credit + credit)
            move_line_list.append({
                'account': account.display_name,
                'account_id': account.id,
                'journal_ids': journals,
                'initial_total_debit': "{:,.2f}".format(init_debit),
                'initial_total_credit': "{:,.2f}".format(init_credit),
                'total_debit': debit,
                'total_credit': credit,
                'end_total_debit': "{:,.2f}".format(diff if diff > 0 else 0.0),
                'end_total_credit': "{:,.2f}".format(
                    abs(diff) if diff <= 0 else 0.0),
            })
        return move_line_list, {'journal_ids': journals}

    @api.model
    def get_filter_values(self, start_date, end_date, comparison_number,
                          comparison_type, journal_list, analytic, options,
                          method):
        """Trial balance for a period (+ optional comparison periods).

        FAST version: one GROUP BY query per period instead of one search
        per account per period.
        """
        base = [('parent_state', 'in', state_domain(options))]
        if journal_list:
            base.append(('journal_id', 'in', journal_list))
        if analytic:
            base.append(('analytic_line_ids', 'in', analytic))
        if method and 'cash' in method:
            base.append(('journal_id', 'in',
                         self.env.company.tax_cash_basis_journal_id.ids))
        start_date = parse_date(start_date)
        end_date = parse_date(end_date)
        if comparison_type == 'year':
            start_date = get_fiscal_year(start_date)[0]
            end_date = get_fiscal_year(end_date)[1]
        count = int(comparison_number) if comparison_number else 0

        def shift(day, i):
            if comparison_type == 'year':
                return subtract(day, years=i)
            if comparison_type == 'month':
                return subtract(day, months=i)
            return subtract(day, months=i * 3)

        initial_start = shift(start_date, count) if count else start_date
        initial = sums_by(self.env, base + [('date', '<', initial_start)],
                          'account_id')
        dynamic_sums, dynamic_date_num = {}, {}
        if count:
            if comparison_type == 'month':
                dynamic_date_num['dynamic_date_num0'] = (
                    self.get_month_name(start_date) + ' '
                    + str(start_date.year))
            elif comparison_type == 'quarter':
                dynamic_date_num['dynamic_date_num0'] = (
                    'Q ' + str(get_quarter_number(start_date)) + ' '
                    + str(start_date.year))
            for i in range(1, count + 1):
                p_start, p_end = shift(start_date, i), shift(end_date, i)
                dynamic_sums[i] = sums_by(
                    self.env, base + date_domain(p_start, p_end),
                    'account_id')
                if comparison_type == 'month':
                    dynamic_date_num[f'dynamic_date_num{i}'] = (
                        self.get_month_name(p_start) + ' ' + str(p_start.year))
                elif comparison_type == 'quarter':
                    dynamic_date_num[f'dynamic_date_num{i}'] = (
                        'Q ' + str(get_quarter_number(p_start)) + ' '
                        + str(p_start.year))
        current = sums_by(self.env, base + date_domain(start_date, end_date),
                          'account_id')
        journals = self.env['account.journal'].search_read([], ['name'])
        move_line_list = []
        for account in self._tb_all_accounts():
            aid = account.id
            init_debit, init_credit = (round(v, 2) for v in
                                       initial.get(aid, (0.0, 0.0)))
            debit, credit = (round(v, 2) for v in current.get(aid, (0.0, 0.0)))
            dyn_debit = {i: round(dynamic_sums[i].get(aid, (0.0, 0.0))[0], 2)
                         for i in dynamic_sums}
            dyn_credit = {i: round(dynamic_sums[i].get(aid, (0.0, 0.0))[1], 2)
                          for i in dynamic_sums}
            diff = (init_debit + sum(dyn_debit.values()) + debit) - (
                init_credit + sum(dyn_credit.values()) + credit)
            data = {
                'account': account.display_name,
                'account_id': aid,
                'journal_ids': journals,
                'initial_total_debit': init_debit,
                'initial_total_credit': init_credit,
                'total_debit': debit,
                'total_credit': credit,
                'end_total_debit': diff if diff > 0 else 0.0,
                'end_total_credit': abs(diff) if diff <= 0 else 0.0,
            }
            if count:
                if dynamic_date_num:
                    data['dynamic_date_num'] = dynamic_date_num
                for i in range(1, count + 1):
                    # columns are shown oldest period first
                    data[f'dynamic_total_debit_{i}'] = dyn_debit[count + 1 - i]
                    data[f'dynamic_total_credit_{i}'] = dyn_credit[count + 1 - i]
            move_line_list.append(data)
        return move_line_list

    @api.model
    def get_month_name(self, date):
        """
        Retrieve the abbreviated name of the month for a given date.
        :param date: The date for which to retrieve the month's abbreviated name.
        :type date: datetime.date
        :return: Abbreviated name of the month (e.g., 'Jan', 'Feb', ..., 'Dec').
        :rtype: str
        """
        month_names = calendar.month_abbr
        return month_names[date.month]

    @api.model
    def get_xlsx_report(self, data, response, report_name, report_action):
        """
        Generate an XLSX report based on provided data and response stream.
        Generates an Excel workbook with specified report format, including
        subheadings,column headers, and row data for the given financial report
        data.
        :param str data: JSON-encoded data for the report.
        :param response: Response object to stream the generated report.
        :param str report_name: Name of the financial report.
        """
        data = json.loads(data)
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {'in_memory': True})
        start_date = data['filters']['start_date'] if \
            data['filters']['start_date'] else ''
        end_date = data['filters']['end_date'] if \
            data['filters']['end_date'] else ''
        head = workbook.add_format(
            {'font_size': 15, 'align': 'center', 'bold': True})
        sheet = workbook.add_worksheet()
        sub_heading = workbook.add_format(
            {'align': 'center', 'bold': True, 'font_size': '10px',
             'border': 1, 'bg_color': '#D3D3D3',
             'border_color': 'black'})
        filter_head = workbook.add_format(
            {'align': 'center', 'bold': True, 'font_size': '10px',
             'border': 1, 'bg_color': '#D3D3D3',
             'border_color': 'black'})
        filter_body = workbook.add_format(
            {'align': 'center', 'bold': True, 'font_size': '10px'})
        side_heading_sub = workbook.add_format(
            {'align': 'left', 'bold': True, 'font_size': '10px',
             'border': 1,
             'border_color': 'black'})
        side_heading_sub.set_indent(1)
        txt_name = workbook.add_format({'font_size': '10px', 'border': 1})
        txt_name.set_indent(2)
        sheet.set_column(0, 0, 30)
        sheet.set_column(1, 1, 20)
        sheet.set_column(2, 2, 15)
        sheet.set_column(3, 3, 15)
        col = 0
        sheet.write('A1:b1', report_name, head)
        sheet.write('B3:b4', 'Date Range', filter_head)
        sheet.write('B4:b4', 'Comparison', filter_head)
        sheet.write('B5:b4', 'Journal', filter_head)
        sheet.write('B6:b4', 'Account', filter_head)
        sheet.write('B7:b4', 'Option', filter_head)
        if start_date or end_date:
            sheet.merge_range('C3:G3', f"{start_date} to {end_date}",
                              filter_body)
        if data['filters']['comparison_number_range']:
            sheet.merge_range('C4:G4',
                              f"{data['filters']['comparison_type']} : {data['filters']['comparison_number_range']}",
                              filter_body)
        if data['filters']['journal']:
            display_names = [journal for
                             journal in data['filters']['journal']]
            display_names_str = ', '.join(display_names)
            sheet.merge_range('C5:G5', display_names_str, filter_body)
        if data['filters']['account']:
            account_keys = [account.get('display_name', 'undefined') for
                            account in data['filters']['account']]
            account_keys_str = ', '.join(account_keys)
            sheet.merge_range('C6:G6', account_keys_str, filter_body)
        if data['filters']['options']:
            option_keys = list(data['filters']['options'].keys())
            option_keys_str = ', '.join(option_keys)
            sheet.merge_range('C7:G7', option_keys_str, filter_body)
        sheet.write(9, col, '', sub_heading)
        # sheet.merge_range(9, col + 1, 9, col + 2, 'Initial Balance',
        #                   sub_heading)
        i = 1  # starting offset

        # Initial Balance header
        sheet.merge_range(9, col + i, 9, col + i + 1, 'Initial Balance', sub_heading)
        sheet.write(10, col + i, 'Debit', sub_heading)
        sheet.write(10, col + i + 1, 'Credit', sub_heading)
        i += 2

        # Dynamic date headers (safely)
        dynamic_dates = {}
        if data.get('data') and len(data['data']) > 0 and len(data['data'][0]) > 0:
            dynamic_dates = data['data'][0][0].get('dynamic_date_num', {})

        if data.get('apply_comparison') and dynamic_dates:
            for key, display in dynamic_dates.items():
                sheet.merge_range(9, col + i, 9, col + i + 1, display, sub_heading)
                sheet.write(10, col + i, 'Debit', sub_heading)
                sheet.write(10, col + i + 1, 'Credit', sub_heading)
                i += 2
        else:
            for date_view in data.get('date_viewed', []):
                sheet.merge_range(9, col + i, 9, col + i + 1, date_view, sub_heading)
                sheet.write(10, col + i, 'Debit', sub_heading)
                sheet.write(10, col + i + 1, 'Credit', sub_heading)
                i += 2

        # End Balance header
        sheet.merge_range(9, col + i, 9, col + i + 1, 'End Balance', sub_heading)
        sheet.write(10, col + i, 'Debit', sub_heading)
        sheet.write(10, col + i + 1, 'Credit', sub_heading)

        if data:
            if report_action == 'dynamic_accounts_report.action_trial_balance':
                row = 11
                for move_line in data['data'][0]:
                    sheet.write(row, col, move_line['account'],
                                side_heading_sub)
                    sheet.write(row, col + 1, move_line['initial_total_debit'],
                                txt_name)
                    sheet.write(row, col + 2,
                                move_line['initial_total_credit'], txt_name)
                    j = 3
                    if data['apply_comparison']:
                        number_of_periods = data['comparison_number_range']
                        for num in number_of_periods:
                            sheet.write(row, col + j, move_line[
                                'dynamic_total_debit_' + str(num)], txt_name)
                            sheet.write(row, col + j + 1, move_line[
                                'dynamic_total_credit_' + str(num)], txt_name)
                            j += 2
                    sheet.write(row, col + j, move_line['total_debit'],
                                txt_name)
                    sheet.write(row, col + j + 1, move_line['total_credit'],
                                txt_name)
                    sheet.write(row, col + j + 2, move_line['end_total_debit'],
                                txt_name)
                    sheet.write(row, col + j + 3,
                                move_line['end_total_credit'], txt_name)
                    row += 1
        workbook.close()
        output.seek(0)
        response.stream.write(output.read())
        output.close()
