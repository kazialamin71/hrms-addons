# -*- coding: utf-8 -*-
from odoo import _, fields, models
from odoo.exceptions import UserError


class PfPayoutMixin(models.AbstractModel):
    """Journal entry for money leaving the PF fund (withdrawal, loan,
    settlement). The entry is created in draft for the accounts dept to
    check and post."""
    _name = 'pf.payout.mixin'
    _description = 'PF Payout Accounting'

    move_id = fields.Many2one('account.move', string='Journal Entry',
                              readonly=True, copy=False)
    move_state = fields.Selection(related='move_id.state',
                                  string='Entry Status')

    def _pf_company(self):
        return self.company_id or self.env.company

    def _pf_require(self, *field_names):
        company = self._pf_company()
        labels = {
            'pf_account_id': _('Provident Fund Account'),
            'pf_loan_account_id': _('PF Loan Account'),
            'pf_forfeit_account_id': _('PF Forfeiture Account'),
            'pf_journal_id': _('PF Payment Journal'),
        }
        missing = [labels[f] for f in field_names if not company[f]]
        if missing:
            raise UserError(_(
                "Set %s in Provident Fund > Configuration > Settings first.",
                ', '.join(missing)))
        if not company.pf_journal_id.default_account_id:
            raise UserError(_("The PF Payment Journal has no default "
                              "account."))

    def _pf_create_move(self, date, ref, debits, credits):
        """Create the draft entry. ``debits`` / ``credits``: lists of
        (account, amount); the payment journal's account is credited with
        whatever balances the entry."""
        self.ensure_one()
        company = self._pf_company()
        currency = company.currency_id
        partner = self.member_id.employee_id.work_contact_id
        lines = []
        for side, items in (('debit', debits), ('credit', credits)):
            for account, amount in items:
                amount = currency.round(amount)
                if currency.is_zero(amount):
                    continue
                lines.append((0, 0, {
                    'name': ref,
                    'account_id': account.id,
                    'partner_id': partner.id,
                    'debit': amount if side == 'debit' else 0.0,
                    'credit': amount if side == 'credit' else 0.0,
                }))
        if not lines:
            return False
        move = self.env['account.move'].create({
            'move_type': 'entry',
            'journal_id': company.pf_journal_id.id,
            'date': date,
            'ref': ref,
            'line_ids': lines,
        })
        self.move_id = move
        return move

    def _pf_remove_move(self):
        for rec in self.filtered('move_id'):
            if rec.move_id.state == 'posted':
                raise UserError(_(
                    "Journal entry %s is posted. Reset it to draft in "
                    "Accounting before resetting %s.",
                    rec.move_id.display_name, rec.display_name))
            rec.move_id.unlink()

    def action_open_move(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'res_id': self.move_id.id,
            'view_mode': 'form',
        }


class PfWithdrawal(models.Model):
    _name = 'pf.withdrawal'
    _inherit = ['pf.withdrawal', 'pf.payout.mixin']

    def action_pay(self):
        self._pf_require('pf_account_id', 'pf_journal_id')
        res = super().action_pay()
        for wd in self:
            company = wd._pf_company()
            wd._pf_create_move(
                wd.date, _('PF withdrawal %(ref)s - %(member)s',
                           ref=wd.name, member=wd.member_id.name),
                [(company.pf_account_id, wd.amount)],
                [(company.pf_journal_id.default_account_id, wd.amount)])
        return res

    def action_reset_draft(self):
        self._pf_remove_move()
        return super().action_reset_draft()


class PfLoan(models.Model):
    _name = 'pf.loan'
    _inherit = ['pf.loan', 'pf.payout.mixin']

    def action_disburse(self):
        if any(not loan.is_opening for loan in self):
            self._pf_require('pf_loan_account_id', 'pf_journal_id')
        res = super().action_disburse()
        # A loan given before this system is already in the books.
        for loan in self.filtered(lambda l: not l.is_opening):
            company = loan._pf_company()
            loan._pf_create_move(
                loan.date, _('PF loan %(ref)s - %(member)s',
                             ref=loan.name, member=loan.member_id.name),
                [(company.pf_loan_account_id, loan.amount)],
                [(company.pf_journal_id.default_account_id, loan.amount)])
        return res

    def action_reset_draft(self):
        self._pf_remove_move()
        return super().action_reset_draft()


class PfSettlement(models.Model):
    _name = 'pf.settlement'
    _inherit = ['pf.settlement', 'pf.payout.mixin']

    def action_pay(self):
        needed = ['pf_account_id', 'pf_journal_id']
        if any(s.loan_recovered for s in self):
            needed.append('pf_loan_account_id')
        if any(s.forfeited_amount for s in self):
            needed.append('pf_forfeit_account_id')
        self._pf_require(*needed)
        # Snapshot before the payout zeroes the member's balance.
        amounts = {s.id: (s.member_id.current_balance, s.net_payable,
                          s.loan_recovered) for s in self}
        res = super().action_pay()
        for stl in self:
            company = stl._pf_company()
            balance, net, loan = amounts[stl.id]
            forfeited = balance - net - loan
            credits = [(company.pf_journal_id.default_account_id, net),
                       (company.pf_loan_account_id, loan)]
            if forfeited > 0:
                credits.append((company.pf_forfeit_account_id, forfeited))
            debits = [(company.pf_account_id, balance)]
            if forfeited < 0:
                # Payout above the balance (scheme over 100%): extra cost.
                debits.append((company.pf_forfeit_account_id, -forfeited))
            stl._pf_create_move(
                stl.settlement_date,
                _('PF settlement %(ref)s - %(member)s',
                  ref=stl.name, member=stl.member_id.name),
                debits, credits)
        return res

    def action_reset_draft(self):
        self._pf_remove_move()
        return super().action_reset_draft()
