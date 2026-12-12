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
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class HrPayslipEmployees(models.TransientModel):
    """Create new model for Generate payslips for all selected employees"""
    _name = 'hr.payslip.employees'
    _description = 'Generate Payslips for All Selected Employees'

    employee_ids = fields.Many2many('hr.employee',
                                    'hr_employee_group_rel',
                                    'payslip_id',
                                    'employee_id', 'Employees',
                                    help="Choose employee for Payslip")
    payslip_run_id = fields.Many2one(
        'hr.payslip.run', string='Payslip Batch',
        default=lambda self: self._default_payslip_run_id())
    payroll_group_id = fields.Many2one(
        'hr.payroll.group', string='Payroll Group',
        help="Load every employee of this group who can be paid for the "
             "batch period.")
    excluded_note = fields.Text(string='Left Out', readonly=True)

    def _default_payslip_run_id(self):
        if self.env.context.get('active_model') == 'hr.payslip.run':
            return self.env.context.get('active_id')
        return False

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        run = self.env['hr.payslip.run'].browse(
            res.get('payslip_run_id') or self._default_payslip_run_id())
        if run and run.payroll_group_id and 'payroll_group_id' in fields_list:
            res['payroll_group_id'] = run.payroll_group_id.id
            employees, note = self._get_group_employees(
                run, run.payroll_group_id)
            res['employee_ids'] = [(6, 0, employees.ids)]
            res['excluded_note'] = note
        return res

    def _get_group_employees(self, run, group):
        """Employees of the group who can be paid for the batch period,
        and a note listing the ones left out with the reason."""
        candidates = self.env['hr.employee'].sudo().with_context(
            active_test=False).search(
            [('payroll_group_id', '=', group.id)], order='name')
        already = run.slip_ids.filtered(
            lambda s: s.state != 'cancel').employee_id
        employees = self.env['hr.employee']
        skipped = []
        for employee in candidates:
            if employee in already:
                skipped.append((employee, _('already has a payslip in this '
                                            'batch')))
                continue
            reason = employee._get_payroll_exclusion_reason(
                run.date_start, run.date_end)
            if reason:
                # Archived employees (left long ago) are not worth listing.
                if employee.active:
                    skipped.append((employee, reason))
                continue
            employees |= employee
        note = '\n'.join('%s: %s' % (emp.name, why) for emp, why in skipped)
        return employees, note

    @api.onchange('payroll_group_id')
    def _onchange_payroll_group_id(self):
        if not self.payroll_group_id or not self.payslip_run_id:
            self.excluded_note = False
            return
        employees, note = self._get_group_employees(
            self.payslip_run_id, self.payroll_group_id)
        self.employee_ids = [(6, 0, employees.ids)]
        self.excluded_note = note

    def action_compute_sheet(self):
        """Function for compute Payslip Sheet"""
        payslips = self.env['hr.payslip']
        [data] = self.read()
        active_id = self.payslip_run_id.id or self.env.context.get('active_id')
        if not active_id:
            raise UserError(_("Open this wizard from a payslip batch."))
        run = self.env['hr.payslip.run'].browse(active_id)
        [run_data] = run.read(['date_start', 'date_end', 'credit_note'])
        from_date = run_data.get('date_start')
        to_date = run_data.get('date_end')
        if not data['employee_ids']:
            raise UserError(
                _("You must select employee(s) to generate payslip(s)."))
        employees = self.env['hr.employee'].browse(data['employee_ids'])
        already = run.slip_ids.filtered(
            lambda s: s.state != 'cancel').employee_id
        blocked = [(emp, _('already has a payslip in this batch')
                    if emp in already else
                    emp._get_payroll_exclusion_reason(from_date, to_date))
                   for emp in employees]
        blocked = [(emp, why) for emp, why in blocked if why]
        if blocked:
            raise UserError(_(
                "These employees cannot be paid for this batch. Remove them "
                "from the list, or fix the employee first:\n%s",
                '\n'.join('- %s: %s' % (emp.name, why)
                           for emp, why in blocked)))
        if self.payroll_group_id and not run.payroll_group_id:
            # Remember the group on the batch for the next time.
            run.payroll_group_id = self.payroll_group_id
        for employee in employees:
            slip_data = (
                self.env['hr.payslip'].onchange_employee_id(
                    from_date, to_date, employee.id, contract_id=False))
            res = {
                'employee_id': employee.id,
                'name': slip_data['value'].get('name'),
                'struct_id': slip_data['value'].get('struct_id'),
                'contract_id': slip_data['value'].get('contract_id'),
                'payslip_run_id': active_id,
                'input_line_ids': [(0, 0, x) for x in
                                   slip_data['value'].get('input_line_ids')],
                'worked_days_line_ids': [(0, 0, x) for x in
                                         slip_data['value'].get(
                                             'worked_days_line_ids')],
                'date_from': from_date,
                'date_to': to_date,
                'credit_note': run_data.get('credit_note'),
                'company_id': employee.company_id.id,
            }
            payslips += self.env['hr.payslip'].create(res)
        payslips.action_compute_sheet()
        return {'type': 'ir.actions.act_window_close'}