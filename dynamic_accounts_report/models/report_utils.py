# -*- coding: utf-8 -*-
"""Shared helpers used by all dynamic accounting reports.

The helpers exist for one reason: speed.  The old code looped over every
partner / account and fired a new ``search()`` or ``read()`` inside the loop
(hundreds or thousands of SQL queries per report).  The helpers below fetch
everything in ONE query and group it in Python.
"""
from collections import OrderedDict
from datetime import date, datetime

from dateutil.relativedelta import relativedelta
from odoo.tools import date_utils


def parse_date(value):
    """Return a ``date`` from 'YYYY-MM-DD' / date / datetime, else None."""
    if not value:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(str(value)[:10], '%Y-%m-%d').date()
    except ValueError:
        return None


def date_bounds(date_range, today, cap_today=False):
    """Convert the date filter coming from the UI into (start, end).

    ``date_range`` can be a keyword ('month', 'year', 'quarter',
    'last-month', 'last-year', 'last-quarter'), a dict with optional
    ``start_date`` / ``end_date`` or empty.  Either bound may be None.
    ``cap_today`` stops 'month' / 'year' at today (General Ledger style).
    """
    if not date_range:
        return None, None
    if isinstance(date_range, dict):
        return (parse_date(date_range.get('start_date')),
                parse_date(date_range.get('end_date')))
    quarter_start, quarter_end = date_utils.get_quarter(today)
    if date_range == 'month':
        start = today.replace(day=1)
        end = start + relativedelta(months=1, days=-1)
    elif date_range == 'year':
        start = today.replace(month=1, day=1)
        end = today.replace(month=12, day=31)
    elif date_range == 'quarter':
        start, end = quarter_start, quarter_end
    elif date_range == 'last-month':
        start = today.replace(day=1) - relativedelta(months=1)
        end = today.replace(day=1) - relativedelta(days=1)
    elif date_range == 'last-year':
        start = today.replace(month=1, day=1) - relativedelta(years=1)
        end = today.replace(month=1, day=1) - relativedelta(days=1)
    elif date_range == 'last-quarter':
        start = quarter_start - relativedelta(months=3)
        end = quarter_start - relativedelta(days=1)
    else:
        return None, None
    if cap_today and date_range in ('month', 'year') and end > today:
        end = today
    return start, end


def date_domain(start, end, field='date'):
    domain = []
    if start:
        domain.append((field, '>=', start))
    if end:
        domain.append((field, '<=', end))
    return domain


def state_domain(options):
    """['posted'] or ['posted', 'draft'] depending on the UI option."""
    if options and 'draft' in options:
        return ['posted', 'draft']
    return ['posted']


def sums_by(env, domain, group_field):
    """{record_id: (debit, credit)} in one SQL GROUP BY query."""
    rows = env['account.move.line']._read_group(
        domain, [group_field], ['debit:sum', 'credit:sum'])
    return {rec.id: (debit or 0.0, credit or 0.0)
            for rec, debit, credit in rows if rec}


def group_lines(rows, key):
    """Group ``search_read`` dicts by ``key`` (a many2one tuple field).

    Returns OrderedDict {(id, display_name): [row, ...]} sorted by name.
    """
    grouped = {}
    for row in rows:
        val = row.get(key)
        if val:
            grouped.setdefault(tuple(val), []).append(row)
    return OrderedDict(sorted(grouped.items(), key=lambda kv: kv[0][1] or ''))


def account_codes(env, account_ids):
    """{account_id: code} for many accounts with one query."""
    if not account_ids:
        return {}
    return {a['id']: a['code'] or '' for a in
            env['account.account'].browse(list(account_ids)).read(['code'])}


def journal_codes(env, journal_ids):
    if not journal_ids:
        return {}
    return {j['id']: j['code'] or '' for j in
            env['account.journal'].browse(list(journal_ids)).read(['code'])}


def round2(value):
    return round(value or 0.0, 2)


