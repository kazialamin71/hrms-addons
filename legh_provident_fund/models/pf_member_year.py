# -*- coding: utf-8 -*-
from odoo import fields, models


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
