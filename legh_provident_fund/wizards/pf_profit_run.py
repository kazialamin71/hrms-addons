# -*- coding: utf-8 -*-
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
    profit_rate = fields.Float(
        string='Profit Rate (%)', required=True,
        help='Applied to each member opening balance for the year. '
             'Editable for this run.')
    force_regenerate = fields.Boolean(
        string='Recompute if already generated',
        help='Delete previously generated profit for this year and redo it.')

    @api.onchange('fiscal_year_id')
    def _onchange_fiscal_year_id(self):
        if self.fiscal_year_id:
            self.profit_rate = self.fiscal_year_id.profit_rate

    def action_generate(self):
        self.ensure_one()
        fy = self.fiscal_year_id
        if fy.state == 'closed':
            raise UserError('This fiscal year is closed.')
        source_ref = 'PROFIT/%s' % fy.name
        members = self.env['pf.member'].search([('state', '=', 'active')])

        # Remove prior profit for this year if regenerating.
        if self.force_regenerate:
            self.env['pf.transaction'].search([
                ('source_ref', '=', source_ref),
                ('entry_type', '=', 'profit'),
            ]).unlink()

        # Store the rate actually used on the fiscal year for the record.
        fy.profit_rate = self.profit_rate

        Txn = self.env['pf.transaction']
        created = 0
        for member in members:
            existing = Txn.search([
                ('member_id', '=', member.id),
                ('source_ref', '=', source_ref),
                ('entry_type', '=', 'profit'),
            ], limit=1)
            if existing:
                continue
            opening = member._opening_balance_for(fy)
            profit = round(opening * (self.profit_rate / 100.0), 2)
            if profit <= 0:
                continue
            Txn.create({
                'member_id': member.id,
                'date': fy.date_end,
                'entry_type': 'profit',
                'profit_amount': profit,
                'description': 'Yearly profit @ %s%% on opening %s' % (
                    self.profit_rate, opening),
                'source_ref': source_ref,
            })
            created += 1

        members._rebuild_years()
        fy.state = 'profit_generated'
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Profit generated',
                'message': 'Profit posted for %s member(s) in %s.' % (
                    created, fy.name),
                'sticky': False,
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
