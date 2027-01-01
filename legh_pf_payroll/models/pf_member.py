# -*- coding: utf-8 -*-
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models


class PfMember(models.Model):
    _inherit = 'pf.member'

    employee_id = fields.Many2one(
        'hr.employee', string='Employee', index=True, tracking=True,
        help='Payroll posts this employee\'s PF contribution and loan '
             'installments to this member.')

    _employee_uniq = models.Constraint(
        'unique(employee_id)',
        'An employee can be linked to only one PF member.')

    # --- one payroll posting per member per month -------------------------
    PAYROLL_REF = 'PAYSLIP/%'

    @staticmethod
    def _pf_month_bounds(date):
        start = date.replace(day=1)
        return start, start + relativedelta(months=1, days=-1)

    def _pf_payroll_entries(self, date, entry_types, states):
        start, end = self._pf_month_bounds(date)
        return self.env['pf.transaction'].sudo().search([
            ('member_id', 'in', self.ids),
            ('source_ref', '=like', self.PAYROLL_REF),
            ('entry_type', 'in', list(entry_types)),
            ('state', 'in', list(states)),
            ('date', '>=', start), ('date', '<=', end),
        ])

    def _pf_supersede_month(self, date, keep_ref, entry_types):
        """Payroll closed again for the same month: the latest batch wins.

        Earlier payroll entries of the month are kept for history but marked
        superseded, so they no longer count in any balance."""
        old = self._pf_payroll_entries(date, entry_types, ['posted']).filtered(
            lambda t: t.source_ref != keep_ref)
        if old:
            old.write({'state': 'superseded', 'superseded_by_ref': keep_ref})
            old.loan_id._refresh_state()
        return old

    def _pf_restore_month(self, date, entry_types):
        """The batch that won the month was reopened: bring back the latest
        superseded payroll entries of that month (one batch only)."""
        for member in self:
            for entry_type in entry_types:
                if member._pf_payroll_entries(date, [entry_type], ['posted']):
                    continue
                old = member._pf_payroll_entries(
                    date, [entry_type], ['superseded'])
                if not old:
                    continue
                latest_ref = max(old, key=lambda t: t.id).source_ref
                back = old.filtered(lambda t: t.source_ref == latest_ref)
                back.write({'state': 'posted', 'superseded_by_ref': False})
                back.loan_id._refresh_state()

    @api.model
    def _pf_supersede_existing_duplicates(self):
        """One-off clean-up: where a month already holds payroll entries from
        more than one batch, keep only the most recent batch's entries."""
        txns = self.env['pf.transaction'].sudo().search([
            ('source_ref', '=like', self.PAYROLL_REF),
            ('entry_type', 'in', ('contribution', 'loan_repayment')),
            ('state', '=', 'posted'),
        ])
        groups = {}
        for t in txns:
            key = (t.member_id.id, t.entry_type, t.date.year, t.date.month)
            groups.setdefault(key, self.env['pf.transaction'])
            groups[key] |= t
        members = self.browse()
        for group in groups.values():
            if len(set(group.mapped('source_ref'))) < 2:
                continue
            keep_ref = max(group, key=lambda t: t.id).source_ref
            old = group.filtered(lambda t: t.source_ref != keep_ref)
            old.write({'state': 'superseded', 'superseded_by_ref': keep_ref})
            old.loan_id._refresh_state()
            members |= old.member_id
        members._rebuild_years()
        return True
