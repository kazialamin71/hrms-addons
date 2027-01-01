# -*- coding: utf-8 -*-
from datetime import date

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class PfMemberHistory(models.Model):
    """One past year of a member's PF, copied from the pre-Odoo sheet.

    Each line becomes real ledger transactions (contribution, profit,
    withdrawal) dated inside that fiscal year, so the Yearly Ledger shows the
    old years row by row with each year's opening = previous year's closing.
    The member's Opening fields then hold only the balance *before* the first
    year entered here (usually 0).
    """
    _name = 'pf.member.history'
    _description = 'PF Previous Year (from sheet)'
    _order = 'member_id, year_start'

    member_id = fields.Many2one(
        'pf.member', required=True, ondelete='cascade', index=True)
    member_code = fields.Char(related='member_id.member_code', store=True)
    year_start = fields.Integer(
        string='Year', required=True,
        help='Calendar year the fiscal year starts in: 2025 for 2025-2026.')
    fiscal_year_id = fields.Many2one(
        'pf.fiscal.year', compute='_compute_fiscal_year', store=True)
    opening_balance = fields.Monetary(compute='_compute_running', string='Opening')
    own_contribution = fields.Monetary(string='Emp. Cont.')
    employer_contribution = fields.Monetary(string='Comp. Cont.')
    profit = fields.Monetary()
    withdrawal = fields.Monetary()
    closing_balance = fields.Monetary(compute='_compute_running', string='Closing')

    currency_id = fields.Many2one(related='member_id.currency_id')
    company_id = fields.Many2one(related='member_id.company_id', store=True)

    _member_year_uniq = models.Constraint(
        'unique(member_id, year_start)',
        'This year is already entered for the member.')

    @api.constrains('year_start')
    def _check_year(self):
        for line in self:
            if not 1990 <= line.year_start <= 2100:
                raise ValidationError(
                    'Enter the year the fiscal year starts in, e.g. 2025 '
                    'for 2025-2026.')

    @api.depends('year_start')
    def _compute_fiscal_year(self):
        FiscalYear = self.env['pf.fiscal.year']
        start_month = int(self.env['ir.config_parameter'].sudo().get_param(
            'legh_provident_fund.fiscal_year_start_month', 7))
        for line in self:
            if not line.year_start or not 1990 <= line.year_start <= 2100:
                line.fiscal_year_id = False
                continue
            line.fiscal_year_id = FiscalYear._get_or_create_for_date(
                date(line.year_start, start_month, 1))

    @api.depends('member_id.opening_balance_own',
                 'member_id.opening_balance_employer',
                 'member_id.opening_balance_profit',
                 'member_id.opening_withdrawal',
                 'member_id.history_ids.year_start',
                 'member_id.history_ids.own_contribution',
                 'member_id.history_ids.employer_contribution',
                 'member_id.history_ids.profit',
                 'member_id.history_ids.withdrawal')
    def _compute_running(self):
        for member in self.mapped('member_id'):
            balance = (member.opening_balance_own
                       + member.opening_balance_employer
                       + member.opening_balance_profit
                       - member.opening_withdrawal)
            for line in member.history_ids.sorted('year_start'):
                line.opening_balance = balance
                balance += (line.own_contribution + line.employer_contribution
                            + line.profit - line.withdrawal)
                line.closing_balance = balance
        for line in self.filtered(lambda l: not l.member_id):
            line.opening_balance = line.closing_balance = 0.0

    def _ledger_transaction_vals(self):
        """Transactions this line stands for, all inside its fiscal year."""
        self.ensure_one()
        fy = self.fiscal_year_id
        base = {
            'member_id': self.member_id.id,
            'history_id': self.id,
            'fiscal_year_id': fy.id,
            'source_ref': 'HISTORY/%s' % fy.name,
        }
        vals = []
        if self.own_contribution or self.employer_contribution:
            vals.append(dict(base, date=fy.date_start,
                             entry_type='contribution',
                             own_amount=self.own_contribution,
                             employer_amount=self.employer_contribution,
                             description='Contribution %s (from sheet)' % fy.name))
        if self.withdrawal:
            vals.append(dict(base, date=fy.date_end, entry_type='withdrawal',
                             withdrawal_amount=self.withdrawal,
                             description='Withdrawal %s (from sheet)' % fy.name))
        if self.profit:
            vals.append(dict(base, date=fy.date_end, entry_type='profit',
                             profit_amount=self.profit,
                             description='Profit %s (from sheet)' % fy.name))
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines.mapped('member_id')._sync_history_ledger()
        return lines

    def write(self, vals):
        members = self.mapped('member_id')
        res = super().write(vals)
        (members | self.mapped('member_id'))._sync_history_ledger()
        return res

    def unlink(self):
        members = self.mapped('member_id')
        res = super().unlink()
        members.exists()._sync_history_ledger()
        return res
