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
from datetime import date, datetime
from dateutil.relativedelta import relativedelta
from odoo import fields, models


class HrPayslipRun(models.Model):
    """Create new model for getting Payslip Batches"""
    _name = 'hr.payslip.run'
    _description = 'Payslip Batches'

    name = fields.Char(required=True, help="Name for Payslip Batches",
                       string="Name")
    slip_ids = fields.One2many('hr.payslip',
                               'payslip_run_id',
                               string='Payslips',
                               help="Choose Payslips for Batches")
    state = fields.Selection([
        ('draft', 'Draft'),
        ('close', 'Close'),
    ], string='Status', index=True, readonly=True, copy=False, default='draft',
                               help="Status for Payslip Batches")
    date_start = fields.Date(string='Date From', required=True,
                             help="start date for batch",
                             default=lambda self: fields.Date.to_string(
                                 date.today().replace(day=1)))
    date_end = fields.Date(string='Date To', required=True,
                           help="End date for batch",
                           default=lambda self: fields.Date.to_string(
                               (datetime.now() + relativedelta(months=+1, day=1,
                                                               days=-1)).date())
                           )
    payroll_group_id = fields.Many2one(
        'hr.payroll.group', string='Payroll Group',
        help="Employees of this group are loaded when generating payslips.")
    credit_note = fields.Boolean(string='Credit Note',
                                 help="If its checked, indicates that all"
                                      "payslips generated from here are refund"
                                      "payslips.")

    def action_payslip_run(self):
        """Function for state change"""
        return self.write({'state': 'draft'})

    def close_payslip_run(self):
        """Function for state change"""
        return self.write({'state': 'close'})

    # ------------------------------------------------------------------
    # Salary Sheet / Bank Forwarding reports
    # ------------------------------------------------------------------
    # Rule code (upper case) -> salary sheet column, used for rules whose
    # "Salary Sheet Column" is not set.
    SHEET_COLUMN_BY_CODE = {
        'BASIC': 'basic', 'CONSULT': 'basic',
        'HRA': 'house_rent', 'HR': 'house_rent', 'HRENT': 'house_rent',
        'HRAMN': 'house_rent', 'MEDA': 'medical', 'ARRE': 'arrear',
        'OTHERALL': 'others', 'PTD': 'income_tax', 'SAL ADV.': 'salary_advance',
        'DEDUCTBASIC': 'basic_deduction', 'CPFL': 'cpf_loan',
        'GROUPINS.': 'group_ins',
        # Subtotal rules of the Regular Salary (REGSAL) structure.
        'TALLOANCE': 'none', 'TDEDUCT': 'none', 'GROSS': 'none',
        'H_RENT': 'house_rent', 'HOUSE_RENT': 'house_rent',
        'MEDICAL': 'medical', 'MA': 'medical', 'MED': 'medical',
        'ARREAR': 'arrear', 'ARR': 'arrear',
        'DA': 'interim', 'IDA': 'interim', 'INTERIM': 'interim',
        'OTHER': 'others', 'OTHERS': 'others',
        # PF is the "P. Fund (9)" company share, as in the Regular Salary
        # structure; CPF (11) is both shares.
        'PF': 'pf_employer', 'PF_ER': 'pf_employer',
        'PF_EMPLOYER': 'pf_employer', 'P_FUND': 'pf_employer',
        'GINS_ER': 'gins_employer', 'GINS': 'gins_employer',
        'G_INS': 'gins_employer', 'CPF': 'cpf',
        'GROUP_INS': 'group_ins', 'GINS_DED': 'group_ins', 'INS': 'group_ins',
        'CPF_LOAN': 'cpf_loan', 'PF_LOAN': 'cpf_loan', 'LO': 'cpf_loan',
        'TAX': 'income_tax', 'ITAX': 'income_tax', 'INCOME_TAX': 'income_tax',
        'TDS': 'income_tax',
        'FOOD': 'food',
        'SAR': 'salary_advance', 'ADVANCE': 'salary_advance',
        'SALARY_ADVANCE': 'salary_advance',
        'UNPAID': 'basic_deduction', 'ABSENT': 'basic_deduction',
        'DED_BASIC': 'basic_deduction',
        'STAMP': 'stamp',
        'NET': 'net',
    }
    SHEET_ALLOWANCE_COLUMNS = ('house_rent', 'medical', 'arrear', 'interim',
                               'others')
    SHEET_DEDUCTION_COLUMNS = ('cpf', 'group_ins', 'cpf_loan', 'income_tax',
                               'food', 'salary_advance', 'basic_deduction',
                               'stamp')
    SHEET_AMOUNT_KEYS = (
        ('basic',) + SHEET_ALLOWANCE_COLUMNS
        + ('total_allowance', 'gross', 'pf_employer', 'gins_employer')
        + SHEET_DEDUCTION_COLUMNS + ('total_deduction', 'net'))

    def _get_sheet_column(self, rule):
        """Salary sheet column a salary rule is printed in, or False."""
        column = self._get_sheet_column_raw(rule)
        return column if column != 'none' else False

    def _get_sheet_column_raw(self, rule):
        """Like _get_sheet_column, but 'none' for rules deliberately kept
        off the sheet (subtotals) and False for rules nobody placed."""
        return (rule.sheet_column
                or self.SHEET_COLUMN_BY_CODE.get((rule.code or '').upper(),
                                                 False))

    def _get_salary_sheet_lines(self):
        """One dict per payslip of the batch with employee details and the
        amounts of every salary sheet column, sorted by employee name."""
        self.ensure_one()
        slips = self.sudo().slip_ids.filtered(
            lambda s: s.state != 'cancel').sorted(
            lambda s: (s.employee_id.name or '').lower())
        result = []
        for slip in slips:
            employee = slip.employee_id
            amounts = dict.fromkeys(self.SHEET_AMOUNT_KEYS, 0.0)
            net_from_rule = None
            unmapped = []
            for line in slip.line_ids:
                column = self._get_sheet_column_raw(line.salary_rule_id)
                if column == 'none':
                    continue
                if not column:
                    if (line.total and line.category_id.code
                            not in ('GROSS', 'NET')):
                        unmapped.append('%s (%s)' % (line.code, line.total))
                    continue
                if column == 'net':
                    net_from_rule = (net_from_rule or 0.0) + line.total
                elif column in self.SHEET_DEDUCTION_COLUMNS:
                    # Deduction rules are usually computed as negative
                    # amounts; the sheet prints them as positive figures.
                    amounts[column] += abs(line.total)
                else:
                    amounts[column] += line.total
            amounts['total_allowance'] = sum(
                amounts[c] for c in self.SHEET_ALLOWANCE_COLUMNS)
            amounts['gross'] = amounts['basic'] + amounts['total_allowance']
            amounts['total_deduction'] = sum(
                amounts[c] for c in self.SHEET_DEDUCTION_COLUMNS)
            # Net = 8 + 9 + 10 - 19: the employer PF / G.Ins share is paid
            # in and the full CPF (both shares) is deducted again.
            sheet_net = (amounts['gross'] + amounts['pf_employer']
                         + amounts['gins_employer']
                         - amounts['total_deduction'])
            amounts['net'] = (net_from_rule if net_from_rule is not None
                              else sheet_net)
            version = slip.contract_id or employee.version_id
            bank = employee.primary_bank_account_id or employee.bank_account_ids[:1]
            result.append({
                'slip': slip,
                'emp_id': (employee.barcode or employee.identification_id
                           or str(employee.id)),
                'name': employee.name or '',
                'joining_date': (version.contract_date_start
                                 or employee.contract_date_start or False),
                'department': employee.department_id.name or '',
                'designation': employee.job_title or employee.job_id.name or '',
                'account_no': bank.acc_number or '',
                'amounts': amounts,
                # NET rule minus (8 + 9 + 10 - 19): not zero when a rule is
                # missing from the sheet or sits in the wrong column.
                'net_difference': amounts['net'] - sheet_net,
                'unmapped': unmapped,
            })
        return result

    def _get_salary_sheet_totals(self, lines):
        """Column totals of _get_salary_sheet_lines()."""
        return {key: sum(line['amounts'][key] for line in lines)
                for key in self.SHEET_AMOUNT_KEYS}
