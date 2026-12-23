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
from odoo import models, fields, api
from odoo.tools.date_utils import get_month, get_fiscal_year, \
    get_quarter_number, subtract
from .report_utils import (analytic_domain, date_domain, parse_date,
                           state_domain)


class TaxReport(models.TransientModel):
    """For creating Tax report."""
    _name = 'tax.report'
    _description = 'Tax Report'

    def _tax_period_sums(self, domain, group):
        """{(tax_id[, account_id]): (debit + credit, line_count)} - 1 query."""
        rows = self.env['account.move.line']._read_group(
            domain + [('tax_ids', '!=', False)], group,
            ['debit:sum', 'credit:sum', '__count'])
        size = len(group)
        return {tuple(rec.id for rec in row[:size]):
                ((row[size] or 0.0) + (row[size + 1] or 0.0), row[size + 2])
                for row in rows}

    def _tax_rows(self, start_date, end_date, count, comparison_type, states,
                  report_type, analytic):
        """Sale / purchase tax lines (FAST: one query per period)."""
        base = [('parent_state', 'in', states)] + analytic_domain(analytic)
        by_account = bool(report_type and 'account' in report_type)
        by_tax_account = bool(not by_account and report_type
                              and 'tax' in report_type)
        group = ['tax_ids', 'account_id'] if (by_account or by_tax_account) \
            else ['tax_ids']
        main = self._tax_period_sums(
            base + date_domain(start_date, end_date), group)
        periods, dynamic_date_num = {}, {}
        if count:
            def shift(day, i):
                if comparison_type == 'year':
                    return subtract(day, years=i)
                if comparison_type == 'month':
                    return subtract(day, months=i)
                return subtract(day, months=i * 3)

            def label(day):
                if comparison_type == 'month':
                    return self.get_month_name(day) + ' ' + str(day.year)
                if comparison_type == 'quarter':
                    return 'Q ' + str(get_quarter_number(day)) + ' ' \
                        + str(day.year)
            if comparison_type in ('month', 'quarter'):
                dynamic_date_num['dynamic_date_num0'] = label(start_date)
            for i in range(1, count + 1):
                p_start, p_end = shift(start_date, i), shift(end_date, i)
                periods[i] = self._tax_period_sums(
                    base + date_domain(p_start, p_end), group)
                if comparison_type in ('month', 'quarter'):
                    dynamic_date_num['dynamic_date_num%d' % i] = label(p_start)
        if group == ['tax_ids']:
            # one row per tax, even when the period has no entries
            all_taxes = self.env['account.move.line']._read_group(
                [('tax_ids', '!=', False)], ['tax_ids'])
            keys = [(t.id,) for (t,) in all_taxes]
        else:
            keys = list(main)
        taxes = {t.id: t for t in self.env['account.tax'].browse(
            {k[0] for k in keys})}
        accounts = {}
        if len(group) == 2:
            accounts = {a.id: a for a in self.env['account.account'].browse(
                {k[1] for k in keys})}
        if by_account:     # grouped by account first, then by tax
            keys.sort(key=lambda k: (accounts[k[1]].display_name or '',
                                     taxes[k[0]].name or ''))
        else:
            keys.sort(key=lambda k: (taxes[k[0]].name or '',
                                     accounts[k[1]].display_name
                                     if len(k) > 1 else ''))
        sale, purchase = [], []
        for key in keys:
            tax = taxes[key[0]]
            if tax.type_tax_use not in ('sale', 'purchase'):
                continue
            net = main.get(key, (0.0, 0))[0]
            rate = tax.amount / 100
            line = {'name': tax.name, 'amount': tax.amount,
                    'net': round(net, 2), 'tax': round(net * rate, 2)}
            if len(key) > 1:
                line['account'] = accounts[key[1]].display_name
            if count:
                nets = {'dynamic_total_net_sum%d' % i:
                        periods[i].get(key, (0.0, 0))[0] for i in periods}
                line['dynamic net'] = nets
                line['dynamic tax'] = {
                    'dynamic_total_tax_sum%d' % i:
                    nets['dynamic_total_net_sum%d' % i] * rate
                    for i in periods}
            (sale if tax.type_tax_use == 'sale' else purchase).append(line)
        return sale, purchase, dynamic_date_num

    @api.model
    def view_report(self, analytic=None):
        """Tax report of the current month (posted entries)."""
        start, end = get_month(fields.Date.today())
        sale, purchase, __ = self._tax_rows(
            start, end, 0, None, ['posted'], None, analytic)
        return {'sale': sale, 'purchase': purchase}

    @api.model
    def get_filter_values(self, start_date, end_date, comparison_number,
                          comparison_type, options, report_type,
                          analytic=None):
        """Filtered tax report (period, comparison, draft, analytic)."""
        start_date = parse_date(start_date)
        end_date = parse_date(end_date)
        if comparison_type == 'year':
            start_date = get_fiscal_year(start_date)[0]
            end_date = get_fiscal_year(end_date)[1]
        count = int(comparison_number) if comparison_number else 0
        sale, purchase, dynamic_date_num = self._tax_rows(
            start_date, end_date, count, comparison_type,
            state_domain(options), report_type, analytic)
        return {'dynamic_date_num': dynamic_date_num, 'sale': sale,
                'purchase': purchase}

    @api.model
    def get_month_name(self, date):
        """
        Retrieve the abbreviated name of the month for a given date.

        :param date: The date for which to retrieve the month's abbreviated
                     name.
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
        txt_name = workbook.add_format({'font_size': '10px', 'border': 1})
        txt_name.set_indent(2)
        sheet.set_column(0, 0, 30)
        sheet.set_column(1, 1, 20)
        sheet.set_column(2, 2, 15)
        sheet.set_column(3, 3, 15)
        col = 0
        sheet.write('A3:b4', report_name, sub_heading)
        sheet.write(5, col, '', sub_heading)
        i = 1
        for date_view in data['date_viewed']:
            sheet.merge_range(5, col + i, 5, col + i + 1, date_view,
                              sub_heading)
            i += 2
        j = 1
        prev_account = None
        prev_tax = None
        sheet.write(6, col, '', sub_heading)
        for date in data['date_viewed']:
            sheet.write(6, col + j, 'NET', sub_heading)
            sheet.write(6, col + j + 1, 'TAX', sub_heading)
            j += 2
        sheet.write(7, col, 'Sales', sub_heading)
        sheet.write(7, col + 1, ' ', sub_heading)
        sheet.write(7, col + 2, data['sale_total'], sub_heading)
        row = 8
        for sale in data['data']['sale']:
            if data['report_type']:
                if list(data['report_type'].keys())[0] == 'account':
                    if prev_account != sale['account']:
                        prev_account = sale['account']
                        sheet.write(row, col, sale['account'], txt_name)
                        sheet.write(row, col + 1, '', txt_name)
                        sheet.write(row, col + 2, '', txt_name)
                elif list(data['report_type'].keys())[0] == 'tax':
                    if prev_tax != sale['name']:
                        prev_tax = sale['name']
                        sheet.write(row, col, sale['name'] + '(' + str(
                            sale['amount']) + '%)', txt_name)
                        sheet.write(row, col + 1, '', txt_name)
                        sheet.write(row, col + 2, '', txt_name)
                row += 1
                if data['apply_comparison']:
                    if sale['dynamic net']:
                        periods = data['comparison_number_range']
                        for num in periods:
                            if sale['dynamic net'][
                                'dynamic_total_net_sum' + str(num)]:
                                sheet.write(row, col + j, sale['dynamic net'][
                                    'dynamic_total_net_sum' + str(num)],
                                            txt_name)
                            if sale['dynamic tax'][
                                'dynamic_total_tax_sum' + str(num)]:
                                sheet.write(row, col, sale['dynamic tax'][
                                    'dynamic_total_tax_sum' + str(num)],
                                            txt_name)
                            j += 2
                j = 0
                sheet.write(row, col + j, sale['name'], txt_name)
                sheet.write(row, col + j + 1, sale['net'], txt_name)
                sheet.write(row, col + j + 2, sale['tax'], txt_name)
            else:
                j = 0
                sheet.write(row, col + j, sale['name'], txt_name)
                sheet.write(row, col + j + 1, sale['net'], txt_name)
                sheet.write(row, col + j + 2, sale['tax'], txt_name)
                row += 1
        row += 1
        sheet.write(row, col, 'Purchase', sub_heading)
        sheet.write(row, col + 1, ' ', sub_heading)
        sheet.write(row, col + 2, data['purchase_total'], sub_heading)
        row += 1
        for purchase in data['data']['purchase']:
            if data['report_type']:
                if list(data['report_type'].keys())[0] == 'account':
                    if prev_account != purchase['account']:
                        prev_account = purchase['account']
                        sheet.write(row, col, purchase['account'], txt_name)
                        sheet.write(row, col + 1, '', txt_name)
                        sheet.write(row, col + 2, '', txt_name)
                elif list(data['report_type'].keys())[0] == 'tax':
                    if prev_tax != purchase['name']:
                        prev_tax = purchase['name']
                        sheet.write(row, col, purchase['name'] + '(' + str(
                            purchase['amount']) + '%)', txt_name)
                        sheet.write(row, col + 1, '', txt_name)
                        sheet.write(row, col + 2, '', txt_name)
                row += 1
                if data['apply_comparison']:
                    if purchase['dynamic net']:
                        periods = data['comparison_number_range']
                        for num in periods:
                            if purchase['dynamic net'][
                                'dynamic_total_net_sum' + str(num)]:
                                sheet.write(row, col + j,
                                            purchase['dynamic net'][
                                                'dynamic_total_net_sum' + str(
                                                    num)],
                                            txt_name)
                            if purchase['dynamic tax'][
                                'dynamic_total_tax_sum' + str(num)]:
                                sheet.write(row, col, purchase['dynamic tax'][
                                    'dynamic_total_tax_sum' + str(num)],
                                            txt_name)
                            j += 2
                j = 0
                sheet.write(row, col + j, purchase['name'], txt_name)
                sheet.write(row, col + j + 1, purchase['net'], txt_name)
                sheet.write(row, col + j + 2, purchase['tax'], txt_name)
            else:
                j = 0
                sheet.write(row, col + j, purchase['name'], txt_name)
                sheet.write(row, col + j + 1, purchase['net'], txt_name)
                sheet.write(row, col + j + 2, purchase['tax'], txt_name)
                row += 1
        row += 1
        sheet.write(row, col, 'Purchase', sub_heading)
        sheet.write(row, col + 1, ' ', sub_heading)
        sheet.write(row, col + 2, data['purchase_total'], sub_heading)
        row += 1
        workbook.close()
        output.seek(0)
        response.stream.write(output.read())
        output.close()
