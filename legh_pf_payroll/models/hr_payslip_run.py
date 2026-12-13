# -*- coding: utf-8 -*-
from odoo import _, models
from odoo.exceptions import UserError


class HrPayslipRun(models.Model):
    _inherit = 'hr.payslip.run'

    @staticmethod
    def _pf_source_ref(slip):
        return 'PAYSLIP/%s' % slip.id

    def close_payslip_run(self):
        self._post_pf_from_payroll()
        return super().close_payslip_run()

    def action_payslip_run(self):
        self._remove_pf_from_payroll()
        return super().action_payslip_run()

    def _post_pf_from_payroll(self):
        """Post each payslip's PF contribution and loan installment to the
        PF ledger. Own share = CPF (11) - P. Fund (9); employer share =
        P. Fund (9); loan repayment = CPF Loan (13)."""
        Txn = self.env['pf.transaction'].sudo()
        currency = self.env.company.currency_id
        for run in self:
            lines = run._get_salary_sheet_lines()
            problems = []
            for line in lines:
                a = line['amounts']
                if (currency.is_zero(a['cpf'])
                        and currency.is_zero(a['cpf_loan'])):
                    continue
                member = line['slip'].employee_id.sudo().pf_member_ids[:1]
                if not member:
                    problems.append(_('%s: no PF member linked', line['name']))
                elif member.state != 'active':
                    problems.append(_('%(name)s: PF member %(code)s is not '
                                      'active', name=line['name'],
                                      code=member.member_code))
                elif (not currency.is_zero(a['cpf_loan'])
                      and a['cpf_loan'] > sum(member.loan_ids.filtered(
                          lambda l: l.state == 'disbursed').mapped(
                          'outstanding')) + 0.005):
                    problems.append(_('%s: CPF loan deducted but no PF loan '
                                      'is outstanding', line['name']))
            if problems:
                raise UserError(_(
                    "PF cannot be posted for batch %(batch)s:\n%(problems)s\n"
                    "Use \"Create PF Members\" on the employees, enter the "
                    "opening balance and activate the member.",
                    batch=run.name,
                    problems='\n'.join('- %s' % p for p in problems)))
            members = self.env['pf.member']
            for line in lines:
                a = line['amounts']
                slip = line['slip']
                member = slip.employee_id.sudo().pf_member_ids[:1]
                if not member:
                    continue
                ref = self._pf_source_ref(slip)
                period = run.date_start.strftime('%B %Y')
                if not currency.is_zero(a['cpf']):
                    member._post_contribution(
                        run.date_end, a['basic'],
                        a['cpf'] - a['pf_employer'], a['pf_employer'],
                        source_ref=ref,
                        description=_('Contribution %(period)s (%(batch)s)',
                                      period=period, batch=run.name))
                    members |= member
                remaining = a['cpf_loan']
                if not currency.is_zero(remaining) and not Txn.search_count([
                        ('member_id', '=', member.id),
                        ('source_ref', '=', ref),
                        ('entry_type', '=', 'loan_repayment')]):
                    for loan in member.loan_ids.filtered(
                            lambda l: l.state == 'disbursed').sorted('date'):
                        part = min(remaining, loan.outstanding)
                        if part <= 0:
                            continue
                        loan._register_repayment(
                            part, run.date_end, ref,
                            _('Installment %(period)s (%(batch)s)',
                              period=period, batch=run.name))
                        remaining -= part
                    members |= member
            members._rebuild_years()

    def _remove_pf_from_payroll(self):
        """Undo _post_pf_from_payroll when a batch is set back to draft."""
        refs = [self._pf_source_ref(slip) for slip in self.slip_ids]
        if not refs:
            return
        txns = self.env['pf.transaction'].sudo().search([
            ('source_ref', 'in', refs),
            ('entry_type', 'in', ('contribution', 'loan_repayment'))])
        if not txns:
            return
        loans = txns.loan_id
        members = txns.member_id
        if members.filtered(lambda m: m.state == 'settled'):
            raise UserError(_(
                "A member of this batch is already settled; the batch's PF "
                "entries cannot be removed."))
        txns.unlink()
        loans._refresh_state()
        members._rebuild_years()
