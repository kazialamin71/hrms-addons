# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import ValidationError, UserError


class ZkRosterException(models.Model):
    _name = 'zk.roster.exception'
    _description = 'Roster Exception'
    _order = 'date desc, employee_id'

    employee_id = fields.Many2one('hr.employee', required=True, ondelete='cascade', index=True)
    date = fields.Date(required=True, index=True)

    override_shift_id = fields.Many2one(
        'hr.shift.template',
        string='Override Shift',
        ondelete='restrict',
        help='New shift for this date. Leave empty to mark the day as off.',
    )
    is_day_off = fields.Boolean(
        string='Day Off Override',
        compute='_compute_is_day_off',
        store=True,
    )
    is_offday_duty = fields.Boolean(
        string='Off-Day Duty',
        default=False,
        help='Employee is working on what would normally be their rest/weekend day. '
             'All worked hours are tracked as off-day duty OT in the overtime report.',
    )

    # ── Shift swap ─────────────────────────────────────────────────────────────
    is_shift_swap = fields.Boolean(
        string='Shift Swap',
        default=False,
        help='Enable to simultaneously assign a substitute employee to the original duty. '
             'On approval the original employee is marked off and a new exception is '
             'automatically created and approved for the substitute.',
    )
    swap_employee_id = fields.Many2one(
        'hr.employee',
        string='Substitute Employee',
        ondelete='restrict',
        help='The employee who will take over the duty.',
    )
    swap_shift_id = fields.Many2one(
        'hr.shift.template',
        string="Substitute's Shift",
        ondelete='restrict',
        help='The shift the substitute will cover.',
    )

    reason = fields.Text(required=True)

    state = fields.Selection([
        ('draft', 'Pending'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    ], default='draft', required=True, index=True)

    approved_by = fields.Many2one('res.users', readonly=True)
    approved_date = fields.Datetime(readonly=True)
    rejection_reason = fields.Text(readonly=True)

    # Informational: what the roster normally gives for this date
    original_shift_id = fields.Many2one(
        'hr.shift.template',
        string='Original Shift',
        compute='_compute_original_shift',
        store=False,
    )

    _sql_constraints = [
        ('unique_employee_date', 'unique(employee_id, date)',
         'An exception already exists for this employee on this date.'),
    ]

    @api.constrains('is_shift_swap', 'swap_employee_id', 'swap_shift_id', 'employee_id')
    def _check_swap_fields(self):
        for rec in self:
            if not rec.is_shift_swap:
                continue
            if not rec.swap_employee_id:
                raise ValidationError('Shift Swap: please specify the substitute employee.')
            if not rec.swap_shift_id:
                raise ValidationError('Shift Swap: please specify the shift for the substitute.')
            if rec.swap_employee_id == rec.employee_id:
                raise ValidationError('Shift Swap: the substitute cannot be the same as the original employee.')

    @api.depends('override_shift_id', 'override_shift_id.is_off_shift')
    def _compute_is_day_off(self):
        for rec in self:
            rec.is_day_off = (
                not bool(rec.override_shift_id)
                or bool(rec.override_shift_id.is_off_shift)
            )

    def _compute_original_shift(self):
        for rec in self:
            assignment = self.env['hr.employee.shift.assignment'].search([
                ('employee_id', '=', rec.employee_id.id),
                ('date_from', '<=', rec.date),
                ('date_to', '>=', rec.date),
            ], limit=1)
            if assignment:
                rec.original_shift_id = assignment.get_shift_for_date(rec.date)
            else:
                rec.original_shift_id = rec.employee_id.default_shift_id

    # -------------------------------------------------------------------------
    # State transitions
    # -------------------------------------------------------------------------

    def action_approve(self):
        for rec in self:
            if rec.state != 'draft':
                raise UserError('Only pending exceptions can be approved.')
            rec.write({
                'state': 'approved',
                'approved_by': self.env.user.id,
                'approved_date': fields.Datetime.now(),
                'rejection_reason': False,
            })
            rec._reprocess_attendance()
            rec._approve_swap_exception()

    def action_reject(self):
        return {
            'type': 'ir.actions.act_window',
            'name': 'Reject Exception',
            'res_model': 'zk.roster.exception.reject.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_exception_id': self.id},
        }

    def action_reset_to_draft(self):
        for rec in self:
            if rec.state == 'approved':
                raise UserError('Undo approval before resetting to draft.')
            rec.write({'state': 'draft', 'rejection_reason': False})

    # -------------------------------------------------------------------------
    # Shift swap helper
    # -------------------------------------------------------------------------

    def _approve_swap_exception(self):
        """When is_shift_swap is set, create and approve an exception for the substitute."""
        self.ensure_one()
        if not self.is_shift_swap or not self.swap_employee_id or not self.swap_shift_id:
            return

        existing = self.search([
            ('employee_id', '=', self.swap_employee_id.id),
            ('date', '=', self.date),
        ], limit=1)

        if existing:
            if existing.state != 'draft':
                raise UserError(
                    f'Cannot create swap: {self.swap_employee_id.name} already has '
                    f'a {existing.state} exception on {self.date}.'
                )
            existing.write({
                'override_shift_id': self.swap_shift_id.id,
                'reason': f'Shift swap — covering for {self.employee_id.name}',
            })
            swap_exc = existing
        else:
            swap_exc = self.create({
                'employee_id': self.swap_employee_id.id,
                'date': self.date,
                'override_shift_id': self.swap_shift_id.id,
                'reason': f'Shift swap — covering for {self.employee_id.name}',
                'state': 'draft',
            })

        swap_exc.write({
            'state': 'approved',
            'approved_by': self.env.user.id,
            'approved_date': fields.Datetime.now(),
            'rejection_reason': False,
        })
        swap_exc._reprocess_attendance()

    # -------------------------------------------------------------------------
    # Attendance reprocessing
    # -------------------------------------------------------------------------

    def _reprocess_attendance(self):
        """
        Delete existing biometric attendance for the exception date, reset ALL
        raw punches for that date (both linked-to-attendance and standalone errors)
        back to 'new', then re-run the processor with the overridden shift.
        """
        self.ensure_one()
        import pytz
        from datetime import datetime, timedelta

        employee = self.employee_id
        work_date = self.date
        tz = pytz.timezone('Asia/Dhaka')

        # Delete existing biometric attendance and reset their linked punches
        attendances = self.env['hr.attendance'].search([
            ('employee_id', '=', employee.id),
            ('shift_work_date', '=', work_date),
            ('source', '=', 'biometric'),
        ])
        linked_punches = attendances.mapped('raw_punch_ids')
        if linked_punches:
            linked_punches.write({'state': 'new', 'hr_attendance_id': False, 'processing_note': False})
        attendances.unlink()

        # Also reset any standalone error/new punches for this calendar date
        # (punches that were never linked because no shift existed at the time)
        utc_start = tz.localize(
            datetime.combine(work_date, datetime.min.time()) - timedelta(hours=12)
        ).astimezone(pytz.UTC).replace(tzinfo=None)
        utc_end = tz.localize(
            datetime.combine(work_date, datetime.max.time()) + timedelta(hours=12)
        ).astimezone(pytz.UTC).replace(tzinfo=None)

        stray_punches = self.env['zk.raw.punch'].search([
            ('employee_id', '=', employee.id),
            ('state', 'in', ['error', 'new']),
            ('punch_time', '>=', fields.Datetime.to_string(utc_start)),
            ('punch_time', '<=', fields.Datetime.to_string(utc_end)),
        ])
        if stray_punches:
            stray_punches.write({'state': 'new', 'processing_note': False, 'hr_attendance_id': False})

        # Re-run the processor using the overridden shift
        if self.override_shift_id:
            self.env['zk.attendance.processor'].process_employee_date(employee, work_date)
        # If day off, no attendance is the correct outcome — nothing to create.
