# -*- coding: utf-8 -*-
from odoo import fields, models


class PfMember(models.Model):
    _inherit = 'pf.member'

    employee_id = fields.Many2one(
        'hr.employee', string='Employee', index=True, tracking=True,
        help='Payroll posts this employee\'s PF contribution and loan '
             'installments to this member.')

    _employee_uniq = models.Constraint(
        'unique(employee_id)',
        'An employee can be linked to only one PF member.')
