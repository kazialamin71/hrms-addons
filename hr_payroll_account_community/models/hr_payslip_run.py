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
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class HrPayslipRun(models.Model):
    """Extends the standard 'hr.payslip.run' model to include additional fields
    for managing payroll runs.
    Methods:
        compute_total_amount: Compute the total amount of the payroll run."""
    _inherit = 'hr.payslip.run'

    journal_id = fields.Many2one(comodel_name='account.journal',
                                 string='Salary Journal',
                                 required=True, help="Journal associated with "
                                                     "the record",
                                 default=lambda self: self.env[
                                     'account.journal'].search(
                                     [('type', '=', 'general')],
                                     limit=1))
    payment_journal_id = fields.Many2one(
        'account.journal', string='Paid From',
        domain="[('type', 'in', ('bank', 'cash'))]",
        help="Bank or cash journal the net salary is paid from; its account "
             "is credited with the net salary.")
    net_account_id = fields.Many2one(
        'account.account', string='Bank / Cash Account',
        compute='_compute_net_account_id', store=True, readonly=False,
        help="Account credited with the net salary (the bank or cash "
             "account). Filled from 'Paid From'; can be changed.")
    voucher_date = fields.Date(
        string='Voucher Date',
        help="Date of the salary voucher; the batch end date when empty.")
    move_id = fields.Many2one('account.move', string='Salary Voucher',
                              readonly=True, copy=False)
    move_state = fields.Selection(related='move_id.state',
                                  string='Voucher Status')

    @api.depends('payment_journal_id', 'journal_id')
    def _compute_net_account_id(self):
        for run in self:
            run.net_account_id = (
                run.payment_journal_id.default_account_id
                or run.journal_id.default_account_id
                or run.net_account_id)

    def _get_voucher_ref(self):
        self.ensure_one()
        ref = _('Salary for the month of %s',
                self.date_start.strftime('%B %Y'))
        if self.payroll_group_id:
            ref += ' (%s)' % self.payroll_group_id.name
        return ref

    def _prepare_voucher_lines(self):
        """Journal items of the batch salary voucher: one line per account,
        built from the Salary Sheet totals so the voucher always matches the
        printed sheet."""
        self.ensure_one()
        currency = self.env.company.currency_id
        lines = self._get_salary_sheet_lines()
        if not lines:
            raise UserError(_("Batch %s has no payslips.", self.name))
        wrong = [line for line in lines
                 if not currency.is_zero(line['net_difference'])]
        if wrong:
            raise UserError(_(
                "The salary voucher would not balance. For these payslips the "
                "NET rule differs from Gross + P.Fund + G.Ins - Total "
                "Deduction, so a salary rule is not on the Salary Sheet or is "
                "in the wrong column (CPF (11) holds both PF shares, P.Fund (9) "
                "the company share; the NET rule must also subtract the CPF "
                "loan and group insurance). Fix the Salary Sheet Column of the "
                "rules, or use the LEGH Standard Salary structure, then "
                "recompute the payslips.\n%s",
                '\n'.join(
                    '- %s: difference %s%s' % (
                        line['name'], line['net_difference'],
                        line['unmapped'] and ', rules not on the sheet: %s'
                        % ', '.join(line['unmapped']) or '')
                    for line in wrong[:20])))
        totals = self._get_salary_sheet_totals(lines)
        mapping = {
            m.sheet_column: m.account_id
            for m in self.env['hr.payroll.voucher.account'].search(
                [('company_id', '=', self.env.company.id)])}
        Mapping = self.env['hr.payroll.voucher.account']
        column_labels = dict(Mapping._selection_sheet_column())
        columns = [c for c in column_labels if c in totals]
        missing = [column_labels[c] for c in columns
                   if not currency.is_zero(totals[c]) and c not in mapping]
        if missing:
            raise UserError(_(
                "Set an account for these salary sheet columns in Payroll > "
                "Configuration > Salary Voucher Accounts:\n%s",
                '\n'.join('- %s' % m for m in missing)))
        if not self.net_account_id:
            raise UserError(_("Choose 'Paid From' (the bank or cash the "
                              "salary is paid from) on batch %s.",
                              self.name))
        # account -> [debit, credit]
        by_account = {}
        for column in columns:
            amount = currency.round(totals[column])
            if currency.is_zero(amount):
                continue
            side = 0 if column in Mapping.DEBIT_COLUMNS else 1
            by_account.setdefault(mapping[column], [0.0, 0.0])[side] += amount
        net = currency.round(totals['net'])
        by_account.setdefault(self.net_account_id, [0.0, 0.0])[1] += net
        debit = sum(d for d, c in by_account.values())
        credit = sum(c for d, c in by_account.values())
        if currency.compare_amounts(debit, credit):
            raise UserError(_(
                "The salary voucher does not balance: debit %(debit)s, "
                "credit %(credit)s. The NET salary rule gives a different "
                "net than Gross + P.Fund + G.Ins - Total Deduction; check "
                "the Salary Sheet Column of the salary rules.",
                debit=debit, credit=credit))
        result = []
        for account, (dr, cr) in by_account.items():
            # One account can be both debited and credited (rare); keep the
            # two sides apart as the accounts dept does.
            for amount, is_debit in ((dr, True), (cr, False)):
                if currency.is_zero(amount):
                    continue
                result.append((0, 0, {
                    'name': self._get_voucher_ref(),
                    'account_id': account.id,
                    'debit': amount if is_debit else 0.0,
                    'credit': 0.0 if is_debit else amount,
                }))
        # Debits first, like the manual vouchers.
        result.sort(key=lambda line: line[2]['credit'] > 0)
        return result

    def action_create_salary_voucher(self):
        """Create one draft journal entry for the whole batch."""
        for run in self:
            if run.move_id:
                raise UserError(_("Batch %s already has a salary voucher.",
                                  run.name))
            if run.credit_note:
                raise UserError(_("Salary vouchers are not made for credit "
                                  "note batches."))
            move = self.env['account.move'].create({
                'move_type': 'entry',
                'journal_id': run.journal_id.id,
                'date': run.voucher_date or run.date_end,
                'ref': run._get_voucher_ref(),
                'line_ids': run._prepare_voucher_lines(),
            })
            run.move_id = move
        return self.action_open_salary_voucher()

    def action_open_salary_voucher(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Salary Voucher'),
            'res_model': 'account.move',
            'res_id': self.move_id.id,
            'view_mode': 'form',
        }

    def action_remove_salary_voucher(self):
        """Delete a draft voucher so it can be made again."""
        for run in self:
            if run.move_id.state == 'posted':
                raise UserError(_(
                    "The salary voucher of %s is posted. Reset it to draft "
                    "in Accounting first.", run.name))
            run.move_id.unlink()
        return True
