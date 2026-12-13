# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    pf_account_id = fields.Many2one(
        'account.account', string='Provident Fund Account',
        help='PF liability, e.g. 112431 Provident Fund (CPF). Debited when '
             'PF money is paid out.')
    pf_loan_account_id = fields.Many2one(
        'account.account', string='PF Loan Account',
        help='Receivable for loans given against PF. Debited on '
             'disbursement; credited by payroll installments (map the '
             '"CPF Loan (13)" salary voucher column to it) and by recovery '
             'at settlement.')
    pf_forfeit_account_id = fields.Many2one(
        'account.account', string='PF Forfeiture Account',
        help='Credited with the employer share a leaving member does not '
             'receive under the settlement scheme.')
    pf_journal_id = fields.Many2one(
        'account.journal', string='PF Payment Journal',
        domain="[('type', 'in', ('bank', 'cash'))]",
        help='Bank or cash journal PF withdrawals, loans and settlements are '
             'paid from.')
