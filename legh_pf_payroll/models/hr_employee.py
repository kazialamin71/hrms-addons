# -*- coding: utf-8 -*-
from odoo import _, fields, models


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    pf_member_ids = fields.One2many('pf.member', 'employee_id',
                                    string='PF Members')
    pf_member_id = fields.Many2one(
        'pf.member', string='PF Member', compute='_compute_pf_member_id')

    def _compute_pf_member_id(self):
        for employee in self:
            employee.pf_member_id = employee.sudo().pf_member_ids[:1]

    def pf_loan_installment(self, date=None):
        """PF loan installment due in the payroll month of ``date``.

        For the CPF Loan salary rule, e.g.
        ``result = employee.pf_loan_installment(payslip.date_to)``.
        """
        self.ensure_one()
        date = fields.Date.to_date(date) or fields.Date.context_today(self)
        loans = self.sudo().pf_member_ids.loan_ids
        return sum(loan._installment_due(date) for loan in loans)

    def action_create_pf_members(self):
        """Create a draft PF member for each selected employee that has
        none, to fill in the opening balance and activate."""
        Member = self.env['pf.member'].sudo()
        created = Member
        for employee in self.sudo().filtered(lambda e: not e.pf_member_ids):
            created |= Member.create({
                'employee_id': employee.id,
                'name': employee.name,
                'member_code': employee.barcode or employee.identification_id
                or 'New',
                'designation': employee.job_title or employee.job_id.name,
                'department': employee.department_id.name,
                'date_of_joining': employee.contract_date_start,
                'pf_start_date': employee.contract_date_start,
                'company_id': employee.company_id.id,
            })
        return {
            'type': 'ir.actions.act_window',
            'name': _('PF Members'),
            'res_model': 'pf.member',
            'view_mode': 'list,form',
            'domain': [('id', 'in', created.ids)],
        }
