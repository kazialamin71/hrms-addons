# -*- coding: utf-8 -*-
from odoo import fields, models, api
from odoo.exceptions import ValidationError


class HrShiftTemplate(models.Model):
    _name = 'hr.shift.template'
    _description = 'Shift Template'
    _order = 'name'

    name = fields.Char(required=True)
    code = fields.Char(
        string='Short Code',
        size=10,
        help='Short code used in weekly roster Excel (e.g. M, D, N, G). Case-insensitive.',
    )
    company_id = fields.Many2one(
        'res.company',
        default=lambda self: self.env.company,
        required=True
    )

    is_off_shift = fields.Boolean(
        string='Off Day Shift',
        default=False,
        help='Mark this template as an explicit day-off. No attendance is expected. '
             'Time and threshold settings are ignored.',
    )

    start_hour = fields.Float(
        string='Start Hour',
        help='Example: 9.5 means 09:30'
    )
    end_hour = fields.Float(
        string='End Hour',
        help='Example: 18.0 means 18:00'
    )

    is_overnight = fields.Boolean(
        string='Overnight Shift',
        help='Enable if shift ends next day'
    )

    early_checkin_minutes = fields.Integer(default=60)
    late_checkout_minutes = fields.Integer(default=180)
    max_work_hours = fields.Float(default=12.0)

    split_shift = fields.Boolean(string='Split Shift')

    second_start_hour = fields.Float(string='Second Start Hour')
    second_end_hour = fields.Float(string='Second End Hour')

    late_coming_minutes = fields.Integer(
        string='Late Coming Threshold (min)',
        default=0,
        help='Minutes after shift start to flag as late. 0 disables the check.',
    )
    early_out_minutes = fields.Integer(
        string='Early Out Threshold (min)',
        default=0,
        help='Minutes before shift end to flag as early out. 0 disables the check.',
    )

    min_ot_minutes = fields.Integer(
        string='Min OT Threshold (min)',
        default=50,
        help='Minimum extra minutes beyond scheduled hours to count as overtime. Below this, OT = 0.',
    )
    max_ot_hours = fields.Float(
        string='Max Daily OT (hours)',
        default=6.0,
        help='Maximum overtime hours credited per day.',
    )

    auto_close_missing_checkout = fields.Boolean(default=True)
    auto_close_strategy = fields.Selection([
        ('shift_end', 'Shift End'),
        ('last_punch', 'Last Punch'),
        ('none', 'Keep Incomplete'),
    ], default='shift_end')

    @api.constrains('is_off_shift', 'start_hour', 'end_hour', 'second_start_hour', 'second_end_hour', 'split_shift')
    def _check_hours(self):
        for rec in self:
            if rec.is_off_shift:
                continue
            if not rec.start_hour and rec.start_hour != 0.0:
                raise ValidationError("Start Hour is required for non-off shifts.")
            if not rec.end_hour and rec.end_hour != 0.0:
                raise ValidationError("End Hour is required for non-off shifts.")
            for val in [rec.start_hour, rec.end_hour, rec.second_start_hour, rec.second_end_hour]:
                if val and (val < 0 or val >= 24):
                    raise ValidationError("Hours must be between 0 and 24.")
            if rec.split_shift:
                if not rec.second_start_hour and rec.second_start_hour != 0:
                    raise ValidationError("Second start hour is required for split shift.")
                if not rec.second_end_hour and rec.second_end_hour != 0:
                    raise ValidationError("Second end hour is required for split shift.")