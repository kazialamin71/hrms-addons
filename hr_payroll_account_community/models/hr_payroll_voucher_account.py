# -*- coding: utf-8 -*-
from odoo import api, fields, models


class HrPayrollVoucherAccount(models.Model):
    """Account each Salary Sheet column is posted to in the batch salary
    voucher, e.g. Basic/H-Rent/Medical -> 210100 Salaries & Allowances Exp.,
    P. Fund (9) -> 21013 Company PF Contribution Exp., CPF (11) -> 112431
    Provident Fund (CPF)."""
    _name = 'hr.payroll.voucher.account'
    _description = 'Salary Voucher Account'
    _order = 'sequence, id'

    # Columns that are debited (earnings / employer cost); the rest of the
    # mapped columns are deductions and are credited.
    DEBIT_COLUMNS = ('basic', 'house_rent', 'medical', 'arrear', 'interim',
                     'others', 'pf_employer', 'gins_employer')

    sequence = fields.Integer(default=10)
    sheet_column = fields.Selection(
        selection='_selection_sheet_column', string='Salary Sheet Column',
        required=True)
    side = fields.Selection(
        [('debit', 'Debit'), ('credit', 'Credit')],
        compute='_compute_side', string='Posted As')
    account_id = fields.Many2one(
        'account.account', string='Account', required=True,
        domain="[('active', '=', True)]")
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)

    _column_company_uniq = models.Constraint(
        'unique(sheet_column, company_id)',
        'Each salary sheet column can have only one account per company.')

    @api.model
    def _selection_sheet_column(self):
        selection = self.env['hr.salary.rule']._fields[
            'sheet_column']._description_selection(self.env)
        return [(key, label) for key, label in selection
                if key not in ('net', 'none')]

    @api.depends('sheet_column')
    def _compute_side(self):
        for rec in self:
            rec.side = ('debit' if rec.sheet_column in self.DEBIT_COLUMNS
                        else 'credit')
