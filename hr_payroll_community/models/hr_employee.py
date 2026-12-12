# -*- coding: utf-8 -*-
#############################################################################
#    A part of Open HRMS Project <https://www.openhrms.com>
#
#    Cybrosys Technologies Pvt. Ltd.
#
#    Copyright (C) 2025-TODAY Cybrosys Technologies(<https://www.cybrosys.com>)
#    Author: Cybrosys Techno Solutions(<https://www.cybrosys.com>)
#
#    You can modify it under the terms of the GNU LESSER
#    GENERAL PUBLIC LICENSE (LGPL v3), Version 3.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU LESSER GENERAL PUBLIC LICENSE (LGPL v3) for more details.
#
#    You should have received a copy of the GNU LESSER GENERAL PUBLIC LICENSE
#    (LGPL v3) along with this program.
#    If not, see <http://www.gnu.org/licenses/>.
#
#############################################################################
from odoo import _, fields, models


class HrEmployee(models.Model):
    """Inherit hr_employee for getting Payslip Counts"""
    _inherit = 'hr.employee'

    slip_ids = fields.One2many('hr.payslip',
                               'employee_id', string='Payslips',
                               readonly=True,
                               help="Choose Payslip for Employee")
    payslip_count = fields.Integer(compute='_compute_payslip_count',
                                   string='Payslip Count',
                                   help="Set Payslip Count")
    payroll_group_id = fields.Many2one(
        'hr.payroll.group', string='Payroll Group', tracking=True,
        groups='hr.group_hr_user',
        help="Salary batch the employee is paid in (e.g. General, "
             "Diagnostic). Generate Payslips loads employees by this group.")
    salary_hold = fields.Boolean(
        string='Salary Held', tracking=True, groups='hr.group_hr_user',
        help="While checked, the employee is left out when payslips are "
             "generated for a batch.")
    salary_hold_reason = fields.Char(
        string='Hold Reason', tracking=True, groups='hr.group_hr_user')

    def _get_payroll_exclusion_reason(self, date_from, date_to):
        """Why the employee must not be paid for the given period, or
        False when they can be. Employees who left are archived, so they are
        never offered; this also catches a departure date or a contract that
        does not cover the period."""
        self.ensure_one()
        employee = self.sudo()
        if not employee.active:
            return _('archived (left the job)')
        if employee.salary_hold:
            return _('salary held') + (
                ': %s' % employee.salary_hold_reason
                if employee.salary_hold_reason else '')
        if employee.departure_date and employee.departure_date < date_from:
            return _('left on %s', employee.departure_date)
        in_contract = employee.version_ids.filtered(
            lambda v: v.contract_date_start
            and v.contract_date_start <= date_to
            and (not v.contract_date_end or v.contract_date_end >= date_from))
        if not in_contract:
            return _('no contract running in the period')
        return False

    def _compute_payslip_count(self):
        """Function for count Payslips"""
        payslip_data = self.env['hr.payslip'].sudo().read_group(
            [('employee_id', 'in', self.ids)],
            ['employee_id'], ['employee_id'])
        result = dict(
            (data['employee_id'][0], data['employee_id_count']) for data in
            payslip_data)
        for employee in self:
            employee.payslip_count = result.get(employee.id, 0)
