# -*- coding: utf-8 -*-
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import UserError


class PfProfitRun(models.TransientModel):
    """Generate yearly profit for every active member of a fiscal year.

    Profit = ``profit_rate`` x the member's *opening balance* for that fiscal
    year. The rate is user-entered here (pre-filled from the fiscal year, which
    itself defaults to the configured rate) and can differ every year.
    """
    _name = 'pf.profit.run'
    _description = 'PF Profit Generation'

    fiscal_year_id = fields.Many2one(
        'pf.fiscal.year', string='Fiscal Year', required=True)
    period = fields.Selection(
        [('year', 'Full Year'),
         ('h1', 'First Half-Year'),
         ('h2', 'Second Half-Year')],
        string='Profit Period', required=True, default='year',
        help='Give profit once a year, or twice (once per half-year). The '
             'rate entered is the rate for the chosen period.')
    date_start = fields.Date(compute='_compute_period_dates')
    date_end = fields.Date(compute='_compute_period_dates')
    profit_rate = fields.Float(
        string='Profit Rate (%)', required=True,
        help='Applied to each member opening balance for the year. '
             'Editable for this run.')
    force_regenerate = fields.Boolean(
        string='Recompute if already generated',
        help='Delete previously generated profit for this year and redo it.')

    @api.depends('fiscal_year_id', 'period')
    def _compute_period_dates(self):
        for run in self:
            fy = run.fiscal_year_id
            if not fy:
                run.date_start = run.date_end = False
                continue
            mid = fy.date_start + relativedelta(months=6)
            if run.period == 'h1':
                run.date_start, run.date_end = fy.date_start, mid - relativedelta(days=1)
            elif run.period == 'h2':
                run.date_start, run.date_end = mid, fy.date_end
            else:
                run.date_start, run.date_end = fy.date_start, fy.date_end

    @api.onchange('fiscal_year_id')
    def _onchange_fiscal_year_id(self):
        if self.fiscal_year_id:
            self.profit_rate = self.fiscal_year_id.profit_rate

    def action_generate(self):
        self.ensure_one()
        fy = self.fiscal_year_id
        if fy.state == 'closed':
            raise UserError('This fiscal year is closed.')
        Txn = self.env['pf.transaction']
        year_ref = 'PROFIT/%s' % fy.name
        half_refs = ['%s/H1' % year_ref, '%s/H2' % year_ref]
        source_ref = (year_ref if self.period == 'year'
                      else '%s/%s' % (year_ref, self.period.upper()))
        # A year gets profit either once (full year) or per half, not both.
        other_refs = half_refs if self.period == 'year' else [year_ref]
        if Txn.search_count([('source_ref', 'in', other_refs),
                             ('entry_type', '=', 'profit')]):
            raise UserError(
                'Profit for %s was already given %s. Delete those profit '
                'transactions first (reference %s) before giving it %s.' % (
                    fy.name,
                    'per half-year' if self.period == 'year'
                    else 'for the full year',
                    ' / '.join(other_refs),
                    'for the full year' if self.period == 'year'
                    else 'per half-year'))
        members = self.env['pf.member'].search([('state', '=', 'active')])

        # Remove prior profit for this period if regenerating.
        if self.force_regenerate:
            Txn.search([
                ('source_ref', '=', source_ref),
                ('entry_type', '=', 'profit'),
            ]).unlink()

        # Store the rate actually used on the fiscal year for the record.
        fy.profit_rate = self.profit_rate
        period_label = dict(self._fields['period'].selection)[self.period]
        created = 0
        for member in members:
            existing = Txn.search([
                ('member_id', '=', member.id),
                ('source_ref', '=', source_ref),
                ('entry_type', '=', 'profit'),
            ], limit=1)
            if existing:
                continue
            opening = member._balance_carried_into(
                self.date_start, self.date_end)
            profit = round(opening * (self.profit_rate / 100.0), 2)
            if profit <= 0:
                continue
            Txn.create({
                'member_id': member.id,
                'date': self.date_end,
                'entry_type': 'profit',
                'profit_amount': profit,
                'description': '%s profit %s @ %s%% on opening %s' % (
                    period_label, fy.name, self.profit_rate, opening),
                'source_ref': source_ref,
            })
            created += 1

        members._rebuild_years()
        if self.period in ('year', 'h2'):
            fy.state = 'profit_generated'
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Profit generated',
                'message': '%s profit posted for %s member(s) in %s.' % (
                    period_label, created, fy.name),
                'sticky': False,
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
