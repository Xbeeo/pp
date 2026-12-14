# -*- coding: utf-8 -*-

from odoo import fields, models


class IrActionsReportXml(models.Model):
    # Extend the standard report action model
    _inherit = 'ir.actions.report'

    # Per-report setting: what should happen when the user clicks Print on this report
    default_print_option = fields.Selection(selection=[
        ('print', 'Print'),
        ('download', 'Download'),
        ('open', 'Open')
    ], string='Default Printing Option')

    def _get_readable_fields(self):
        # Odoo only sends "whitelisted" fields to the web client (clean_action),
        # so our new field must be added here or the JS will never receive it
        return super()._get_readable_fields() | {'default_print_option'}

    def report_action(self, docids, data=None, config=True):
        action = super().report_action(docids, data, config)
        # Normally `action` is the report action itself. But when the company has no
        # external layout configured (admin user), Odoo 19 returns the layout wizard
        # and keeps the real report action inside its context under 'report_action'
        if action.get('type') == 'ir.actions.report':
            report_action = action
        else:
            report_action = (action.get('context') or {}).get('report_action')
        if isinstance(report_action, dict):
            # Send the id and our option to the JS handler
            report_action['id'] = self.id
            report_action['default_print_option'] = self.default_print_option
        return action
