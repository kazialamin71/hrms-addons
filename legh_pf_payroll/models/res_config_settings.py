# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    pf_account_id = fields.Many2one(
        related='company_id.pf_account_id', readonly=False)
    pf_loan_account_id = fields.Many2one(
        related='company_id.pf_loan_account_id', readonly=False)
    pf_forfeit_account_id = fields.Many2one(
        related='company_id.pf_forfeit_account_id', readonly=False)
    pf_journal_id = fields.Many2one(
        related='company_id.pf_journal_id', readonly=False)
