# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    pf_employee_rate = fields.Float(
        string='Default Employee Rate (%)',
        config_parameter='legh_provident_fund.employee_rate', default=10.0)
    pf_employer_rate = fields.Float(
        string='Default Employer Rate (%)',
        config_parameter='legh_provident_fund.employer_rate', default=10.0)
    pf_default_profit_rate = fields.Float(
        string='Default Profit Rate (%)',
        config_parameter='legh_provident_fund.default_profit_rate', default=5.0)
    pf_fiscal_year_start_month = fields.Integer(
        string='Fiscal Year Start Month',
        config_parameter='legh_provident_fund.fiscal_year_start_month',
        default=7)
    pf_settlement_min_years = fields.Float(
        string='Settlement Minimum Tenure (years)',
        config_parameter='legh_provident_fund.settlement_min_years', default=3.0)
    pf_api_token = fields.Char(
        string='Inbound API Token',
        config_parameter='legh_provident_fund.api_token',
        help='Shared secret a payroll instance must send to push '
             'contributions to /pf/api/contributions.')
