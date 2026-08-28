# -*- coding: utf-8 -*-
from datetime import datetime, time, timedelta
import pytz

from odoo import api, fields, models


class AttendanceProcessor(models.AbstractModel):
    _name = 'zk.attendance.processor'
    _description = 'Attendance Processor'

    # -------------------------------------------------------------------------
    # BASIC HELPERS
    # -------------------------------------------------------------------------

    def _get_local_tz(self):
        # Keep consistent with biometric_device.py
        return pytz.timezone('Asia/Dhaka')

    def _local_naive_to_utc_naive(self, dt_value):
        """
        Convert local naive datetime -> UTC naive datetime
        """
        if not dt_value:
            return dt_value
        local_dt = self._get_local_tz().localize(dt_value, is_dst=None)
        return local_dt.astimezone(pytz.UTC).replace(tzinfo=None)

    def _utc_naive_to_local_naive(self, dt_value):
        """
        Convert UTC naive datetime -> local naive datetime
        """
        if not dt_value:
            return dt_value
        utc_dt = pytz.UTC.localize(dt_value)
        return utc_dt.astimezone(self._get_local_tz()).replace(tzinfo=None)

    def _float_to_time(self, hour_float):
        hour = int(hour_float)
        minute = int(round((hour_float - hour) * 60))
        if minute == 60:
            hour += 1
            minute = 0
        return time(hour % 24, minute)

    def _combine_date_time(self, dt_date, hour_float):
        return datetime.combine(dt_date, self._float_to_time(hour_float))

    def _is_public_holiday(self, work_date, company_id):
        return bool(self.env['hr.leave.mandatory.day'].search([
            ('start_date', '<=', work_date),
            ('end_date', '>=', work_date),
            ('company_id', '=', company_id),
        ], limit=1))

    def _is_specific_weekend(self, work_date, company_id):
        """Check if work_date is explicitly marked as a weekend in zk.weekend.day."""
        return bool(self.env['zk.weekend.day'].search([
            ('date', '=', work_date),
            ('company_id', '=', company_id),
        ], limit=1))

    def _get_employee_leave_on_date(self, employee, work_date):
        return self.env['hr.leave'].search([
            ('employee_id', '=', employee.id),
            ('request_date_from', '<=', work_date),
            ('request_date_to', '>=', work_date),
            ('state', '=', 'validate'),
        ], limit=1)

    def _get_shift_for_employee_date(self, employee, work_date):
        # Approved roster exceptions take priority over the regular assignment
        exception = self.env['zk.roster.exception'].search([
            ('employee_id', '=', employee.id),
            ('date', '=', work_date),
            ('state', '=', 'approved'),
        ], limit=1)
        if exception:
            shift = exception.override_shift_id
            # An explicit OFF shift template also means no work expected
            if shift and shift.is_off_shift:
                return False
            return shift  # False (empty) = day off override

        assignment = self.env['hr.employee.shift.assignment'].search([
            ('employee_id', '=', employee.id),
            ('date_from', '<=', work_date),
            ('date_to', '>=', work_date),
        ], limit=1)
        if assignment:
            return assignment.get_shift_for_date(work_date)
        return employee.default_shift_id

    def _get_shift_windows(self, shift, work_date):
        """
        Build shift windows in local time first, then convert to UTC naive
        because raw punches are stored in UTC naive.
        """
        windows = []

        first_start_local = self._combine_date_time(work_date, shift.start_hour)
        first_end_local = self._combine_date_time(work_date, shift.end_hour)

        if shift.is_overnight and first_end_local <= first_start_local:
            first_end_local += timedelta(days=1)

        first_window_start_local = first_start_local - timedelta(minutes=shift.early_checkin_minutes)
        first_window_end_local = first_end_local + timedelta(minutes=shift.late_checkout_minutes)

        windows.append({
            'sequence': 1,
            'work_date': work_date,

            'shift_start_local': first_start_local,
            'shift_end_local': first_end_local,
            'window_start_local': first_window_start_local,
            'window_end_local': first_window_end_local,

            'shift_start': self._local_naive_to_utc_naive(first_start_local),
            'shift_end': self._local_naive_to_utc_naive(first_end_local),
            'window_start': self._local_naive_to_utc_naive(first_window_start_local),
            'window_end': self._local_naive_to_utc_naive(first_window_end_local),
        })

        if shift.split_shift:
            second_start_local = self._combine_date_time(work_date, shift.second_start_hour)
            second_end_local = self._combine_date_time(work_date, shift.second_end_hour)

            if shift.is_overnight and second_end_local <= second_start_local:
                second_end_local += timedelta(days=1)

            second_window_start_local = second_start_local - timedelta(minutes=shift.early_checkin_minutes)
            second_window_end_local = second_end_local + timedelta(minutes=shift.late_checkout_minutes)

            # Prevent window overlap: for split shifts the boundary between the two
            # windows is the split point itself (second_start == first_end typically).
            # Cap window 1's end and window 2's start at the midpoint so punches
            # near the boundary are unambiguously assigned to one window.
            boundary = second_start_local
            if first_window_end_local > boundary:
                first_window_end_local = boundary
                windows[0]['window_end_local'] = first_window_end_local
                windows[0]['window_end'] = self._local_naive_to_utc_naive(first_window_end_local)
            if second_window_start_local < boundary:
                second_window_start_local = boundary

            windows.append({
                'sequence': 2,
                'work_date': work_date,

                'shift_start_local': second_start_local,
                'shift_end_local': second_end_local,
                'window_start_local': second_window_start_local,
                'window_end_local': second_window_end_local,

                'shift_start': self._local_naive_to_utc_naive(second_start_local),
                'shift_end': self._local_naive_to_utc_naive(second_end_local),
                'window_start': self._local_naive_to_utc_naive(second_window_start_local),
                'window_end': self._local_naive_to_utc_naive(second_window_end_local),
            })

        return windows

    # -------------------------------------------------------------------------
    # WINDOW MATCHING
    # -------------------------------------------------------------------------

    def _get_candidate_windows_for_punch(self, employee, punch_dt):
        """
        A punch can belong to:
        - today's assigned shift (based on LOCAL date)
        - previous day's overnight shift (based on LOCAL date)
        """
        punch_local_dt = self._utc_naive_to_local_naive(punch_dt)

        candidate_dates = [
            punch_local_dt.date(),
            (punch_local_dt - timedelta(days=1)).date(),
        ]

        candidates = []
        for work_date in candidate_dates:
            shift = self._get_shift_for_employee_date(employee, work_date)
            if not shift:
                continue

            for window in self._get_shift_windows(shift, work_date):
                if window['window_start'] <= punch_dt <= window['window_end']:
                    candidates.append({
                        'shift': shift,
                        'window': window,
                    })

        candidates.sort(key=lambda x: x['window']['window_start'])
        return candidates

    def _find_window_for_punch(self, employee, punch_dt):
        candidates = self._get_candidate_windows_for_punch(employee, punch_dt)
        return candidates[0] if candidates else False

    def _get_open_attendance(self, employee, shift, window):
        return self.env['hr.attendance'].search([
            ('employee_id', '=', employee.id),
            ('source', '=', 'biometric'),
            ('shift_id', '=', shift.id),
            ('shift_work_date', '=', window['work_date']),
            ('shift_window_sequence', '=', window['sequence']),
            ('check_out', '=', False),
        ], order='check_in desc', limit=1)

    def _get_auto_closed_attendance(self, employee, shift, window):
        return self.env['hr.attendance'].search([
            ('employee_id', '=', employee.id),
            ('source', '=', 'biometric'),
            ('shift_id', '=', shift.id),
            ('shift_work_date', '=', window['work_date']),
            ('shift_window_sequence', '=', window['sequence']),
            ('is_auto_closed', '=', True),
            ('check_out', '!=', False),
        ], order='check_in desc', limit=1)

    def _get_new_punches_for_window(self, employee, window):
        return self.env['zk.raw.punch'].search([
            ('employee_id', '=', employee.id),
            ('state', '=', 'new'),
            ('punch_time', '>=', fields.Datetime.to_string(window['window_start'])),
            ('punch_time', '<=', fields.Datetime.to_string(window['window_end'])),
        ], order='punch_time asc')

    def _mark_punches_processed(self, punches, attendance, note):
        if punches:
            punches.write({
                'state': 'processed',
                'hr_attendance_id': attendance.id,
                'processing_note': note,
            })

    def _mark_punches_error(self, punches, note):
        if punches:
            punches.write({
                'state': 'error',
                'processing_note': note,
            })

    def _validate_checkout(self, shift, check_in_dt, check_out_dt):
        if check_out_dt < check_in_dt:
            return False, 'Checkout earlier than check-in'

        worked_hours = (check_out_dt - check_in_dt).total_seconds() / 3600.0
        if worked_hours > shift.max_work_hours:
            return False, 'Exceeded maximum work hours'

        return True, False

    def _is_checkout_side_single_punch(self, punch_dt, window):
        return punch_dt >= window['shift_end']

    # -------------------------------------------------------------------------
    # ATTENDANCE CREATE / UPDATE
    # -------------------------------------------------------------------------

    def _create_open_attendance(self, employee, shift, window, punch):
        is_holiday = self._is_public_holiday(window['work_date'], employee.company_id.id)
        attendance = self.env['hr.attendance'].create({
            'employee_id': employee.id,
            'check_in': punch.punch_time,
            'check_out': False,
            'shift_id': shift.id,
            'shift_work_date': window['work_date'],
            'shift_window_sequence': window['sequence'],
            'source': 'biometric',
            'is_incomplete': True,
            'is_auto_closed': False,
            'is_exception': False,
            'is_holiday_work': is_holiday,
            'exception_note': 'Open attendance created from first punch',
        })

        punch.write({
            'state': 'processed',
            'hr_attendance_id': attendance.id,
            'processing_note': 'Used as check-in',
        })
        return attendance

    def _create_checkout_side_single_punch_attendance(self, employee, shift, window, punch):
        """
        Single punch in checkout side:
        assume check-in at shift start and use actual punch as checkout.
        """
        check_in_dt = window['shift_start']
        check_out_dt = fields.Datetime.to_datetime(punch.punch_time)

        valid, error_note = self._validate_checkout(shift, check_in_dt, check_out_dt)
        if not valid:
            punch.write({
                'state': 'error',
                'processing_note': error_note,
            })
            return False

        is_holiday = self._is_public_holiday(window['work_date'], employee.company_id.id)

        # Check first for an existing closed attendance for this exact window.
        # This catches the case where a prior cron run already processed a checkout-side
        # punch for this window (creating assumed-checkin + real checkout), and now a
        # duplicate or second punch for the same window has arrived.  The generic
        # last_before_checkout / last_before_checkin logic below misses this because
        # when check_in_dt == existing.check_in both queries return the same record
        # and conflicting is set to None, causing Odoo's _check_validity to raise.
        existing_window_attendance = self.env['hr.attendance'].search([
            ('employee_id', '=', employee.id),
            ('shift_id', '=', shift.id),
            ('shift_work_date', '=', window['work_date']),
            ('shift_window_sequence', '=', window['sequence']),
            ('check_out', '!=', False),
        ], limit=1)

        if existing_window_attendance:
            existing_checkout_dt = fields.Datetime.to_datetime(existing_window_attendance.check_out)
            if check_out_dt > existing_checkout_dt:
                existing_window_attendance.write({
                    'check_out': punch.punch_time,
                    'is_auto_closed': False,
                    'is_exception': True,
                    'exception_note': 'Check-out updated from late-downloaded punch; window already had a processed attendance record',
                })
            punch.write({
                'state': 'processed',
                'hr_attendance_id': existing_window_attendance.id,
                'processing_note': 'Duplicate/late checkout punch; linked to existing closed attendance for this window',
            })
            return existing_window_attendance

        # Pre-empt Odoo's _check_validity overlap logic.
        # Odoo raises if any attendance has check_in strictly between our proposed
        # check_in and check_out (i.e. last-before-checkout != last-before-checkin).
        # This happens when a prior cron run already created+auto-closed an employee's
        # attendance for this shift (e.g. server was down, so the real checkout
        # arrived late). In that case we extend that record to the real punch time
        # instead of trying to create a new, overlapping record.
        last_before_checkout = self.env['hr.attendance'].search([
            ('employee_id', '=', employee.id),
            ('check_in', '<', check_out_dt),
        ], order='check_in desc', limit=1)

        last_before_checkin = self.env['hr.attendance'].search([
            ('employee_id', '=', employee.id),
            ('check_in', '<=', check_in_dt),
        ], order='check_in desc', limit=1)

        conflicting = (
            last_before_checkout
            if last_before_checkout and last_before_checkout != last_before_checkin
            else None
        )

        # Also catch the case where last_before_checkin is an open attendance
        # (employee still checked in from a previous shift that was never closed).
        # Without this, Odoo's _check_validity would reject the create.
        if not conflicting and last_before_checkin and not last_before_checkin.check_out:
            conflicting = last_before_checkin

        if conflicting:
            if not conflicting.check_out:
                # Open attendance — close it with the real punch time
                conflicting.write({
                    'check_out': punch.punch_time,
                    'shift_id': conflicting.shift_id.id or shift.id,
                    'shift_work_date': conflicting.shift_work_date or window['work_date'],
                    'shift_window_sequence': conflicting.shift_window_sequence or window['sequence'],
                    'is_incomplete': False,
                    'is_exception': True,
                    'is_holiday_work': is_holiday,
                    'exception_note': 'Closed by late-downloaded checkout punch; check-in was already recorded before server downtime',
                })
            else:
                # Closed attendance (auto-closed) — extend check_out to the real
                # punch time if the punch is later than the current check_out
                existing_checkout_dt = fields.Datetime.to_datetime(conflicting.check_out)
                if check_out_dt > existing_checkout_dt:
                    conflicting.write({
                        'check_out': punch.punch_time,
                        'is_auto_closed': False,
                        'is_exception': True,
                        'exception_note': 'Check-out updated from late-downloaded punch; was previously auto-closed while server was down',
                    })
            punch.write({
                'state': 'processed',
                'hr_attendance_id': conflicting.id,
                'processing_note': 'Checkout punch applied to existing attendance record (server was down at punch time)',
            })
            return conflicting

        attendance = self.env['hr.attendance'].create({
            'employee_id': employee.id,
            'check_in': fields.Datetime.to_string(check_in_dt),
            'check_out': punch.punch_time,
            'shift_id': shift.id,
            'shift_work_date': window['work_date'],
            'shift_window_sequence': window['sequence'],
            'source': 'biometric',
            'is_incomplete': False,
            'is_auto_closed': True,
            'is_exception': True,
            'is_holiday_work': is_holiday,
            'is_checkin_assumed': True,
            'exception_note': 'Single punch in checkout window; check-in assumed at shift start — actual arrival time unknown',
        })

        punch.write({
            'state': 'processed',
            'hr_attendance_id': attendance.id,
            'processing_note': 'Single checkout-side punch processed with assumed check-in',
        })
        return attendance

    def _create_attendance_from_single_punch(self, employee, shift, window, punch, now_dt):
        punch_dt = fields.Datetime.to_datetime(punch.punch_time)

        if self._is_checkout_side_single_punch(punch_dt, window):
            return self._create_checkout_side_single_punch_attendance(
                employee, shift, window, punch
            )

        attendance = self._create_open_attendance(employee, shift, window, punch)

        if now_dt >= window['window_end']:
            self._auto_close_attendance(attendance, shift, window)

        return attendance

    def _update_checkout(self, attendance, shift, new_punches):
        if not new_punches:
            return attendance

        check_in_dt = fields.Datetime.to_datetime(attendance.check_in)
        last_punch = new_punches[-1]
        check_out_dt = fields.Datetime.to_datetime(last_punch.punch_time)

        valid, error_note = self._validate_checkout(shift, check_in_dt, check_out_dt)
        if not valid:
            self._mark_punches_error(new_punches, error_note)
            return attendance

        exception_note = False
        if len(new_punches) > 1 or attendance.check_out:
            exception_note = 'Multiple punches detected; checkout updated to latest punch'

        attendance.write({
            'check_out': last_punch.punch_time,
            'is_incomplete': False,
            'is_exception': bool(exception_note),
            'exception_note': exception_note,
        })

        self._mark_punches_processed(new_punches, attendance, 'Used to update checkout')
        return attendance

    def _auto_close_attendance(self, attendance, shift, window):
        if attendance.check_out:
            return attendance

        strategy = shift.auto_close_strategy or 'none'
        check_in_dt = fields.Datetime.to_datetime(attendance.check_in)

        vals = {
            'is_exception': True,
        }

        if not shift.auto_close_missing_checkout or strategy == 'none':
            vals.update({
                'is_incomplete': True,
                'is_auto_closed': False,
                'exception_note': 'Checkout missing after shift window ended',
            })
            attendance.write(vals)
            return attendance

        if strategy == 'shift_end':
            auto_checkout_dt = window['shift_end']
            if auto_checkout_dt < check_in_dt:
                auto_checkout_dt = check_in_dt

            vals.update({
                'check_out': fields.Datetime.to_string(auto_checkout_dt),
                'is_incomplete': False,
                'is_auto_closed': True,
                'exception_note': 'Auto-closed at shift end',
            })

        elif strategy == 'last_punch':
            vals.update({
                'check_out': attendance.check_in,
                'is_incomplete': False,
                'is_auto_closed': True,
                'exception_note': 'Auto-closed using check-in as checkout',
            })

        else:
            vals.update({
                'is_incomplete': True,
                'is_auto_closed': False,
                'exception_note': 'Checkout missing after shift window ended',
            })

        attendance.write(vals)
        return attendance

    def _update_auto_closed_attendance(self, attendance, shift, punches):
        """Replace auto-closed checkout with a late-arriving actual punch."""
        if not punches:
            return attendance

        check_in_dt = fields.Datetime.to_datetime(attendance.check_in)
        last_punch = punches[-1]
        check_out_dt = fields.Datetime.to_datetime(last_punch.punch_time)

        valid, error_note = self._validate_checkout(shift, check_in_dt, check_out_dt)
        if not valid:
            self._mark_punches_error(punches, error_note)
            return attendance

        attendance.write({
            'check_out': last_punch.punch_time,
            'is_auto_closed': False,
            'is_incomplete': False,
            'is_exception': True,
            'exception_note': 'Auto-close replaced by actual punch received after processing',
        })
        self._mark_punches_processed(punches, attendance, 'Late punch replaced auto-close checkout')
        return attendance

    # -------------------------------------------------------------------------
    # MAIN LOGIC BY WINDOW
    # -------------------------------------------------------------------------

    def _process_window(self, employee, shift, window, now_dt):
        open_attendance = self._get_open_attendance(employee, shift, window)
        punches = self._get_new_punches_for_window(employee, window)

        if not open_attendance:
            auto_closed = self._get_auto_closed_attendance(employee, shift, window)
            if auto_closed:
                if punches:
                    self._update_auto_closed_attendance(auto_closed, shift, punches)
                return

            if not punches:
                return

            if len(punches) == 1:
                self._create_attendance_from_single_punch(
                    employee, shift, window, punches[0], now_dt
                )
                return

            attendance = self._create_open_attendance(employee, shift, window, punches[0])

            remaining = punches[1:]
            if remaining:
                self._update_checkout(attendance, shift, remaining)

            if now_dt >= window['window_end'] and not attendance.check_out:
                self._auto_close_attendance(attendance, shift, window)
            return

        if punches:
            self._update_checkout(open_attendance, shift, punches)

        if now_dt >= window['window_end'] and not open_attendance.check_out:
            self._auto_close_attendance(open_attendance, shift, window)

    # -------------------------------------------------------------------------
    # PROCESS EMPLOYEE / DATE
    # -------------------------------------------------------------------------

    @api.model
    def process_employee_date(self, employee, work_date):
        now_dt = fields.Datetime.to_datetime(fields.Datetime.now())

        shift = self._get_shift_for_employee_date(employee, work_date)
        if not shift:
            return False

        windows = self._get_shift_windows(shift, work_date)
        for window in windows:
            self._process_window(employee, shift, window, now_dt)

        return True

    # -------------------------------------------------------------------------
    # CRON
    # -------------------------------------------------------------------------

    @api.model
    def cron_process_raw_punches(self):
        RawPunch = self.env['zk.raw.punch']
        now_dt = fields.Datetime.to_datetime(fields.Datetime.now())

        pending = RawPunch.search([
            ('state', '=', 'new'),
        ], order='employee_id, punch_time')

        processed_window_keys = set()

        for punch in pending:
            punch_dt = fields.Datetime.to_datetime(punch.punch_time)
            match = self._find_window_for_punch(punch.employee_id, punch_dt)

            if not match:
                punch.write({
                    'state': 'error',
                    'processing_note': 'Punch does not belong to any assigned shift window',
                })
                continue

            shift = match['shift']
            window = match['window']
            key = (punch.employee_id.id, shift.id, window['work_date'], window['sequence'])

            if key in processed_window_keys:
                continue

            self._process_window(punch.employee_id, shift, window, now_dt)
            processed_window_keys.add(key)

        open_attendances = self.env['hr.attendance'].search([
            ('source', '=', 'biometric'),
            ('check_out', '=', False),
        ])

        for att in open_attendances:
            shift = att.shift_id
            if not shift or not att.shift_work_date:
                continue

            windows = self._get_shift_windows(shift, att.shift_work_date)
            window = next((w for w in windows if w['sequence'] == att.shift_window_sequence), False)
            if not window:
                continue

            if now_dt >= window['window_end']:
                self._auto_close_attendance(att, shift, window)

        return True

    # -------------------------------------------------------------------------
    # DAILY STATUS
    # -------------------------------------------------------------------------

    @api.model
    def get_daily_employee_status(self, work_date, employee_ids=None):
        if isinstance(work_date, str):
            work_date = fields.Date.from_string(work_date)

        employees = self.env['hr.employee'].browse(employee_ids) if employee_ids else self.env['hr.employee'].search([])

        company_id = self.env.company.id
        is_holiday = self._is_public_holiday(work_date, company_id)

        result = []
        for employee in employees:
            exception = self.env['zk.roster.exception'].search([
                ('employee_id', '=', employee.id),
                ('date', '=', work_date),
                ('state', '=', 'approved'),
            ], limit=1)

            assignment = self.env['hr.employee.shift.assignment'].search([
                ('employee_id', '=', employee.id),
                ('date_from', '<=', work_date),
                ('date_to', '>=', work_date),
            ], limit=1)

            if exception:
                shift = exception.override_shift_id
                is_roster_day_off = exception.is_day_off
                is_weekend = False
            elif assignment:
                shift = assignment.get_shift_for_date(work_date)
                is_weekend = assignment.is_weekend(work_date)
                is_roster_day_off = False
            else:
                shift = employee.default_shift_id
                is_weekend = False
                is_roster_day_off = False

            if not is_roster_day_off:
                is_weekend = is_weekend or self._is_specific_weekend(work_date, company_id)

            leave = self._get_employee_leave_on_date(employee, work_date)

            attendance = self.env['hr.attendance'].search([
                ('employee_id', '=', employee.id),
                ('shift_work_date', '=', work_date),
            ], limit=1)

            if is_roster_day_off:
                status = 'day_off'
            elif is_weekend:
                status = 'weekend'
            elif is_holiday and not attendance:
                status = 'public_holiday'
            elif is_holiday and attendance:
                status = 'holiday_work'
            elif leave:
                status = 'on_leave'
            elif attendance:
                status = 'present'
            elif shift:
                status = 'absent'
            else:
                status = 'no_shift'

            result.append({
                'employee_id': employee.id,
                'employee_name': employee.name,
                'work_date': work_date,
                'status': status,
                'shift_id': shift.id if shift else False,
                'shift_name': shift.name if shift else False,
                'is_late': attendance.is_late if attendance else False,
                'late_minutes': attendance.late_minutes if attendance else 0,
                'is_early_out': attendance.is_early_out if attendance else False,
                'early_out_minutes': attendance.early_out_minutes if attendance else 0,
                'leave_type': leave.holiday_status_id.name if leave else False,
            })

        return result