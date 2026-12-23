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
import io
import json
from dateutil.relativedelta import relativedelta
import xlsxwriter
from odoo import api, fields, models
from datetime import datetime
from odoo.tools import date_utils
from .report_utils import (analytic_domain, date_bounds, date_domain, state_domain, sums_by,
                           account_codes, journal_codes, round2)


class AccountPartnerLedger(models.TransientModel):
    """For creating Partner Ledger report"""
    _name = 'account.partner.ledger'
    _description = 'Partner Ledger Report'

    LINE_FIELDS = ['date', 'move_name', 'account_type', 'debit', 'credit',
                   'date_maturity', 'account_id', 'journal_id', 'move_id',
                   'matching_number', 'amount_currency', 'partner_id']

    def _build_partner_ledger(self, partner_ids, account_types, states,
                              start, end, initial_before, analytic=None):
        """Partner ledger with a constant number of SQL queries.

        :param partner_ids: selected partner ids (empty = every partner)
        :param initial_before: date; lines invoiced before it make up the
                               'Initial Balance' (None = no initial balance)
        """
        Line = self.env['account.move.line']
        base = [('account_type', 'in', account_types),
                ('parent_state', 'in', states)]
        base.append(('partner_id', 'in', partner_ids) if partner_ids
                    else ('partner_id', '!=', False))
        base += analytic_domain(analytic)
        rows = Line.search_read(base + date_domain(start, end),
                                self.LINE_FIELDS)
        initial = {}
        if initial_before:
            initial = sums_by(self.env, base + [
                ('invoice_date', '<', initial_before)], 'partner_id')
        # one query each for account codes, journal codes and partner names
        acc_codes = account_codes(
            self.env, {r['account_id'][0] for r in rows if r['account_id']})
        jrn_codes = journal_codes(
            self.env, {r['journal_id'][0] for r in rows if r['journal_id']})
        by_partner = {}
        for row in rows:
            row['code'] = acc_codes.get(row['account_id'][0], '') \
                if row['account_id'] else ''
            row['jrnl'] = jrn_codes.get(row['journal_id'][0], '') \
                if row['journal_id'] else ''
            by_partner.setdefault(row['partner_id'][0], []).append(row)
        all_ids = set(by_partner) | set(initial) | set(partner_ids or [])
        names = {p['id']: p['name'] for p in
                 self.env['res.partner'].browse(list(all_ids)).read(['name'])}
        symbol = self.env.company.currency_id.symbol
        partner_dict, partner_totals = {}, {}
        for pid in sorted(all_ids, key=lambda i: (names.get(i) or '').lower()):
            name = names.get(pid) or ''
            lines = by_partner.get(pid, [])
            init_debit, init_credit = initial.get(pid, (0.0, 0.0))
            partner_dict[name] = [[line] for line in lines]
            partner_totals[name] = {
                'total_debit': round2(sum(l['debit'] for l in lines)),
                'total_credit': round2(sum(l['credit'] for l in lines)),
                'currency_id': symbol,
                'partner_id': pid,
                'initial_balance': init_debit - init_credit,
                'move_name': 'Initial Balance',
                'initial_debit': init_debit,
                'initial_credit': init_credit,
            }
        partner_dict['partner_totals'] = partner_totals
        return partner_dict

    @api.model
    def view_report(self, option=None, tag=None):
        """All partners, all dates (initial balance = before opening date)."""
        opening = self.env.company.account_opening_date
        return self._build_partner_ledger(
            [], ['liability_payable', 'asset_receivable'], ['posted'],
            None, None, opening)

    @api.model
    def get_filter_values(self, partner_id, data_range, account, options,
                          analytic=None):
        """Filtered partner ledger (date range, Receivable/Payable, draft)."""
        account = account or {}
        types = []
        if not account or ('Receivable' in account and 'Payable' in account):
            types = ['liability_payable', 'asset_receivable']
        elif 'Receivable' in account:
            types = ['asset_receivable']
        elif 'Payable' in account:
            types = ['liability_payable']
        start, end = date_bounds(data_range, fields.Date.today())
        initial_before = start
        if not start and end:
            initial_before = self.env.company.account_opening_date
        return self._build_partner_ledger(
            partner_id or [], types, state_domain(options), start, end,
            initial_before, analytic)

    @api.model
    def get_xlsx_report(self, data, response, report_name, report_action):
        """
        Generate an Excel report based on the provided data.

        :param data: The data used to generate the report.
        :type data: str (JSON format)

        :param response: The response object to write the report to.
        :type response: object

        :param report_name: The name of the report.
        :type report_name: str

        :return: None
        """
        data = json.loads(data)
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {'in_memory': True})
        start_date = data['filters']['start_date'] if data['filters']['start_date'] else ''
        end_date = data['filters']['end_date'] if data['filters']['end_date'] else ''
        sheet = workbook.add_worksheet()

        # Define formats
        head = workbook.add_format({'font_size': 15, 'align': 'center', 'bold': True})
        head_highlight = workbook.add_format({'font_size': 10, 'align': 'center', 'bold': True})
        sub_heading = workbook.add_format(
            {'align': 'center', 'bold': True, 'font_size': '10px', 'border': 1, 'bg_color': '#D3D3D3',
             'border_color': 'black'})
        filter_head = workbook.add_format(
            {'align': 'center', 'bold': True, 'font_size': '10px', 'border': 1, 'bg_color': '#D3D3D3',
             'border_color': 'black'})
        filter_body = workbook.add_format({'align': 'center', 'bold': True, 'font_size': '10px'})
        side_heading_sub = workbook.add_format(
            {'align': 'left', 'bold': True, 'font_size': '10px', 'border': 1, 'border_color': 'black'})
        side_heading_sub.set_indent(1)
        txt_name = workbook.add_format({'font_size': '10px', 'border': 1,
                                        'num_format': '#,##0.00'})
        txt_name.set_indent(2)

        # Set column widths
        sheet.set_column(0, 0, 30)
        sheet.set_column(1, 1, 20)
        sheet.set_column(2, 2, 15)
        sheet.set_column(3, 3, 15)

        # Write headers and filters
        col = 0
        sheet.write('A1:B1', report_name, head)
        sheet.write('B3:B4', 'Date Range', filter_head)
        sheet.write('B4:B4', 'Partners', filter_head)
        sheet.write('B5:B4', 'Accounts', filter_head)
        sheet.write('B6:B4', 'Options', filter_head)

        if start_date or end_date:
            sheet.merge_range('C3:G3', f"{start_date} to {end_date}", filter_body)

        if data['filters']['partner']:
            display_names = [partner.get('display_name', 'undefined') for partner in data['filters']['partner']]
            display_names_str = ', '.join(display_names)
            sheet.merge_range('C4:G4', display_names_str, filter_body)

        if data['filters']['account']:
            account_keys = list(data['filters']['account'].keys())
            account_keys_str = ', '.join(account_keys)
            sheet.merge_range('C5:G5', account_keys_str, filter_body)

        if data['filters']['options']:
            option_keys = list(data['filters']['options'].keys())
            option_keys_str = ', '.join(option_keys)
            sheet.merge_range('C6:G6', option_keys_str, filter_body)

        # Define a helper function to format numbers with thousand separators
        def format_number(value):
            if value is None:
                return "0.00"
            return "{:,.2f}".format(float(value))

        # Process partner data
        if data and report_action == 'dynamic_accounts_report.action_partner_ledger':
            sheet.write(8, col, ' ', sub_heading)
            sheet.write(8, col + 1, 'JNRL', sub_heading)
            sheet.write(8, col + 2, 'Account', sub_heading)
            sheet.merge_range('D9:E9', 'Ref', sub_heading)
            sheet.merge_range('F9:G9', 'Due Date', sub_heading)
            sheet.merge_range('H9:I9', 'Debit', sub_heading)
            sheet.merge_range('J9:K9', 'Credit', sub_heading)
            sheet.merge_range('L9:M9', 'Balance', sub_heading)

            row = 8
            # Ensure data['partners'] is iterable; default to empty list if None
            partners = data.get('partners', []) or []
            for partner in partners:
                row += 1
                # Format partner totals
                total_debit = data['total'][partner]['total_debit'] if data['total'] and partner in data['total'] else 0
                total_credit = data['total'][partner]['total_credit'] if data['total'] and partner in data[
                    'total'] else 0
                balance = total_debit - total_credit

                sheet.write(row, col, partner, txt_name)
                sheet.write(row, col + 1, ' ', txt_name)
                sheet.write(row, col + 2, ' ', txt_name)
                sheet.merge_range(row, col + 3, row, col + 4, ' ', txt_name)
                sheet.merge_range(row, col + 5, row, col + 6, ' ', txt_name)
                sheet.merge_range(row, col + 7, row, col + 8, format_number(total_debit), txt_name)
                sheet.merge_range(row, col + 9, row, col + 10, format_number(total_credit), txt_name)
                sheet.merge_range(row, col + 11, row, col + 12, format_number(balance), txt_name)

                # Handle initial balance
                initial_balance = data['total'][partner]['initial_balance'] if data['total'] and partner in data[
                    'total'] else 0
                if initial_balance != 0 and (
                        data.get('expanded') is None
                        or partner in data['expanded']):
                    row += 1
                    initial_debit = data['total'][partner]['initial_debit'] if data['total'] and partner in data[
                        'total'] else 0
                    initial_credit = data['total'][partner]['initial_credit'] if data['total'] and partner in data[
                        'total'] else 0

                    sheet.write(row, col, '', txt_name)
                    sheet.write(row, col + 1, ' ', txt_name)
                    sheet.write(row, col + 2, ' ', txt_name)
                    sheet.merge_range(row, col + 3, row, col + 4, 'Initial Balance', head_highlight)
                    sheet.merge_range(row, col + 5, row, col + 6, ' ', txt_name)
                    sheet.merge_range(row, col + 7, row, col + 8, format_number(initial_debit), txt_name)
                    sheet.merge_range(row, col + 9, row, col + 10, format_number(initial_credit), txt_name)
                    sheet.merge_range(row, col + 11, row, col + 12, format_number(initial_balance), txt_name)

                # Process move lines for the partner
                for rec in (data['data'][partner] if data.get('expanded') is None
                                    or partner in data['expanded'] else []):
                    row += 1
                    sheet.write(row, col, rec[0]['date'], txt_name)
                    sheet.write(row, col + 1, rec[0]['jrnl'], txt_name)
                    sheet.write(row, col + 2, rec[0]['code'], txt_name)
                    sheet.merge_range(row, col + 3, row, col + 4, rec[0]['move_name'], txt_name)
                    sheet.merge_range(row, col + 5, row, col + 6, rec[0]['date_maturity'] or '', txt_name)
                    sheet.merge_range(row, col + 7, row, col + 8, format_number(rec[0]['debit']), txt_name)
                    sheet.merge_range(row, col + 9, row, col + 10, format_number(rec[0]['credit']), txt_name)
                    sheet.merge_range(row, col + 11, row, col + 12, ' ', txt_name)

            # Grand totals
            row += 1
            # Ensure grand_total values are numbers
            grand_total_debit = data['grand_total']['total_debit'] if data['grand_total'] and data['grand_total'][
                'total_debit'] is not None else 0
            grand_total_credit = data['grand_total']['total_credit'] if data['grand_total'] and data['grand_total'][
                'total_credit'] is not None else 0
            grand_balance = grand_total_debit - grand_total_credit

            sheet.merge_range(row, col, row, col + 6, 'Total', filter_head)
            sheet.merge_range(row, col + 7, row, col + 8, format_number(grand_total_debit), filter_head)
            sheet.merge_range(row, col + 9, row, col + 10, format_number(grand_total_credit), filter_head)
            sheet.merge_range(row, col + 11, row, col + 12, format_number(grand_balance), filter_head)

        workbook.close()
        output.seek(0)
        response.stream.write(output.read())
        output.close()