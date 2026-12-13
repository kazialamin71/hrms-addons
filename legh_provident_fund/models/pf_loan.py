# -*- coding: utf-8 -*-
import math

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class PfLoan(models.Model):
    """A loan taken against a member's PF balance.

    The loan does not reduce the PF balance: the money is owed back to the
    fund, so it lowers the *available* balance until it is repaid. Repayments
    normally come through payroll (salary sheet column "CPF Loan (13)") and
    any amount still owed is recovered from the final settlement.
    """
    _name = 'pf.loan'
    _description = 'PF Loan'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'

    name = fields.Char(
        string='Reference', required=True, copy=False, readonly=True,
        default=lambda self: 'New')
    member_id = fields.Many2one(
        'pf.member', required=True, ondelete='restrict', tracking=True)
    member_code = fields.Char(related='member_id.member_code', store=True)
    date = fields.Date(
        string='Disbursement Date', required=True,
        default=fields.Date.context_today, tracking=True)
    amount = fields.Monetary(required=True, tracking=True)
    is_opening = fields.Boolean(
        string='Existing Loan (Opening)', tracking=True,
        help='The loan was given before this system was used. Enter what '
             'is still owed as the amount; no journal entry is made when it '
             'is recorded.')
    installment_amount = fields.Monetary(
        string='Monthly Installment', required=True, tracking=True)
    installment_count = fields.Integer(
        string='Installments', compute='_compute_installment_count')
    repayment_start = fields.Date(
        string='Repayment From', required=True, tracking=True,
        default=fields.Date.context_today,
        help='First payroll month the installment is deducted in.')
    reason = fields.Char(tracking=True)
    available_balance = fields.Monetary(
        related='member_id.available_balance', string='Available Balance')
    transaction_ids = fields.One2many('pf.transaction', 'loan_id')
    repaid_amount = fields.Monetary(compute='_compute_outstanding', store=True)
    outstanding = fields.Monetary(compute='_compute_outstanding', store=True)
    state = fields.Selection(
        [('draft', 'Draft'),
         ('approved', 'Approved'),
         ('disbursed', 'Running'),
         ('closed', 'Repaid')],
        default='draft', required=True, tracking=True)
    currency_id = fields.Many2one(related='member_id.currency_id')
    company_id = fields.Many2one(related='member_id.company_id', store=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'pf.loan') or 'New'
        return super().create(vals_list)

    @api.constrains('amount', 'installment_amount')
    def _check_amounts(self):
        for loan in self:
            if loan.amount <= 0 or loan.installment_amount <= 0:
                raise ValidationError(
                    'Loan amount and installment must be positive.')

    @api.depends('amount', 'installment_amount')
    def _compute_installment_count(self):
        for loan in self:
            loan.installment_count = (
                math.ceil(loan.amount / loan.installment_amount)
                if loan.installment_amount > 0 else 0)

    @api.depends('transaction_ids.loan_amount', 'transaction_ids.state',
                 'transaction_ids.entry_type')
    def _compute_outstanding(self):
        for loan in self:
            posted = loan.transaction_ids.filtered(
                lambda t: t.state == 'posted')
            loan.repaid_amount = -sum(posted.filtered(
                lambda t: t.entry_type == 'loan_repayment').mapped(
                'loan_amount'))
            loan.outstanding = sum(posted.mapped('loan_amount'))

    def action_approve(self):
        for loan in self:
            if loan.state != 'draft':
                continue
            if loan.member_id.state != 'active':
                raise UserError('Only active members can take a PF loan.')
            if (not loan.is_opening
                    and loan.amount > loan.member_id.available_balance):
                raise UserError(
                    'Loan (%s) exceeds the available PF balance (%s).'
                    % (loan.amount, loan.member_id.available_balance))
            loan.state = 'approved'

    def action_disburse(self):
        for loan in self:
            if loan.state != 'approved':
                raise UserError('Approve the loan before disbursing it.')
            self.env['pf.transaction'].create({
                'member_id': loan.member_id.id,
                'loan_id': loan.id,
                'date': loan.date,
                'entry_type': 'loan',
                'loan_amount': loan.amount,
                'description': loan.reason or 'PF loan %s' % loan.name,
                'source_ref': loan.name,
            })
            loan.state = 'disbursed'
        return True

    def action_reset_draft(self):
        for loan in self:
            if loan.transaction_ids.filtered(
                    lambda t: t.entry_type == 'loan_repayment'):
                raise UserError(
                    'Loan %s already has repayments; it cannot be reset.'
                    % loan.name)
            loan.transaction_ids.unlink()
            loan.state = 'draft'
        return True

    def _installment_due(self, date):
        """Installment to deduct in the payroll month of ``date``."""
        self.ensure_one()
        if (self.state != 'disbursed' or not date
                or self.repayment_start > date or self.outstanding <= 0):
            return 0.0
        return min(self.installment_amount, self.outstanding)

    def _register_repayment(self, amount, date, source_ref, description):
        """Book a repayment of ``amount`` and close the loan when settled."""
        self.ensure_one()
        txn = self.env['pf.transaction'].create({
            'member_id': self.member_id.id,
            'loan_id': self.id,
            'date': date,
            'entry_type': 'loan_repayment',
            'loan_amount': -amount,
            'description': description,
            'source_ref': source_ref,
        })
        if self.currency_id.is_zero(self.outstanding) or self.outstanding < 0:
            self.state = 'closed'
        return txn

    def _refresh_state(self):
        """Reopen / close loans after repayments were added or removed."""
        for loan in self.filtered(lambda l: l.state in ('disbursed', 'closed')):
            loan.state = ('closed' if loan.outstanding <= 0
                          else 'disbursed')
