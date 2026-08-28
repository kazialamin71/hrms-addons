# -*- coding: utf-8 -*-
from datetime import timedelta
from odoo import api, fields, models
from odoo.exceptions import ValidationError


def _get_scheduled_hours(shift):
    """Return total scheduled work hours for a shift (handles split and overnight)."""
    if not shift:
        return 0.0
    start, end = shift.start_hour, shift.end_hour
    dur = end - start
    if shift.is_overnight and dur <= 0:
        dur += 24.0
    dur = max(0.0, dur)
    if shift.split_shift:
        s2, e2 = shift.second_start_hour, shift.second_end_hour
        d2 = e2 - s2
        if shift.is_overnight and d2 <= 0:
            d2 += 24.0
        dur += max(0.0, d2)
    return dur


class ZkAttendanceReportWizard(models.TransientModel):
    _name = 'zk.attendance.report.wizard'
    _description = 'Attendance Report Wizard'

    date_from = fields.Date(required=True, default=fields.Date.today)
    date_to = fields.Date(required=True, default=fields.Date.today)
    employee_ids = fields.Many2many('hr.employee', string='Employees (leave empty for all)')
    department_id = fields.Many2one('hr.department', string='Department (optional)')

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for rec in self:
            if rec.date_to < rec.date_from:
                raise ValidationError('End date must be after start date.')
            if (rec.date_to - rec.date_from).days > 366:
                raise ValidationError('Date range cannot exceed one year.')

    def action_generate_report(self):
        self.ensure_one()
        ReportLine = self.env['zk.attendance.report.line']

        date_from = self.date_from
        date_to = self.date_to

        # Resolve employees
        if self.employee_ids:
            employees = self.employee_ids
        elif self.department_id:
            employees = self.env['hr.employee'].search([
                ('department_id', '=', self.department_id.id),
                ('active', '=', True),
            ])
        else:
            employees = self.env['hr.employee'].search([('active', '=', True)])

        if not employees:
            raise ValidationError('No employees found for the selected criteria.')

        employee_ids = employees.ids
        company_id = self.env.company.id

        # Batch-fetch shift assignments
        assignments = self.env['hr.employee.shift.assignment'].search([
            ('employee_id', 'in', employee_ids),
            ('date_from', '<=', date_to),
            ('date_to', '>=', date_from),
        ])
        assign_by_emp = {}
        for a in assignments:
            assign_by_emp.setdefault(a.employee_id.id, []).append(a)

        # Batch-fetch approved leaves
        leaves = self.env['hr.leave'].search([
            ('employee_id', 'in', employee_ids),
            ('request_date_from', '<=', date_to),
            ('request_date_to', '>=', date_from),
            ('state', '=', 'validate'),
        ])
        leaves_by_emp = {}
        for lv in leaves:
            leaves_by_emp.setdefault(lv.employee_id.id, []).append(lv)

        # Batch-fetch public holidays
        holidays = self.env['hr.leave.mandatory.day'].search([
            ('start_date', '<=', date_to),
            ('end_date', '>=', date_from),
            ('company_id', '=', company_id),
        ])
        holiday_dates = set()
        for h in holidays:
            cur = h.start_date
            while cur <= h.end_date:
                holiday_dates.add(cur)
                cur += timedelta(days=1)

        # Batch-fetch approved roster exceptions
        exceptions = self.env['zk.roster.exception'].search([
            ('employee_id', 'in', employee_ids),
            ('date', '>=', date_from),
            ('date', '<=', date_to),
            ('state', '=', 'approved'),
        ])
        exception_by_emp_date = {(e.employee_id.id, e.date): e for e in exceptions}

        # Batch-fetch specific weekend days
        specific_weekends = self.env['zk.weekend.day'].search([
            ('date', '>=', date_from),
            ('date', '<=', date_to),
            ('company_id', '=', company_id),
        ])
        specific_weekend_dates = {w.date for w in specific_weekends}

        # Batch-fetch attendance records
        attendances = self.env['hr.attendance'].search([
            ('employee_id', 'in', employee_ids),
            ('shift_work_date', '>=', date_from),
            ('shift_work_date', '<=', date_to),
        ])
        att_by_emp_date = {}       # earliest check-in (for late-coming, check_in display)
        att_last_by_emp_date = {}  # latest check-out (for early-out display, split shifts)
        att_hours_by_emp_date = {}
        for att in attendances:
            key = (att.employee_id.id, att.shift_work_date)
            # Keep earliest check-in for late-coming and check-in display
            existing = att_by_emp_date.get(key)
            if not existing or (att.check_in and (not existing.check_in or att.check_in < existing.check_in)):
                att_by_emp_date[key] = att
            # Keep latest check-out for early-out display (window 2 in split shifts)
            existing_last = att_last_by_emp_date.get(key)
            if not existing_last or (att.check_out and (not existing_last.check_out or att.check_out > existing_last.check_out)):
                att_last_by_emp_date[key] = att
            att_hours_by_emp_date[key] = att_hours_by_emp_date.get(key, 0.0) + (att.worked_hours or 0.0)

        # Clear old lines for this date range
        ReportLine.search([
            ('work_date', '>=', date_from),
            ('work_date', '<=', date_to),
            ('employee_id', 'in', employee_ids),
        ]).unlink()

        now = fields.Datetime.now()
        lines = []
        current_date = date_from
        while current_date <= date_to:
            for emp in employees:
                emp_assigns = assign_by_emp.get(emp.id, [])
                assignment = next(
                    (a for a in emp_assigns if a.date_from <= current_date <= a.date_to),
                    None,
                )

                att = att_by_emp_date.get((emp.id, current_date))
                att_last = att_last_by_emp_date.get((emp.id, current_date))

                emp_leaves = leaves_by_emp.get(emp.id, [])
                leave = next(
                    (lv for lv in emp_leaves
                     if lv.request_date_from <= current_date <= lv.request_date_to),
                    None,
                )

                exception = exception_by_emp_date.get((emp.id, current_date))

                # Skip employees with no assignment, no attendance, no leave, and no exception on this day
                if not assignment and not att and not leave and not exception:
                    continue

                if exception:
                    shift_override = exception.override_shift_id
                    is_roster_day_off = exception.is_day_off
                    is_offday_duty = exception.is_offday_duty
                    is_weekend = False
                else:
                    shift_override = False
                    is_roster_day_off = False
                    is_weekend = (assignment.is_weekend(current_date) if assignment else False)
                    is_offday_duty = False

                # Only apply the company-wide specific weekend check when the exception
                # does not explicitly mark this as off-day duty (working on a rest day).
                if not is_offday_duty and not is_roster_day_off:
                    is_weekend = is_weekend or current_date in specific_weekend_dates

                is_holiday = current_date in holiday_dates

                # Determine status (priority order matters)
                if is_offday_duty and att:
                    status = 'offday_work'
                elif is_roster_day_off:
                    status = 'day_off'
                elif is_weekend:
                    status = 'weekend'
                elif is_holiday and att:
                    status = 'holiday_work'
                elif is_holiday:
                    status = 'public_holiday'
                elif leave:
                    status = 'on_leave'
                elif att:
                    status = 'present'
                else:
                    status = 'absent'

                # Resolve shift for display and OT calculation
                if exception:
                    shift_for_date = shift_override
                elif assignment:
                    shift_for_date = assignment.get_shift_for_date(current_date)
                else:
                    shift_for_date = False

                # Compute scheduled hours and OT
                scheduled = _get_scheduled_hours(shift_for_date)
                total_worked = att_hours_by_emp_date.get((emp.id, current_date), 0.0)
                ot_hours = 0.0

                if att and status in ('present', 'offday_work', 'holiday_work'):
                    max_ot = shift_for_date.max_ot_hours if shift_for_date else 6.0
                    if status in ('offday_work', 'holiday_work'):
                        # Full worked hours count as OT (no minimum threshold)
                        ot_hours = min(total_worked, max_ot)
                    else:
                        # Regular OT: worked beyond scheduled, subject to threshold
                        min_ot_min = shift_for_date.min_ot_minutes if shift_for_date else 50
                        raw_ot = max(0.0, total_worked - scheduled)
                        if raw_ot * 60.0 >= min_ot_min:
                            ot_hours = min(raw_ot, max_ot)

                notes = False
                if att and att.is_checkin_assumed:
                    notes = 'Check-in time unknown (only checkout punch received). Late status cannot be determined.'

                # For split shifts: late-coming comes from the first attendance (earliest check-in),
                # early-out comes from the last attendance (latest check-out = final window).
                late_att = att
                early_att = att_last if att_last else att

                lines.append({
                    'employee_id': emp.id,
                    'work_date': current_date,
                    'shift_id': shift_for_date.id if shift_for_date else False,
                    'status': status,
                    'attendance_id': att.id if att else False,
                    'check_in': att.check_in if att else False,
                    'check_out': att_last.check_out if att_last else False,
                    'worked_hours': total_worked,
                    'scheduled_hours': scheduled,
                    'ot_hours': ot_hours,
                    'is_offday_duty': is_offday_duty,
                    'is_checkin_assumed': att.is_checkin_assumed if att else False,
                    'is_late': late_att.is_late if late_att else False,
                    'late_minutes': late_att.late_minutes if late_att else 0,
                    'is_early_out': early_att.is_early_out if early_att else False,
                    'early_out_minutes': early_att.early_out_minutes if early_att else 0,
                    'leave_type': leave.holiday_status_id.name if leave else False,
                    'notes': notes,
                    'generated_at': now,
                })

            current_date += timedelta(days=1)

        ReportLine.create(lines)

        return {
            'type': 'ir.actions.act_window',
            'name': 'Attendance Report',
            'res_model': 'zk.attendance.report.line',
            'view_mode': 'list,form',
            'domain': [
                ('work_date', '>=', date_from),
                ('work_date', '<=', date_to),
                ('employee_id', 'in', employee_ids),
            ],
            'context': {
                'search_default_group_by_date': 1,
            },
        }
