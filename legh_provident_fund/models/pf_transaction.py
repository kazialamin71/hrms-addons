# -*- coding: utf-8 -*-
from odoo import api, fields, models


class PfTransaction(models.Model):
    """A single movement in a member's PF account.

    This is the ledger's source of truth: the opening balance, contributions,
    profit, withdrawals and the final settlement are all rows here, so every
    balance derives from summing transactions.
    """
    _name = 'pf.transaction'
    _description = 'PF Transaction'
    _order = 'date desc, id desc'

    member_id = fields.Many2one(
        'pf.member', required=True, ondelete='cascade', index=True)
    member_code = fields.Char(related='member_id.member_code', store=True)
    date = fields.Date(required=True, default=fields.Date.context_today)
    fiscal_year_id = fields.Many2one('pf.fiscal.year', readonly=True)
    entry_type = fields.Selection(
        [('opening', 'Opening Balance'),
         ('contribution', 'Contribution'),
         ('profit', 'Profit'),
         ('withdrawal', 'Withdrawal'),
         ('settlement', 'Settlement'),
         ('loan', 'Loan Disbursement'),
         ('loan_repayment', 'Loan Repayment'),
         ('adjustment', 'Adjustment')],
        required=True, default='contribution')

    basic_salary = fields.Monetary(help='Basic salary the contribution is on.')
    own_amount = fields.Monetary(string='Own Contribution')
    employer_amount = fields.Monetary(string='Employer Contribution')
    profit_amount = fields.Monetary(string='Profit')
    withdrawal_amount = fields.Monetary(string='Withdrawal / Paid Out')
    loan_amount = fields.Monetary(
        string='Loan (+ given / - repaid)',
        help='Movement of the loan taken against the PF balance: positive '
             'when a loan is disbursed, negative when it is repaid. A loan '
             'does not change the PF balance; it is owed back to it.')
    loan_id = fields.Many2one('pf.loan', string='Loan', index=True,
                              ondelete='cascade')

    history_id = fields.Many2one(
        'pf.member.history', string='Previous Year Line', index=True,
        ondelete='cascade', readonly=True,
        help='Set on entries generated from a previous-year sheet line.')
    source_ref = fields.Char(
        string='Source Reference', copy=False,
        help='Payslip batch / import batch reference, used to avoid '
             'duplicate imports.')
    description = fields.Char()
    state = fields.Selection(
        [('draft', 'Draft'), ('posted', 'Posted'),
         ('superseded', 'Superseded')],
        default='posted', required=True,
        help='Superseded: replaced by a later payroll batch of the same '
             'month; kept for history but not counted in any balance.')
    superseded_by_ref = fields.Char(
        string='Replaced By', copy=False, readonly=True,
        help='Source reference of the entry that replaced this one.')

    currency_id = fields.Many2one(related='member_id.currency_id')
    company_id = fields.Many2one(related='member_id.company_id', store=True)

    @api.model
    def _resolve_fiscal_year(self, date):
        return self.env['pf.fiscal.year']._get_or_create_for_date(date)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('fiscal_year_id') and vals.get('date'):
                fy = self._resolve_fiscal_year(fields.Date.to_date(vals['date']))
                vals['fiscal_year_id'] = fy.id
        return super().create(vals_list)

    def write(self, vals):
        if 'date' in vals and 'fiscal_year_id' not in vals:
            fy = self._resolve_fiscal_year(fields.Date.to_date(vals['date']))
            vals['fiscal_year_id'] = fy.id
        return super().write(vals)
