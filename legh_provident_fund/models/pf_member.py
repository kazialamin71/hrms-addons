# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import UserError


class PfMember(models.Model):
    """A provident-fund account, one per participating employee.

    Members are identified by a unique ``member_code`` rather than a link to an
    ``hr.employee`` record, so the application stays portable across the
    organisation's separate Odoo instances. A payroll instance can push
    contributions by matching on this code.
    """
    _name = 'pf.member'
    _description = 'PF Member'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'member_code'

    member_code = fields.Char(
        string='Member Code', required=True, copy=False, index=True,
        default=lambda self: ('New'), tracking=True,
        help='Unique identifier used to map this member to payroll data '
             'coming from another instance.')
    name = fields.Char(required=True, tracking=True)
    designation = fields.Char(tracking=True)
    department = fields.Char(tracking=True)
    date_of_joining = fields.Date(
        string='Date of Joining', tracking=True,
        help='Organisation joining date. Drives the settlement tenure.')
    pf_start_date = fields.Date(string='PF Start Date', tracking=True)
    state = fields.Selection(
        [('draft', 'Draft'),
         ('active', 'Active'),
         ('settled', 'Settled'),
         ('left', 'Left')],
        default='draft', required=True, tracking=True)

    contribution_rate = fields.Float(
        string='Employee Rate (%)',
        default=lambda self: self._default_rate('employee_rate', 10.0),
        help='Employee monthly contribution as a percentage of basic salary.')
    employer_rate = fields.Float(
        string='Employer Rate (%)',
        default=lambda self: self._default_rate('employer_rate', 10.0),
        help='Employer monthly contribution as a percentage of basic salary.')

    opening_date = fields.Date(
        string='Opening As-of Date',
        help='Date the opening balances are stated as of.')
    opening_balance_own = fields.Monetary(string='Opening Own Balance')
    opening_balance_employer = fields.Monetary(string='Opening Employer Balance')
    opening_balance_profit = fields.Monetary(
        string='Opening Profit',
        help='All profit credited up to the opening date (kept apart from '
             'the contributions because settlement schemes pay profit at '
             'their own percentage).')
    opening_withdrawal = fields.Monetary(
        string='Withdrawn Before Opening',
        help='Permanent withdrawals already paid out before the opening '
             'date. Leave 0 if the own / employer amounts are already net '
             'of them.')
    opening_balance_total = fields.Monetary(
        string='Balance per Sheet',
        compute='_compute_opening_balance_total',
        help='Opening Own + Employer + Profit - Withdrawn, plus all Previous '
             'Years lines. Must equal the last closing balance of the old '
             'PF sheet.')

    currency_id = fields.Many2one(
        'res.currency', default=lambda self: self.env.company.currency_id)
    company_id = fields.Many2one(
        'res.company', default=lambda self: self.env.company)

    transaction_ids = fields.One2many('pf.transaction', 'member_id')
    year_ids = fields.One2many('pf.member.year', 'member_id')
    history_ids = fields.One2many(
        'pf.member.history', 'member_id', string='Previous Years',
        help='Year-by-year figures from the old PF sheet. They are posted to '
             'the ledger so each past year shows its own row.')
    withdrawal_ids = fields.One2many('pf.withdrawal', 'member_id')
    loan_ids = fields.One2many('pf.loan', 'member_id')
    loan_count = fields.Integer(compute='_compute_counts')
    settlement_id = fields.Many2one('pf.settlement', copy=False)

    transaction_count = fields.Integer(compute='_compute_counts')
    withdrawal_count = fields.Integer(compute='_compute_counts')

    # --- balances (stored so they can be listed / filtered / summed) ---
    contrib_own = fields.Monetary(compute='_compute_balances', store=True)
    contrib_employer = fields.Monetary(compute='_compute_balances', store=True)
    total_own = fields.Monetary(
        string='Total Own', compute='_compute_balances', store=True)
    total_employer = fields.Monetary(
        string='Total Employer', compute='_compute_balances', store=True)
    total_profit = fields.Monetary(
        string='Total Profit', compute='_compute_balances', store=True)
    total_withdrawal = fields.Monetary(
        string='Total Withdrawn', compute='_compute_balances', store=True)
    current_balance = fields.Monetary(
        string='Current Balance', compute='_compute_balances', store=True)
    loan_outstanding = fields.Monetary(
        string='Loan Outstanding', compute='_compute_balances', store=True,
        help='Loan taken against the PF balance and not yet repaid.')
    available_balance = fields.Monetary(
        string='Available Balance', compute='_compute_balances', store=True,
        help='Current balance less the outstanding loan: the most that can '
             'be withdrawn or lent now.')
    tenure_years = fields.Float(
        string='Tenure (years)', compute='_compute_tenure')

    _member_code_uniq = models.Constraint(
        'unique(member_code, company_id)',
        'The member code must be unique.')

    @api.model
    def _default_rate(self, key, fallback):
        return float(self.env['ir.config_parameter'].sudo().get_param(
            'legh_provident_fund.%s' % key, fallback))

    @api.depends('transaction_ids.state', 'transaction_ids.own_amount',
                 'transaction_ids.employer_amount',
                 'transaction_ids.profit_amount',
                 'transaction_ids.withdrawal_amount',
                 'transaction_ids.loan_amount')
    def _compute_balances(self):
        """Balances derive purely from posted transactions.

        The opening balance is itself an ``opening`` transaction (created on
        activation), so ``total_own`` / ``total_employer`` already include it.
        """
        for member in self:
            posted = member.transaction_ids.filtered(
                lambda t: t.state == 'posted')
            member.total_own = sum(posted.mapped('own_amount'))
            member.total_employer = sum(posted.mapped('employer_amount'))
            member.contrib_own = sum(posted.filtered(
                lambda t: t.entry_type == 'contribution').mapped('own_amount'))
            member.contrib_employer = sum(posted.filtered(
                lambda t: t.entry_type == 'contribution').mapped(
                    'employer_amount'))
            member.total_profit = sum(posted.mapped('profit_amount'))
            member.total_withdrawal = sum(posted.mapped('withdrawal_amount'))
            member.current_balance = (
                member.total_own + member.total_employer
                + member.total_profit - member.total_withdrawal)
            member.loan_outstanding = sum(posted.mapped('loan_amount'))
            member.available_balance = (
                member.current_balance - member.loan_outstanding)

    @api.depends('transaction_ids', 'withdrawal_ids', 'loan_ids')
    def _compute_counts(self):
        for member in self:
            member.transaction_count = len(member.transaction_ids)
            member.withdrawal_count = len(member.withdrawal_ids)
            member.loan_count = len(member.loan_ids)

    @api.depends('date_of_joining', 'pf_start_date', 'state',
                 'settlement_id.settlement_date')
    def _compute_tenure(self):
        for member in self:
            member.tenure_years = member._tenure_on(
                fields.Date.context_today(self))

    def _tenure_on(self, end_date):
        """Years of service between joining and ``end_date`` (settlement date)."""
        self.ensure_one()
        start = self.date_of_joining or self.pf_start_date
        if not start or not end_date:
            return 0.0
        if self.settlement_id and self.settlement_id.settlement_date:
            end_date = self.settlement_id.settlement_date
        return round((end_date - start).days / 365.25, 2)

    # --- lifecycle ---
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('member_code') or vals['member_code'] == 'New':
                vals['member_code'] = self.env['ir.sequence'].next_by_code(
                    'pf.member') or 'New'
        return super().create(vals_list)

    _OPENING_FIELDS = ('opening_date', 'opening_balance_own',
                       'opening_balance_employer', 'opening_balance_profit',
                       'opening_withdrawal')

    def write(self, vals):
        res = super().write(vals)
        if any(f in vals for f in self._OPENING_FIELDS):
            # Opening entered/corrected after activation: keep the ledger in
            # step instead of waiting for a re-activation.
            for member in self.filtered(lambda m: m.state == 'active'):
                member._create_opening_transaction()
                member._rebuild_years()
        return res

    @api.depends('opening_balance_own', 'opening_balance_employer',
                 'opening_balance_profit', 'opening_withdrawal',
                 'history_ids.own_contribution',
                 'history_ids.employer_contribution',
                 'history_ids.profit', 'history_ids.withdrawal')
    def _compute_opening_balance_total(self):
        """Opening fields plus every previous-year line: must equal the
        last closing balance on the old sheet."""
        for member in self:
            history = member.history_ids
            member.opening_balance_total = (
                member.opening_balance_own + member.opening_balance_employer
                + member.opening_balance_profit - member.opening_withdrawal
                + sum(history.mapped('own_contribution'))
                + sum(history.mapped('employer_contribution'))
                + sum(history.mapped('profit'))
                - sum(history.mapped('withdrawal')))

    def action_activate(self):
        for member in self:
            if member.state != 'draft':
                continue
            member._create_opening_transaction()
            member.state = 'active'
            member._sync_history_ledger()
            member._rebuild_years()
        return True

    def _sync_history_ledger(self):
        """Re-post the previous-year sheet lines as ledger transactions."""
        Txn = self.env['pf.transaction']
        today = fields.Date.context_today(self)
        for member in self.filtered(lambda m: m.state == 'active'):
            member.transaction_ids.filtered('history_id').unlink()
            vals = []
            for line in member.history_ids.sorted('year_start'):
                fy = line.fiscal_year_id
                if fy.state == 'open' and fy.date_end < today:
                    # The sheet already gave this year's profit: close the
                    # year so a profit run cannot add it a second time.
                    fy.state = 'closed'
                vals += line._ledger_transaction_vals()
            Txn.create(vals)
            # The opening entry is the balance before the first sheet year.
            member._create_opening_transaction()
            member._rebuild_years()

    def _create_opening_transaction(self):
        """Materialise the opening balances as a single ``opening`` entry."""
        self.ensure_one()
        Txn = self.env['pf.transaction']
        existing = Txn.search([
            ('member_id', '=', self.id), ('entry_type', '=', 'opening')])
        date = (self.opening_date or self.pf_start_date
                or self.date_of_joining or fields.Date.context_today(self))
        if self.history_ids:
            # Balance brought into the first year typed from the old sheet.
            date = min(self.history_ids.mapped('fiscal_year_id.date_start'))
        if not (self.opening_balance_own or self.opening_balance_employer
                or self.opening_balance_profit or self.opening_withdrawal):
            # Opening cleared after Reset to Draft: drop the old entry.
            existing.unlink()
            return
        if existing:
            # Re-activated after Reset to Draft: keep the ledger in step with
            # the corrected opening balance instead of the first one.
            existing[1:].unlink()
            existing[:1].write(self._opening_transaction_amounts(date))
            return
        Txn.create(dict(
            self._opening_transaction_amounts(date),
            member_id=self.id,
            entry_type='opening',
            description='Opening balance',
            source_ref='OPENING',
        ))

    def _opening_transaction_amounts(self, date):
        self.ensure_one()
        return {
            'date': date,
            'own_amount': self.opening_balance_own,
            'employer_amount': self.opening_balance_employer,
            'profit_amount': self.opening_balance_profit,
            'withdrawal_amount': self.opening_withdrawal,
        }

    def action_set_left(self):
        self.write({'state': 'left'})

    def action_reset_draft(self):
        self.write({'state': 'draft'})

    def action_rebuild_ledger(self):
        self._rebuild_years()
        return True

    def _opening_balance_for(self, fy):
        """Balance a member carries into fiscal year ``fy``.

        Everything posted before the year starts, plus any ``opening`` entry
        dated within the year (opening always counts as pre-year money).
        """
        return self._balance_carried_into(fy.date_start, fy.date_end)

    def _balance_carried_into(self, date_start, date_end):
        """Balance carried into the period ``date_start``..``date_end``
        (a fiscal year or a half of it): everything posted before it starts
        plus any ``opening`` entry dated inside it."""
        self.ensure_one()
        posted = self.transaction_ids.filtered(lambda t: t.state == 'posted')
        carried = posted.filtered(lambda t: (
            t.date < date_start
            or (t.entry_type == 'opening'
                and date_start <= t.date <= date_end)))
        return sum(t.own_amount + t.employer_amount + t.profit_amount
                   - t.withdrawal_amount for t in carried)

    def _rebuild_years(self):
        """Rebuild the per-year ledger statement rows from transactions."""
        MemberYear = self.env['pf.member.year']
        FiscalYear = self.env['pf.fiscal.year']
        for member in self:
            member.year_ids.unlink()
            posted = member.transaction_ids.filtered(
                lambda t: t.state == 'posted')
            fys = FiscalYear.search([], order='date_start')
            relevant = fys.filtered(lambda fy: any(
                fy.date_start <= t.date <= fy.date_end for t in posted))
            for fy in relevant:
                # movements exclude the opening entry (it is pre-year money)
                year_txns = posted.filtered(lambda t: (
                    fy.date_start <= t.date <= fy.date_end
                    and t.entry_type != 'opening'))
                own = sum(year_txns.mapped('own_amount'))
                emp = sum(year_txns.mapped('employer_amount'))
                profit = sum(year_txns.mapped('profit_amount'))
                wd = sum(year_txns.mapped('withdrawal_amount'))
                opening_bal = member._opening_balance_for(fy)
                closing = opening_bal + own + emp + profit - wd
                MemberYear.create({
                    'member_id': member.id,
                    'fiscal_year_id': fy.id,
                    'opening_balance': opening_bal,
                    'own_contribution': own,
                    'employer_contribution': emp,
                    'profit': profit,
                    'withdrawal': wd,
                    'closing_balance': closing,
                })
        return True

    def action_open_transactions(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Transactions',
            'res_model': 'pf.transaction',
            'view_mode': 'list,form',
            'domain': [('member_id', '=', self.id)],
            'context': {'default_member_id': self.id},
        }

    def action_open_loans(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'PF Loans',
            'res_model': 'pf.loan',
            'view_mode': 'list,form',
            'domain': [('member_id', '=', self.id)],
            'context': {'default_member_id': self.id},
        }

    def action_open_withdrawals(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Withdrawals',
            'res_model': 'pf.withdrawal',
            'view_mode': 'list,form',
            'domain': [('member_id', '=', self.id)],
            'context': {'default_member_id': self.id},
        }

    def action_open_settlement(self):
        self.ensure_one()
        if self.settlement_id:
            return {
                'type': 'ir.actions.act_window',
                'res_model': 'pf.settlement',
                'res_id': self.settlement_id.id,
                'view_mode': 'form',
            }
        return {
            'type': 'ir.actions.act_window',
            'name': 'Settle PF',
            'res_model': 'pf.settlement',
            'view_mode': 'form',
            'target': 'current',
            'context': {'default_member_id': self.id},
        }

    def _post_contribution(self, date, basic, own_amount, employer_amount,
                           source_ref=False, description=False):
        """Create a posted contribution transaction (idempotent on source_ref)."""
        self.ensure_one()
        Txn = self.env['pf.transaction']
        if source_ref:
            existing = Txn.search([
                ('member_id', '=', self.id),
                ('source_ref', '=', source_ref),
                ('entry_type', '=', 'contribution'),
            ], limit=1)
            if existing:
                return existing
        return Txn.create({
            'member_id': self.id,
            'date': date,
            'entry_type': 'contribution',
            'basic_salary': basic,
            'own_amount': own_amount,
            'employer_amount': employer_amount,
            'source_ref': source_ref or False,
            'description': description or 'Monthly contribution',
        })
