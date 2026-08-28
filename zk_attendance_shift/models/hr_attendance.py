# -*- coding: utf-8 -*-
from datetime import datetime, time, timedelta
import pytz
from odoo import api, fields, models

_LOCAL_TZ = pytz.timezone('Asia/Dhaka')


def _float_to_time(hour_float):
    hour = int(hour_float)
    minute = int(round((hour_float - hour) * 60))
    if minute == 60:
        hour += 1
        minute = 0
    return time(hour % 24, minute)


class HrAttendance(models.Model):
    _inherit = 'hr.attendance'

    shift_id = fields.Many2one('hr.shift.template', string='Shift')
    shift_work_date = fields.Date(index=True)
    shift_window_sequence = fields.Integer(default=1)

    source = fields.Selection([
        ('manual', 'Manual'),
        ('biometric', 'Biometric'),
    ], default='manual')

    is_incomplete = fields.Boolean(default=False)
    is_auto_closed = fields.Boolean(default=False)
    is_exception = fields.Boolean(default=False)
    exception_note = fields.Char()
    is_holiday_work = fields.Boolean(
        default=False,
        string='Holiday Work',
        help='Employee was present on a public holiday',
    )
    is_checkin_assumed = fields.Boolean(
        default=False,
        string='Check-in Assumed',
        help='Check-in time was assumed at shift start (only checkout punch received). '
             'Actual arrival time is unknown — late status cannot be determined.',
    )

    raw_punch_ids = fields.One2many('zk.raw.punch', 'hr_attendance_id', string='Raw Punches')

    is_late = fields.Boolean(compute='_compute_late_early', store=True, string='Late Coming')
    late_minutes = fields.Integer(compute='_compute_late_early', store=True, string='Minutes Late')
    is_early_out = fields.Boolean(compute='_compute_late_early', store=True, string='Early Out')
    early_out_minutes = fields.Integer(compute='_compute_late_early', store=True, string='Minutes Early Out')

    @api.depends('check_in', 'check_out', 'shift_id', 'shift_work_date',
                 'shift_window_sequence', 'is_checkin_assumed', 'is_auto_closed')
    def _compute_late_early(self):
        for rec in self:
            rec.is_late = False
            rec.late_minutes = 0
            rec.is_early_out = False
            rec.early_out_minutes = 0

            if not rec.shift_id or not rec.shift_work_date:
                continue

            shift = rec.shift_id
            work_date = rec.shift_work_date

            # For split-shift window 2, use the second period's start/end hours.
            is_window2 = shift.split_shift and rec.shift_window_sequence == 2
            start_hour = shift.second_start_hour if is_window2 else shift.start_hour
            end_hour = shift.second_end_hour if is_window2 else shift.end_hour
            ref_start_hour = start_hour  # used for overnight reference

            # Skip late check when check-in time was assumed (employee only punched out).
            if rec.check_in and shift.late_coming_minutes and not rec.is_checkin_assumed:
                check_in_local = _LOCAL_TZ.normalize(
                    pytz.UTC.localize(rec.check_in).astimezone(_LOCAL_TZ)
                ).replace(tzinfo=None)
                shift_start_local = datetime.combine(work_date, _float_to_time(start_hour))
                grace_end = shift_start_local + timedelta(minutes=shift.late_coming_minutes)
                if check_in_local > grace_end:
                    rec.is_late = True
                    rec.late_minutes = int((check_in_local - shift_start_local).total_seconds() / 60)

            # Skip early-out check when checkout was auto-generated (not an actual punch).
            if rec.check_out and shift.early_out_minutes and not rec.is_auto_closed:
                check_out_local = _LOCAL_TZ.normalize(
                    pytz.UTC.localize(rec.check_out).astimezone(_LOCAL_TZ)
                ).replace(tzinfo=None)
                shift_end_local = datetime.combine(work_date, _float_to_time(end_hour))
                if shift.is_overnight and shift_end_local <= datetime.combine(work_date, _float_to_time(ref_start_hour)):
                    shift_end_local += timedelta(days=1)
                grace_start = shift_end_local - timedelta(minutes=shift.early_out_minutes)
                if check_out_local < grace_start:
                    rec.is_early_out = True
                    rec.early_out_minutes = int((shift_end_local - check_out_local).total_seconds() / 60)

    @api.model
    def cron_auto_close_incomplete_attendance(self):
        processor = self.env['zk.attendance.processor']
        now_dt = fields.Datetime.to_datetime(fields.Datetime.now())

        incomplete = self.search([
            ('source', '=', 'biometric'),
            ('check_out', '=', False),
            ('shift_id', '!=', False),
            ('shift_work_date', '!=', False),
        ])

        for att in incomplete:
            windows = processor._get_shift_windows(att.shift_id, att.shift_work_date)
            window = next((w for w in windows if w['sequence'] == att.shift_window_sequence), None)
            if window and now_dt >= window['window_end']:
                processor._auto_close_attendance(att, att.shift_id, window)

        return True
