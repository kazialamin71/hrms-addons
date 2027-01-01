# -*- coding: utf-8 -*-
{
    'name': 'Provident Fund - Payroll & Accounting',
    'version': '19.0.1.0.0',
    'category': 'Human Resources/Provident Fund',
    'summary': 'Post PF contributions and loan installments from payroll '
               'batches, and journal entries for PF payouts.',
    'description': """
Links the Provident Fund application to payroll and accounting:

* PF members are linked to employees ("Create PF Members" on employees).
* Closing a payslip batch posts each employee's PF contribution (own share
  = CPF (11) - P. Fund (9), employer share = P. Fund (9)) and PF loan
  installment (CPF Loan (13)) to the PF ledger; setting the batch back to
  draft removes them.
* Salary rules can read the running loan installment with
  ``employee.pf_loan_installment(payslip.date_to)``.
* Withdrawals, loan disbursements and settlements create a journal entry
  (Dr Provident Fund (CPF) / Cr bank). Opening balances and profit are
  ledger-only.
""",
    'author': 'LEGH',
    'license': 'LGPL-3',
    'depends': ['legh_provident_fund', 'hr_payroll_account_community'],
    'data': [
        'data/hr_salary_rule_data.xml',
        'views/res_config_settings_views.xml',
        'views/pf_member_views.xml',
        'views/pf_payout_views.xml',
        'views/hr_employee_views.xml',
        'data/pf_duplicate_cleanup.xml',
    ],
    'installable': True,
    'application': False,
}
