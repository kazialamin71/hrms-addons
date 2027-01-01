# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import UserError


class PfSettlement(models.Model):
    """Final settlement of a member's PF account on exit.

    The payout is driven by a :class:`pf.settlement.scheme`. Members whose
    tenure is below the configured threshold (default 3 years) default to the
    "Own Contribution Only" scheme, but any scheme can be chosen. Withdrawals
    already taken are netted out of the payout, and confirming the settlement
    zeroes the account.
    """
    _name = 'pf.settlement'
    _description = 'PF Settlement'
    _inherit = ['mail.thread']
    _order = 'settlement_date desc, id desc'

    name = fields.Char(
        string='Reference', required=True, copy=False, readonly=True,
        default=lambda self: 'New')
    member_id = fields.Many2one(
        'pf.member', required=True, ondelete='restrict', tracking=True)
    member_code = fields.Char(related='member_id.member_code', store=True)
    designation = fields.Char(related='member_id.designation')
    settlement_date = fields.Date(
        required=True, default=fields.Date.context_today, tracking=True)
    scheme_id = fields.Many2one(
        'pf.settlement.scheme', string='Settlement Scheme',
        required=True, tracking=True)
    tenure_years = fields.Float(
        string='Tenure (years)', compute='_compute_tenure', store=True)

    # snapshot of the member's lifetime totals
    own_total = fields.Monetary(compute='_compute_amounts', store=True)
    employer_total = fields.Monetary(compute='_compute_amounts', store=True)
    profit_total = fields.Monetary(compute='_compute_amounts', store=True)
    withdrawal_total = fields.Monetary(compute='_compute_amounts', store=True)
    balance_before = fields.Monetary(
        string='Balance Before', compute='_compute_amounts', store=True)

    own_payable = fields.Monetary(compute='_compute_amounts', store=True)
    employer_payable = fields.Monetary(compute='_compute_amounts', store=True)
    profit_payable = fields.Monetary(compute='_compute_amounts', store=True)
    loan_recovered = fields.Monetary(
        string='Loan Recovered', compute='_compute_amounts', store=True,
        help='Outstanding PF loan recovered out of the payout.')
    net_payable = fields.Monetary(
        string='Net Payable', compute='_compute_amounts', store=True)
    forfeited_amount = fields.Monetary(
        string='Forfeited', compute='_compute_amounts', store=True)

    transaction_id = fields.Many2one('pf.transaction', copy=False, readonly=True)
    state = fields.Selection(
        [('draft', 'Draft'),
         ('confirmed', 'Confirmed'),
         ('paid', 'Paid')],
        default='draft', required=True, tracking=True)

    currency_id = fields.Many2one(related='member_id.currency_id')
    company_id = fields.Many2one(related='member_id.company_id', store=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'pf.settlement') or 'New'
        return super().create(vals_list)

    @api.depends('member_id', 'settlement_date')
    def _compute_tenure(self):
        for stl in self:
            if stl.member_id:
                stl.tenure_years = stl.member_id._tenure_on(
                    stl.settlement_date or fields.Date.context_today(self))
            else:
                stl.tenure_years = 0.0

    @api.depends('member_id', 'scheme_id', 'scheme_id.own_pct',
                 'scheme_id.employer_pct', 'scheme_id.profit_pct',
                 'member_id.total_own', 'member_id.total_employer',
                 'member_id.total_profit',
                 'member_id.transaction_ids.entry_type',
                 'member_id.transaction_ids.withdrawal_amount',
                 'member_id.transaction_ids.loan_amount',
                 'member_id.transaction_ids.state')
    def _compute_amounts(self):
        for stl in self:
            member = stl.member_id
            # Only withdrawals taken *before* settlement net out of the payout;
            # the settlement's own zeroing entry must not corrupt the snapshot.
            prior_wd = sum(member.transaction_ids.filtered(
                lambda t: t.state == 'posted'
                and t.entry_type in ('withdrawal', 'opening')).mapped(
                    'withdrawal_amount'))
            stl.own_total = member.total_own
            stl.employer_total = member.total_employer
            stl.profit_total = member.total_profit
            stl.withdrawal_total = prior_wd
            stl.balance_before = (member.total_own + member.total_employer
                                  + member.total_profit - prior_wd)
            scheme = stl.scheme_id
            stl.own_payable = member.total_own * (scheme.own_pct / 100.0)
            stl.employer_payable = (
                member.total_employer * (scheme.employer_pct / 100.0))
            stl.profit_payable = (
                member.total_profit * (scheme.profit_pct / 100.0))
            net = (stl.own_payable + stl.employer_payable
                   + stl.profit_payable - prior_wd)
            # A loan still owed is recovered from what the member gets
            # (the settlement's own recovery entry is excluded, as above).
            loan_out = sum(member.transaction_ids.filtered(
                lambda t: t.state == 'posted'
                and t.source_ref != stl.name).mapped('loan_amount'))
            stl.loan_recovered = min(max(loan_out, 0.0), max(net, 0.0))
            stl.net_payable = max(net - stl.loan_recovered, 0.0)
            stl.forfeited_amount = (stl.balance_before - stl.net_payable
                                    - stl.loan_recovered)

    @api.onchange('member_id')
    def _onchange_member_id(self):
        """Suggest the scheme based on tenure vs the configured threshold."""
        if not self.member_id:
            return
        threshold = float(self.env['ir.config_parameter'].sudo().get_param(
            'legh_provident_fund.settlement_min_years', 3.0))
        tenure = self.member_id._tenure_on(
            self.settlement_date or fields.Date.context_today(self))
        if tenure < threshold:
            scheme = self.env.ref(
                'legh_provident_fund.pf_scheme_own_only',
                raise_if_not_found=False)
        else:
            scheme = self.env.ref(
                'legh_provident_fund.pf_scheme_full',
                raise_if_not_found=False)
        if scheme:
            self.scheme_id = scheme.id

    def action_confirm(self):
        for stl in self:
            if stl.state != 'draft':
                continue
            if stl.member_id.state != 'active':
                raise UserError(
                    'Only an active member can be settled.')
            stl.state = 'confirmed'

    def action_pay(self):
        for stl in self:
            if stl.state != 'confirmed':
                raise UserError('Confirm the settlement before paying.')
            balance = stl.member_id.current_balance
            if stl.loan_recovered:
                remaining = stl.loan_recovered
                for loan in stl.member_id.loan_ids.filtered(
                        lambda l: l.state == 'disbursed').sorted('date'):
                    part = min(remaining, loan.outstanding)
                    if part > 0:
                        loan._register_repayment(
                            part, stl.settlement_date, stl.name,
                            'Recovered from PF settlement %s' % stl.name)
                        remaining -= part
            txn = self.env['pf.transaction'].create({
                'member_id': stl.member_id.id,
                'date': stl.settlement_date,
                'entry_type': 'settlement',
                'withdrawal_amount': balance,
                'description': 'PF Settlement %s (paid %s, scheme %s)' % (
                    stl.name, stl.net_payable, stl.scheme_id.name),
                'source_ref': stl.name,
            })
            stl.transaction_id = txn.id
            stl.state = 'paid'
            stl.member_id.settlement_id = stl.id
            stl.member_id.state = 'settled'
            stl.member_id._rebuild_years()

    def action_reset_draft(self):
        for stl in self:
            if stl.transaction_id:
                stl.transaction_id.unlink()
            recovered = self.env['pf.transaction'].search([
                ('member_id', '=', stl.member_id.id),
                ('source_ref', '=', stl.name),
                ('entry_type', '=', 'loan_repayment')])
            loans = recovered.loan_id
            recovered.unlink()
            loans._refresh_state()
            if stl.member_id.settlement_id == stl:
                stl.member_id.settlement_id = False
            if stl.member_id.state == 'settled':
                stl.member_id.state = 'active'
            stl.member_id._rebuild_years()
            stl.state = 'draft'

    def action_print_voucher(self):
        return self.env.ref(
            'legh_provident_fund.action_report_pf_settlement').report_action(self)
