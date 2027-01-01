# -*- coding: utf-8 -*-
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models


class PfMemberYear(models.Model):
    """One row of a member's PF ledger for a single fiscal year.

    This is the yearly statement the organisation reads/prints: opening
    balance, own & employer contribution for the year, profit, and the closing
    balance. Rows are rebuilt from :class:`pf.transaction` by
    ``pf.member._rebuild_years``.
    """
    _name = 'pf.member.year'
    _description = 'PF Member Yearly Ledger'
    _order = 'member_id, fiscal_year_id'

    member_id = fields.Many2one(
        'pf.member', required=True, ondelete='cascade', index=True)
    member_code = fields.Char(related='member_id.member_code', store=True)
    designation = fields.Char(related='member_id.designation', store=True)
    fiscal_year_id = fields.Many2one(
        'pf.fiscal.year', required=True, ondelete='cascade')

    opening_balance = fields.Monetary()
    own_contribution = fields.Monetary()
    employer_contribution = fields.Monetary()
    profit = fields.Monetary()
    withdrawal = fields.Monetary()
    closing_balance = fields.Monetary()

    currency_id = fields.Many2one(related='member_id.currency_id')
    company_id = fields.Many2one(related='member_id.company_id', store=True)

    transaction_ids = fields.Many2many(
        'pf.transaction', compute='_compute_transaction_ids',
        string='Entries of the Year')

    def _year_transactions(self):
        """Posted movements of this fiscal year (the opening entry is
        pre-year money and already sits in the opening balance)."""
        self.ensure_one()
        fy = self.fiscal_year_id
        return self.member_id.transaction_ids.filtered(lambda t: (
            t.state == 'posted' and t.entry_type != 'opening'
            and fy.date_start <= t.date <= fy.date_end)).sorted(
                lambda t: (t.date, t.id))

    @api.depends('member_id.transaction_ids', 'fiscal_year_id')
    def _compute_transaction_ids(self):
        for row in self:
            row.transaction_ids = (row._year_transactions()
                                   if row.member_id and row.fiscal_year_id
                                   else False)

    def get_monthly_rows(self):
        """One row per month of the fiscal year with a running balance."""
        self.ensure_one()
        fy = self.fiscal_year_id
        txns = self._year_transactions()
        rows = []
        balance = self.opening_balance
        month = fy.date_start.replace(day=1)
        while month <= fy.date_end:
            end = month + relativedelta(months=1, days=-1)
            m_txns = txns.filtered(lambda t: month <= t.date <= end)
            own = sum(m_txns.mapped('own_amount'))
            emp = sum(m_txns.mapped('employer_amount'))
            profit = sum(m_txns.mapped('profit_amount'))
            wd = sum(m_txns.mapped('withdrawal_amount'))
            balance += own + emp + profit - wd
            remarks = [t.description or dict(
                t._fields['entry_type'].selection)[t.entry_type]
                for t in m_txns
                if t.entry_type != 'contribution' or t.history_id]
            contrib = m_txns.filtered(lambda t: t.entry_type == 'contribution')
            if len(contrib) > 1 and not contrib.filtered('history_id'):
                remarks.append('%d contributions this month' % len(contrib))
            rows.append({
                'month': month.strftime('%b %Y'),
                'basic': sum(contrib.mapped('basic_salary')),
                'own': own,
                'employer': emp,
                'total': own + emp,
                'profit': profit,
                'withdrawal': wd,
                'balance': balance,
                'remarks': '; '.join(remarks),
            })
            month += relativedelta(months=1)
        return rows

    def action_print_monthly(self):
        return self.env.ref(
            'legh_provident_fund.action_report_pf_year_monthly'
        ).report_action(self)
