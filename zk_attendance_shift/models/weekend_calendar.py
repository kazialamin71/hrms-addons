# -*- coding: utf-8 -*-
from odoo import fields, models, api
from odoo.exceptions import ValidationError


class ZkWeekendDay(models.Model):
    _name = 'zk.weekend.day'
    _description = 'Specific Weekend Day'
    _order = 'date desc'

    date = fields.Date(required=True, index=True)
    company_id = fields.Many2one(
        'res.company',
        required=True,
        default=lambda self: self.env.company,
    )
    name = fields.Char(string='Note', help='Optional label, e.g. "Week 2 Sunday off"')

    _sql_constraints = [
        ('unique_date_company', 'unique(date, company_id)', 'A weekend day for this date already exists for the company.'),
    ]