def build_book(env, journal_type, partner_ids, account_ids, date_range,
               options, include_accounts=False, analytic=None):
    """Bank Book / Cash Book data (one query for all move lines)."""
    journals = env['account.journal'].search([('type', '=', journal_type)])
    domain = [('parent_state', 'in', state_domain(options)),
              ('journal_id', 'in', journals.ids)]
    if partner_ids:
        domain.append(('partner_id', 'in', partner_ids))
    if account_ids:
        domain.append(('account_id', 'in', account_ids))
    domain += analytic_domain(analytic)
    start, end = date_bounds(date_range, date.today())
    domain += date_domain(start, end)
    rows = env['account.move.line'].search_read(
        domain, ['date', 'journal_id', 'partner_id', 'move_name', 'debit',
                 'move_id', 'credit', 'name', 'ref', 'account_id'])
    symbol = env.company.currency_id.symbol
    data, totals, accounts = {}, {}, []
    for (account_id, name), lines in group_lines(rows, 'account_id').items():
        data[name] = lines
        totals[name] = {
            'total_debit': round2(sum(l['debit'] for l in lines)),
            'total_credit': round2(sum(l['credit'] for l in lines)),
            'currency_id': symbol}
        accounts.append({'id': account_id, 'display_name': name,
                         'name': name})
    data['move_lines_total'] = totals
    if include_accounts:
        data['accounts'] = accounts
    return data


def build_aged(env, account_type, amount_field, to_date, partner_ids,
               analytic=None):
    """Aged Receivable / Payable (open items bucketed by days overdue).

    One query for all open move lines, one for partner names.
    Returns {partner_name: [line, ...], 'partner_totals': {...}} where every
    amount is a plain number (the UI formats it with thousand separators).
    """
    domain = [('parent_state', '=', 'posted'),
              ('account_type', '=', account_type),
              ('reconciled', '=', False)]
    if to_date:
        domain.append(('date', '<=', to_date))
    if partner_ids:
        domain.append(('partner_id', 'in', partner_ids))
    else:
        domain.append(('partner_id', '!=', False))
    domain += analytic_domain(analytic)
    rows = env['account.move.line'].search_read(
        domain, ['name', 'move_name', 'date', 'amount_currency', 'account_id',
                 'date_maturity', 'currency_id', amount_field, 'move_id',
                 'partner_id'])
    today = date.today()
    by_partner = {}
    for row in rows:
        days = (today - row['date_maturity']).days if row['date_maturity'] \
            else 0
        amount = row[amount_field]
        row['diff0'] = amount if days <= 0 else 0.0
        row['diff1'] = amount if 0 < days <= 30 else 0.0
        row['diff2'] = amount if 30 < days <= 60 else 0.0
        row['diff3'] = amount if 60 < days <= 90 else 0.0
        row['diff4'] = amount if 90 < days <= 120 else 0.0
        row['diff5'] = amount if days > 120 else 0.0
        by_partner.setdefault(row['partner_id'][0], []).append(row)
    all_ids = set(by_partner) | set(partner_ids or [])
    names = {p['id']: p['name'] for p in
             env['res.partner'].browse(list(all_ids)).read(['name'])}
    symbol = env.company.currency_id.symbol
    result, totals = {}, {}
    for pid in sorted(all_ids, key=lambda i: (names.get(i) or '').lower()):
        name = names.get(pid) or ''
        lines = by_partner.get(pid, [])
        result[name] = lines
        total = {'%s_sum' % amount_field: sum(l[amount_field] for l in lines),
                 'currency_id': symbol, 'partner_id': pid}
        for i in range(6):
            total['diff%d_sum' % i] = round2(sum(l['diff%d' % i]
                                                 for l in lines))
        totals[name] = total
    result['partner_totals'] = totals
    return result


def analytic_domain(analytic):
    """Domain for the 'Analytic' filter (ids of analytic accounts)."""
    return [('analytic_distribution', 'in', analytic)] if analytic else []


def book_accounts(env, journal_type):
    """Accounts used by the bank / cash journals (for the Account filter)."""
    journals = env['account.journal'].search([('type', '=', journal_type)])
    rows = env['account.move.line']._read_group(
        [('parent_state', '=', 'posted'), ('journal_id', 'in', journals.ids)],
        ['account_id'])
    return sorted(({'id': a.id, 'display_name': a.display_name,
                    'name': a.display_name} for (a,) in rows),
                  key=lambda a: a['display_name'] or '')
