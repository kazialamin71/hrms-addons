# -*- coding: utf-8 -*-
import calendar as cal_module
import pytz
from odoo import api, fields, models
from odoo.exceptions import ValidationError

_LOCAL_TZ = pytz.timezone('Asia/Dhaka')


class ZkOtReportWizard(models.TransientModel):
    _name = 'zk.ot.report.wizard'
    _description = 'OT Report Wizard'

    employee_id = fields.Many2one('hr.employee', required=True, string='Employee')
    date_from = fields.Date(required=True, default=fields.Date.today)
    date_to = fields.Date(required=True, default=fields.Date.today)

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for rec in self:
            if rec.date_to < rec.date_from:
                raise ValidationError('End date must be after start date.')
            if (rec.date_to - rec.date_from).days > 366:
                raise ValidationError('Date range cannot exceed one year.')

    # -------------------------------------------------------------------------
    # Formatting helpers
    # -------------------------------------------------------------------------

    def _fmt_time(self, dt_utc):
        """UTC datetime → local HH:MM string, empty string if falsy."""
        if not dt_utc:
            return ''
        local_dt = pytz.UTC.localize(dt_utc).astimezone(_LOCAL_TZ)
        return local_dt.strftime('%H:%M')

    def _fmt_hours(self, hours):
        """Float hours → H:MM string."""
        if not hours:
            return '0:00'
        h = int(hours)
        m = int(round((hours - h) * 60))
        if m == 60:
            h += 1
            m = 0
        return f'{h}:{m:02d}'

    # -------------------------------------------------------------------------
    # Report data builder
    # -------------------------------------------------------------------------

    def _get_report_data(self):
        """Build and return all data needed by the QWeb template."""
        self.ensure_one()
        lines = self.env['zk.attendance.report.line'].search([
            ('employee_id', '=', self.employee_id.id),
            ('work_date', '>=', self.date_from),
            ('work_date', '<=', self.date_to),
        ], order='work_date asc')

        regular_lines = []
        offday_lines = []
        holiday_lines = []

        for line in lines:
            day_name = cal_module.day_name[line.work_date.weekday()][:3]
            row = {
                'work_date': line.work_date.strftime('%d %b %Y'),
                'day_name': day_name,
                'shift_name': line.shift_id.name if line.shift_id else '-',
                'check_in': self._fmt_time(line.check_in),
                'check_out': self._fmt_time(line.check_out),
                'scheduled_hours': self._fmt_hours(line.scheduled_hours),
                'worked_hours': self._fmt_hours(line.worked_hours),
                'ot_hours': self._fmt_hours(line.ot_hours),
                'ot_hours_raw': line.ot_hours,
                'worked_hours_raw': line.worked_hours,
                'status': line.status,
            }

            if line.status == 'offday_work':
                offday_lines.append(row)
            elif line.status == 'holiday_work':
                holiday_lines.append(row)
            elif line.status == 'present' and line.ot_hours > 0:
                regular_lines.append(row)

        total_regular_hours = sum(r['ot_hours_raw'] for r in regular_lines)
        total_offday_hours = sum(r['worked_hours_raw'] for r in offday_lines)
        total_holiday_hours = sum(r['worked_hours_raw'] for r in holiday_lines)

        return {
            'employee': self.employee_id,
            'department': self.employee_id.department_id.name or '',
            'date_from': self.date_from.strftime('%d %b %Y'),
            'date_to': self.date_to.strftime('%d %b %Y'),
            'regular_lines': regular_lines,
            'offday_lines': offday_lines,
            'holiday_lines': holiday_lines,
            'total_regular_days': len(regular_lines),
            'total_regular_hours': self._fmt_hours(total_regular_hours),
            'total_offday_days': len(offday_lines),
            'total_offday_hours': self._fmt_hours(total_offday_hours),
            'total_holiday_days': len(holiday_lines),
            'total_holiday_hours': self._fmt_hours(total_holiday_hours),
            'has_regular': bool(regular_lines),
            'has_offday': bool(offday_lines),
            'has_holiday': bool(holiday_lines),
        }

    # -------------------------------------------------------------------------
    # Action
    # -------------------------------------------------------------------------

    def action_print_report(self):
        self.ensure_one()
        return self.env.ref('zk_attendance_shift.action_report_zk_ot').report_action(self)
