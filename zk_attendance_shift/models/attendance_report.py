# -*- coding: utf-8 -*-
from odoo import fields, models


class ZkAttendanceReportLine(models.Model):
    _name = 'zk.attendance.report.line'
    _description = 'Attendance Report Line'
    _order = 'work_date desc, employee_id'

    employee_id = fields.Many2one('hr.employee', required=True, ondelete='cascade', index=True)
    department_id = fields.Many2one(
        'hr.department',
        related='employee_id.department_id',
        store=True,
        readonly=True,
    )
    work_date = fields.Date(required=True, index=True)
    shift_id = fields.Many2one('hr.shift.template', readonly=True)

    status = fields.Selection([
        ('present', 'Present'),
        ('absent', 'Absent'),
        ('on_leave', 'On Leave'),
        ('day_off', 'Day Off'),
        ('weekend', 'Weekend'),
        ('public_holiday', 'Public Holiday'),
        ('holiday_work', 'Holiday Work'),
        ('offday_work', 'Off-Day Duty'),
    ], required=True, default='absent')

    attendance_id = fields.Many2one('hr.attendance', ondelete='set null', readonly=True)
    check_in = fields.Datetime(readonly=True)
    check_out = fields.Datetime(readonly=True)
    worked_hours = fields.Float(readonly=True)

    is_checkin_assumed = fields.Boolean(
        string='Check-in Unknown',
        help='Check-in was assumed at shift start because the employee only punched out. '
             'Late status cannot be determined for this record.',
    )
    is_late = fields.Boolean(string='Late Coming')
    late_minutes = fields.Integer(string='Minutes Late')
    is_early_out = fields.Boolean(string='Early Out')
    early_out_minutes = fields.Integer(string='Minutes Early Out')

    leave_type = fields.Char(readonly=True)
    scheduled_hours = fields.Float(readonly=True)
    ot_hours = fields.Float(string='OT Hours', readonly=True)
    is_offday_duty = fields.Boolean(string='Off-Day Duty', readonly=True)
    notes = fields.Char()
    generated_at = fields.Datetime(readonly=True)
