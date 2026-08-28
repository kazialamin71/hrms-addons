# -*- coding: utf-8 -*-
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class PfFiscalYear(models.Model):
    """Organisation PF fiscal year (default July - June).

    A fiscal year carries the *profit rate* used when profit is generated.
    The rate is always user-entered per year (5% is only a pre-fill default);
    it is never hard-coded.
    """
    _name = 'pf.fiscal.year'
    _description = 'PF Fiscal Year'
    _order = 'date_start desc'

    name = fields.Char(required=True, help='e.g. 2025-2026')
    date_start = fields.Date(required=True)
    date_end = fields.Date(required=True)
    profit_rate = fields.Float(
        string='Profit Rate (%)',
        help='Yearly profit rate applied to each member opening balance. '
             'Enter the rate agreed for this year (defaults to the configured '
             'value, but is freely editable).')
    state = fields.Selection(
        [('open', 'Open'),
         ('profit_generated', 'Profit Generated'),
         ('closed', 'Closed')],
        default='open', required=True)
    company_id = fields.Many2one(
        'res.company', default=lambda self: self.env.company)

    _sql_constraints = [
        ('name_uniq', 'unique(name, company_id)',
         'A fiscal year with this name already exists.'),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        default_rate = float(self.env['ir.config_parameter'].sudo().get_param(
            'legh_provident_fund.default_profit_rate', 5.0))
        for vals in vals_list:
            if not vals.get('profit_rate'):
                vals['profit_rate'] = default_rate
        return super().create(vals_list)

    @api.constrains('date_start', 'date_end')
    def _check_dates(self):
        for fy in self:
            if fy.date_end <= fy.date_start:
                raise ValidationError(
                    'Fiscal year end date must be after the start date.')

    @api.model
    def _get_or_create_for_date(self, date):
        """Return the fiscal year covering ``date``, creating it if missing.

        Boundaries come from the configured PF fiscal-year start month so
        contributions can be recorded without pre-creating years by hand.
        """
        if not date:
            return self.browse()
        fy = self.search([
            ('date_start', '<=', date), ('date_end', '>=', date),
            ('company_id', '=', self.env.company.id),
        ], limit=1)
        if fy:
            return fy
        start_month = int(self.env['ir.config_parameter'].sudo().get_param(
            'legh_provident_fund.fiscal_year_start_month', 7))
        # Determine the year in which the fiscal year starts.
        start_year = date.year if date.month >= start_month else date.year - 1
        date_start = fields.Date.to_date('%04d-%02d-01' % (start_year, start_month))
        date_end = date_start + relativedelta(years=1, days=-1)
        name = '%s-%s' % (start_year, start_year + 1)
        return self.create({
            'name': name,
            'date_start': date_start,
            'date_end': date_end,
        })
