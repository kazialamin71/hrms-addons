# -*- coding: utf-8 -*-
{
    'name': 'Provident Fund Management',
    'version': '19.0.1.0.0',
    'category': 'Human Resources/Provident Fund',
    'summary': 'Manage employee provident fund: contributions, profit, '
               'withdrawals, yearly ledger and settlement',
    'description': """
Provident Fund Management
=========================
A self-contained application to manage the organisation's provident fund.

Features
--------
* PF members keyed by a unique member code (portable across Odoo instances).
* Opening balance, monthly employee & employer contributions (default 10%).
* Yearly profit generation on the opening balance (user-entered rate).
* Per-year PF ledger / statement per member and for the whole organisation.
* Withdrawals ("fund giving") that deduct from the balance.
* Configurable settlement schemes (own only / 75% of both / 100% of both, ...).
* Inbound contribution import API for a payroll instance to push data later.
""",
    'author': 'LEGH',
    'website': 'https://www.example.com',
    'license': 'LGPL-3',
    'depends': ['base', 'mail'],
    'data': [
        'security/pf_security.xml',
        'security/ir.model.access.csv',
        'data/ir_sequence_data.xml',
        'data/pf_settlement_scheme_data.xml',
        'wizards/pf_profit_run_views.xml',
        'wizards/pf_contribution_import_views.xml',
        'views/pf_fiscal_year_views.xml',
        'views/pf_member_views.xml',
        'views/pf_transaction_views.xml',
        'views/pf_member_year_views.xml',
        'views/pf_withdrawal_views.xml',
        'views/pf_loan_views.xml',
        'views/pf_settlement_scheme_views.xml',
        'views/pf_settlement_views.xml',
        'views/res_config_settings_views.xml',
        'reports/pf_report_actions.xml',
        'reports/pf_ledger_report_templates.xml',
        'reports/pf_ledger_monthly_templates.xml',
        'reports/pf_settlement_report_templates.xml',
        'views/pf_menus.xml',
    ],
    'application': True,
    'installable': True,
}
