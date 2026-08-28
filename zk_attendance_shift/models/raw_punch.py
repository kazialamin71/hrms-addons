# -*- coding: utf-8 -*-
from odoo import fields, models, api
from odoo.exceptions import ValidationError


class ZkRawPunch(models.Model):
    _name = 'zk.raw.punch'
    _description = 'Raw Biometric Punch'
    _order = 'punch_time desc'

    employee_id = fields.Many2one('hr.employee', required=True, ondelete='cascade')
    device_id_num = fields.Char(required=True, index=True)
    device_id = fields.Many2one('zk.biometric.device', required=True, ondelete='cascade')

    punch_time = fields.Datetime(required=True, index=True)
    work_date = fields.Date(index=True)

    device_punch_code = fields.Char(string='Device Punch Code')
    attendance_type = fields.Char(string='Attendance Type')

    state = fields.Selection([
        ('new', 'New'),
        ('processed', 'Processed'),
        ('ignored', 'Ignored'),
        ('error', 'Error'),
    ], default='new', index=True)

    processing_note = fields.Char()
    hr_attendance_id = fields.Many2one('hr.attendance', readonly=True)

    is_duplicate = fields.Boolean(default=False)
    company_id = fields.Many2one(
        'res.company',
        related='employee_id.company_id',
        store=True,
        readonly=True
    )

    _sql_constraints = [
        (
            'unique_punch_per_employee_device_time',
            'unique(employee_id, device_id_num, punch_time)',
            'This raw punch already exists.'
        )
    ]

    @api.constrains('punch_time')
    def _check_punch_time(self):
        for rec in self:
            if not rec.punch_time:
                raise ValidationError("Punch time is required.")