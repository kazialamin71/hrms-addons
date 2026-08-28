# -*- coding: utf-8 -*-
from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    device_id_num = fields.Char(
        string='Biometric Device ID',
        index=True,
        help='Biometric device user ID',
    )
    default_shift_id = fields.Many2one(
        'hr.shift.template',
        string='Default Shift',
        help='Shift used when no explicit shift assignment exists for a date.',
    )
