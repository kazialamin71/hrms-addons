# -*- coding: utf-8 -*-
from odoo import fields, models


class PfSettlementScheme(models.Model):
    """A configurable payout scheme applied when a member is settled.

    Each scheme sets the percentage of each component that is paid out, so the
    organisation can add any variation without code changes. Examples seeded by
    the module:

    * Own Contribution Only  -> own 100%, employer 0%, profit 100%
    * 75% of Both            -> own 75%,  employer 75%, profit 75%
    * 100% Full Settlement   -> own 100%, employer 100%, profit 100%
    """
    _name = 'pf.settlement.scheme'
    _description = 'PF Settlement Scheme'
    _order = 'sequence, id'

    name = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    own_pct = fields.Float(
        string='Own Contribution %', default=100.0,
        help='Percentage of the member own contribution paid out.')
    employer_pct = fields.Float(
        string='Employer Contribution %', default=100.0,
        help='Percentage of the employer contribution paid out.')
    profit_pct = fields.Float(
        string='Profit %', default=100.0,
        help='Percentage of accrued profit paid out.')
    min_tenure_years = fields.Float(
        string='Minimum Tenure (years)',
        help='Informational: the tenure this scheme is intended for.')
    active = fields.Boolean(default=True)
    note = fields.Char('Description')
