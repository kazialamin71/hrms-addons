# -*- coding: utf-8 -*-
import pytz
from datetime import datetime, timedelta

from odoo import fields, models, api
from odoo.exceptions import ValidationError

_DAY_MAP = {0: 'mon', 1: 'tue', 2: 'wed', 3: 'thu', 4: 'fri', 5: 'sat', 6: 'sun'}
_LOCAL_TZ = pytz.timezone('Asia/Dhaka')

# Fields whose change should trigger punch reprocessing
_SHIFT_FIELDS = {
    'shift_id', 'use_weekly_pattern',
    'shift_sat', 'shift_sun', 'shift_mon', 'shift_tue', 'shift_wed', 'shift_thu', 'shift_fri',
    'weekend_mon', 'weekend_tue', 'weekend_wed', 'weekend_thu', 'weekend_fri',
    'weekend_sat', 'weekend_sun',
    'date_from', 'date_to',
}


class HrEmployeeShiftAssignment(models.Model):
    _name = 'hr.employee.shift.assignment'
    _description = 'Employee Shift Assignment'
    _order = 'date_from desc, employee_id'

    employee_id = fields.Many2one('hr.employee', required=True, ondelete='cascade')
    date_from = fields.Date(required=True)
    date_to = fields.Date(required=True)
    company_id = fields.Many2one(
        'res.company',
        related='employee_id.company_id',
        store=True,
        readonly=True,
    )

    # ── Simple mode ─────────────────────────────────────────────────────────
    use_weekly_pattern = fields.Boolean(
        string='Per-Day Shift Pattern',
        default=False,
        help='Enable to assign different shifts per day of the week.',
    )
    shift_id = fields.Many2one('hr.shift.template', string='Shift', ondelete='restrict')

    # ── Weekly pattern mode ──────────────────────────────────────────────────
    shift_sat = fields.Many2one('hr.shift.template', string='Saturday',  ondelete='restrict')
    shift_sun = fields.Many2one('hr.shift.template', string='Sunday',    ondelete='restrict')
    shift_mon = fields.Many2one('hr.shift.template', string='Monday',    ondelete='restrict')
    shift_tue = fields.Many2one('hr.shift.template', string='Tuesday',   ondelete='restrict')
    shift_wed = fields.Many2one('hr.shift.template', string='Wednesday', ondelete='restrict')
    shift_thu = fields.Many2one('hr.shift.template', string='Thursday',  ondelete='restrict')
    shift_fri = fields.Many2one('hr.shift.template', string='Friday',    ondelete='restrict')

    # ── Legacy weekend booleans (simple mode only) ───────────────────────────
    weekend_mon = fields.Boolean('Monday Off')
    weekend_tue = fields.Boolean('Tuesday Off')
    weekend_wed = fields.Boolean('Wednesday Off')
    weekend_thu = fields.Boolean('Thursday Off')
    weekend_fri = fields.Boolean('Friday Off',   default=True)
    weekend_sat = fields.Boolean('Saturday Off', default=True)
    weekend_sun = fields.Boolean('Sunday Off')

    # ── API ──────────────────────────────────────────────────────────────────

    def get_shift_for_date(self, work_date):
        """Return the shift template for work_date, or False if that day is off."""
        self.ensure_one()
        if self.use_weekly_pattern:
            shift = self['shift_' + _DAY_MAP[work_date.weekday()]]
            if shift and shift.is_off_shift:
                return False
            return shift
        if self['weekend_' + _DAY_MAP[work_date.weekday()]]:
            return False
        shift = self.shift_id
        if shift and shift.is_off_shift:
            return False
        return shift

    def is_weekend(self, check_date):
        self.ensure_one()
        if self.use_weekly_pattern:
            shift = self['shift_' + _DAY_MAP[check_date.weekday()]]
            return not bool(shift) or bool(shift.is_off_shift)
        return bool(self['weekend_' + _DAY_MAP[check_date.weekday()]])

    # ── ORM hooks ────────────────────────────────────────────────────────────

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for rec in records:
            rec._reprocess_pending_punches()
        return records

    def write(self, vals):
        result = super().write(vals)
        if _SHIFT_FIELDS & set(vals.keys()):
            for rec in self:
                rec._reprocess_pending_punches()
        return result

    # ── Punch reprocessing ───────────────────────────────────────────────────

    def _reprocess_pending_punches(self):
        """
        When a shift assignment is created or its shift/dates change, find all
        raw punches in 'error' or 'new' state within the date range for this
        employee, reset errors to 'new', and re-run the processor for each date
        that has punches.  This allows late-assigned shifts (e.g. May 3rd for
        April) to recover all previously errored punches automatically.
        """
        self.ensure_one()

        # Build a UTC window that fully covers the local date range
        # (+/- 12 h buffer handles overnight shifts and timezone edges)
        range_start = datetime.combine(self.date_from, datetime.min.time())
        range_end   = datetime.combine(self.date_to,   datetime.max.time())
        utc_start = _LOCAL_TZ.localize(range_start - timedelta(hours=12)).astimezone(pytz.UTC).replace(tzinfo=None)
        utc_end   = _LOCAL_TZ.localize(range_end   + timedelta(hours=12)).astimezone(pytz.UTC).replace(tzinfo=None)

        punches = self.env['zk.raw.punch'].search([
            ('employee_id', '=', self.employee_id.id),
            ('state', 'in', ['error', 'new']),
            ('punch_time', '>=', fields.Datetime.to_string(utc_start)),
            ('punch_time', '<=', fields.Datetime.to_string(utc_end)),
        ])

        if not punches:
            return

        # Reset errored punches so the processor sees them as fresh
        error_punches = punches.filtered(lambda p: p.state == 'error')
        if error_punches:
            error_punches.write({
                'state': 'new',
                'processing_note': False,
                'hr_attendance_id': False,
            })

        # Collect unique local work-dates covered by these punches
        processor = self.env['zk.attendance.processor']
        work_dates = set()
        for punch in punches:
            punch_local = _LOCAL_TZ.normalize(
                pytz.UTC.localize(fields.Datetime.to_datetime(punch.punch_time))
                .astimezone(_LOCAL_TZ)
            ).replace(tzinfo=None)
            work_dates.add(punch_local.date())
            work_dates.add((punch_local - timedelta(days=1)).date())  # overnight

        for work_date in sorted(work_dates):
            if self.date_from <= work_date <= self.date_to:
                processor.process_employee_date(self.employee_id, work_date)

    # ── Constraints ──────────────────────────────────────────────────────────

    @api.constrains('shift_id', 'use_weekly_pattern')
    def _check_shift_configured(self):
        for rec in self:
            if not rec.use_weekly_pattern and not rec.shift_id:
                raise ValidationError(
                    'Please select a shift, or enable "Per-Day Shift Pattern".'
                )

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for rec in self:
            if rec.date_to < rec.date_from:
                raise ValidationError('End date must be greater than or equal to start date.')

    @api.constrains('employee_id', 'date_from', 'date_to')
    def _check_overlap(self):
        for rec in self:
            domain = [
                ('id', '!=', rec.id),
                ('employee_id', '=', rec.employee_id.id),
                ('date_from', '<=', rec.date_to),
                ('date_to', '>=', rec.date_from),
            ]
            if self.search_count(domain):
                raise ValidationError('Shift assignment dates overlap for this employee.')
