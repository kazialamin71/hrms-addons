# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class PfWithdrawal(models.Model):
    """A "fund giving" against a member's balance (permanent deduction)."""
    _name = 'pf.withdrawal'
    _description = 'PF Withdrawal'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'

    name = fields.Char(
        string='Reference', required=True, copy=False, readonly=True,
        default=lambda self: 'New')
    member_id = fields.Many2one(
        'pf.member', required=True, ondelete='restrict', tracking=True)
    member_code = fields.Char(related='member_id.member_code', store=True)
    date = fields.Date(
        required=True, default=fields.Date.context_today, tracking=True)
    amount = fields.Monetary(required=True, tracking=True)
    reason = fields.Char(tracking=True)
    current_balance = fields.Monetary(
        related='member_id.current_balance', string='Balance Before')
    available_balance = fields.Monetary(
        related='member_id.available_balance', string='Available Balance')
    transaction_id = fields.Many2one('pf.transaction', copy=False, readonly=True)
    state = fields.Selection(
        [('draft', 'Draft'),
         ('approved', 'Approved'),
         ('paid', 'Paid')],
        default='draft', required=True, tracking=True)

    currency_id = fields.Many2one(related='member_id.currency_id')
    company_id = fields.Many2one(related='member_id.company_id', store=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'pf.withdrawal') or 'New'
        return super().create(vals_list)

    @api.constrains('amount')
    def _check_amount(self):
        for wd in self:
            if wd.amount <= 0:
                raise ValidationError('Withdrawal amount must be positive.')

    def action_approve(self):
        for wd in self:
            if wd.member_id.state != 'active':
                raise UserError('Only active members can withdraw.')
            if wd.amount > wd.member_id.available_balance:
                raise UserError(
                    'Withdrawal (%s) exceeds the available balance (%s: '
                    'current balance less outstanding loan).'
                    % (wd.amount, wd.member_id.available_balance))
            wd.state = 'approved'

    def action_pay(self):
        for wd in self:
            if wd.state != 'approved':
                raise UserError('Approve the withdrawal before paying.')
            if wd.amount > wd.member_id.available_balance:
                raise UserError(
                    'Withdrawal (%s) exceeds the available balance (%s: '
                    'current balance less outstanding loan).'
                    % (wd.amount, wd.member_id.available_balance))
            txn = self.env['pf.transaction'].create({
                'member_id': wd.member_id.id,
                'date': wd.date,
                'entry_type': 'withdrawal',
                'withdrawal_amount': wd.amount,
                'description': wd.reason or wd.name,
                'source_ref': wd.name,
            })
            wd.transaction_id = txn.id
            wd.state = 'paid'
            wd.member_id._rebuild_years()

    def action_reset_draft(self):
        for wd in self:
            if wd.transaction_id:
                wd.transaction_id.unlink()
                wd.member_id._rebuild_years()
            wd.state = 'draft'
