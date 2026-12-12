# -*- coding: utf-8 -*-
from odoo import api, models


class ReportBatchSalarySheet(models.AbstractModel):
    """Salary Sheet of a payslip batch: one row per payslip with every
    earning and deduction column, totals on the last page."""
    _name = 'report.hr_payroll_community.report_batch_salary_sheet'
    _description = 'Payslip Batch Salary Sheet Report'

    def _get_batch_values(self, docids):
        batches = self.env['hr.payslip.run'].browse(docids)
        values = {}
        for batch in batches:
            lines = batch._get_salary_sheet_lines()
            values[batch.id] = {
                'lines': lines,
                'totals': batch._get_salary_sheet_totals(lines),
                'month': batch.date_start.strftime('%B %Y'),
            }
        return batches, values

    @api.model
    def _get_report_values(self, docids, data=None):
        batches, values = self._get_batch_values(docids)
        return {
            'doc_ids': docids,
            'doc_model': 'hr.payslip.run',
            'docs': batches,
            'batch_values': values,
            'fmt': lambda amount: '{:,.2f}'.format(amount or 0.0),
        }


class ReportBatchBankForwarding(models.AbstractModel):
    """Bank Forwarding letter of a payslip batch: account number and net
    salary to credit for each employee."""
    _name = 'report.hr_payroll_community.report_batch_bank_forwarding'
    _inherit = 'report.hr_payroll_community.report_batch_salary_sheet'
    _description = 'Payslip Batch Bank Forwarding Report'
