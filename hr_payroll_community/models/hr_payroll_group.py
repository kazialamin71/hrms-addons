# -*- coding: utf-8 -*-
from odoo import fields, models


class HrPayrollGroup(models.Model):
    """Group of employees paid together in one payslip batch, e.g. the
    General Hospital and the Diagnostic salary batches."""
    _name = 'hr.payroll.group'
    _description = 'Payroll Group'
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    code = fields.Char(help="Short identifier of the group, e.g. GEN, DIAG.")
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', string='Company',
                                 default=lambda self: self.env.company)
    employee_ids = fields.One2many('hr.employee', 'payroll_group_id',
                                   string='Employees')
    employee_count = fields.Integer(compute='_compute_employee_count',
                                    string='Employees')
    note = fields.Text(string='Description')

    _code_company_uniq = models.Constraint(
        'unique(code, company_id)',
        'The payroll group code must be unique per company.')

    def _compute_employee_count(self):
        counts = dict(self.env['hr.employee']._read_group(
            [('payroll_group_id', 'in', self.ids)],
            ['payroll_group_id'], ['__count']))
        for group in self:
            group.employee_count = counts.get(group, 0)
