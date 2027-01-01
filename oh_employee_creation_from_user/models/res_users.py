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
from odoo.exceptions import ValidationError


class ResUsers(models.Model):
    """The employee behind a login is chosen by hand on the user form.

    This module used to create an employee for every new user. Odoo already
    links the user when it is made from an employee, so that second employee
    broke "one employee per user and company"; everywhere else it left a
    duplicate of an employee who was already on file.

    To make a new employee for a user, use Odoo's "Create employee" button.
    """
    _inherit = 'res.users'

    # Computed by hr from the employee's own "Related User"; the inverse makes
    # it selectable here too.
    employee_id = fields.Many2one(
        string='Related Employee', readonly=False,
        inverse='_inverse_employee_id',
        help='The employee who uses this login. Pick an existing one, or save '
             'the user and press "Create employee".')

    def _inverse_employee_id(self):
        Employee = self.env['hr.employee'].sudo()
        chosen = {user: user.employee_id for user in self}
        for user, employee in chosen.items():
            employee = employee.sudo()
            current = Employee.with_context(active_test=False).search([
                ('user_id', '=', user.id),
                ('company_id', '=', (employee.company_id or self.env.company).id)])
            if employee and employee.user_id and employee.user_id != user:
                raise ValidationError(_(
                    "%(employee)s is already linked to the user %(login)s.",
                    employee=employee.name, login=employee.user_id.login))
            # The old link goes first: a user has one employee per company.
            (current - employee).write({'user_id': False})
            Employee.flush_model(['user_id'])
            if employee and employee.user_id != user:
                employee.write({'user_id': user.id})
