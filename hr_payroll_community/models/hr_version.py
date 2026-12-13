# -*- coding: utf-8 -*-
#############################################################################
#    A part of Open HRMS Project <https://www.openhrms.com>
#
#    Cybrosys Technologies Pvt. Ltd.
#
#    Copyright (C) 2025-TODAY Cybrosys Technologies(<https://www.cybrosys.com>)
#    Author: Cybrosys Techno Solutions(<https://www.cybrosys.com>)
#
#    You can modify it under the terms of the GNU LESSER
#    GENERAL PUBLIC LICENSE (LGPL v3), Version 3.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU LESSER GENERAL PUBLIC LICENSE (LGPL v3) for more details.
#
#    You should have received a copy of the GNU LESSER GENERAL PUBLIC LICENSE
#    (LGPL v3) along with this program.
#    If not, see <http://www.gnu.org/licenses/>.
#
#############################################################################
from odoo import api, fields, models


class HrContract(models.Model):
    """
    Employee contract based on the visa, work permits
    allows to configure different Salary structure
    """
    _inherit = 'hr.version'

    struct_id = fields.Many2one('hr.payroll.structure',
                                string='Salary Structure',
                                help="Choose Payroll Structure")
    schedule_pay = fields.Selection([
        ('monthly', 'Monthly'),
        ('quarterly', 'Quarterly'),
        ('semi-annually', 'Semi-annually'),
        ('annually', 'Annually'),
        ('weekly', 'Weekly'),
        ('bi-weekly', 'Bi-weekly'),
        ('bi-monthly', 'Bi-monthly'),
    ], string='Scheduled Pay', index=True, default='monthly',
        help="Defines the frequency of the wage payment.")
    hra = fields.Monetary(string='HRA', tracking=True,
                          help="House rent allowance.")
    travel_allowance = fields.Monetary(string="Travel Allowance",
                                       help="Travel allowance")
    da = fields.Monetary(string="DA", help="Dearness allowance")
    meal_allowance = fields.Monetary(string="Meal Allowance",
                                     help="Meal allowance")
    medical_allowance = fields.Monetary(string="Medical Allowance",
                                        help="Medical allowance")
    other_allowance = fields.Monetary(string="Other Allowance",
                                      help="Other allowances")

    # ------------------------------------------------------------------
    # LEGH salary setup. The salary rules of the "LEGH Standard Salary"
    # structure read these fields through the compute_* methods below, so
    # the employee form preview and the payslip always agree.
    # ------------------------------------------------------------------
    salary_type = fields.Selection([
        ('structure', 'Basic + House Rent'),
        ('gross', 'Consolidated (Gross)'),
    ], string='Salary Type', default='structure', required=True,
        tracking=True,
        help="Basic + House Rent: Wage is the Basic and House Rent is added "
             "as a percentage of it.\n"
             "Consolidated: Wage is the whole gross amount; no House Rent is "
             "added. Allowances and deductions still apply.")
    hra_rate = fields.Float(
        string='House Rent (% of Basic)', default=55.0, tracking=True,
        help="Used when no fixed HRA amount is given.")
    pf_eligible = fields.Boolean(
        string='Provident Fund', tracking=True,
        help="Deduct CPF and add the company PF share in payroll.")
    pf_base_amount = fields.Monetary(
        string='PF Calculated On', tracking=True,
        help="Amount the PF percentages are applied to. Leave 0 to use the "
             "Wage (the Basic, or the consolidated amount).")
    pf_employee_rate = fields.Float(
        string='Employee PF (%)', default=10.0, tracking=True)
    pf_employer_rate = fields.Float(
        string='Company PF (%)', default=10.0, tracking=True)
    gins_employee_amount = fields.Monetary(
        string='Group Insurance (Employee)', tracking=True,
        help="Monthly premium paid by the employee.")
    gins_employer_amount = fields.Monetary(
        string='Group Insurance (Company)', tracking=True,
        help="Monthly premium paid by the company. It is added to the salary "
             "(G.Ins column) and deducted again with the employee share "
             "(Group Ins. column), like the company PF share.")
    income_tax_amount = fields.Monetary(
        string='Income Tax (TDS) / month', tracking=True)
    stamp_amount = fields.Monetary(
        string='Revenue Stamp / month', tracking=True)

    hra_amount = fields.Monetary(
        string='House Rent', compute='_compute_salary_preview',
        groups="hr.group_hr_manager")
    pf_employee_amount = fields.Monetary(
        string='Employee PF', compute='_compute_salary_preview',
        groups="hr.group_hr_manager")
    pf_employer_amount = fields.Monetary(
        string='Company PF', compute='_compute_salary_preview',
        groups="hr.group_hr_manager")
    estimated_gross = fields.Monetary(
        string='Gross Salary', compute='_compute_salary_preview',
        groups="hr.group_hr_manager")
    estimated_net = fields.Monetary(
        string='Net Payable (est.)', compute='_compute_salary_preview',
        groups="hr.group_hr_manager",
        help="Without monthly inputs (arrear, food, advance, absence...).")

    def compute_hra_amount(self):
        """House rent of the month: the fixed HRA, else Wage x HRA %.
        Consolidated (gross) salaries get none."""
        self.ensure_one()
        if self.salary_type != 'structure':
            return 0.0
        if self.hra:
            return self.hra
        return round(self.wage * self.hra_rate / 100.0)

    def compute_other_allowance(self):
        """Fixed allowances printed in the Others column."""
        self.ensure_one()
        return (self.other_allowance + self.travel_allowance
                + self.meal_allowance)

    def compute_gross(self):
        """Fixed monthly gross (without monthly inputs)."""
        self.ensure_one()
        return (self.wage + self.compute_hra_amount() + self.medical_allowance
                + self.da + self.compute_other_allowance())

    def compute_pf_base(self):
        self.ensure_one()
        return self.pf_base_amount or self.wage

    def compute_pf_employee(self):
        """Employee's own PF share (deducted from salary)."""
        self.ensure_one()
        if not self.pf_eligible:
            return 0.0
        return round(self.compute_pf_base() * self.pf_employee_rate / 100.0)

    def compute_pf_employer(self):
        """Company's PF share (P.Fund column, company expense)."""
        self.ensure_one()
        if not self.pf_eligible:
            return 0.0
        return round(self.compute_pf_base() * self.pf_employer_rate / 100.0)

    @api.depends('wage', 'salary_type', 'hra', 'hra_rate',
                 'medical_allowance', 'da', 'other_allowance',
                 'travel_allowance', 'meal_allowance', 'pf_eligible',
                 'pf_base_amount', 'pf_employee_rate', 'pf_employer_rate',
                 'gins_employee_amount', 'income_tax_amount', 'stamp_amount')
    def _compute_salary_preview(self):
        for version in self:
            version.hra_amount = version.compute_hra_amount()
            version.pf_employee_amount = version.compute_pf_employee()
            version.pf_employer_amount = version.compute_pf_employer()
            version.estimated_gross = version.compute_gross()
            # Net = Gross + company PF + company G.Ins - (both PF shares +
            # both G.Ins shares + tax + stamp) = Gross - own shares - tax...
            version.estimated_net = (
                version.estimated_gross - version.pf_employee_amount
                - version.gins_employee_amount - version.income_tax_amount
                - version.stamp_amount)

    uses_legh_structure = fields.Boolean(
        string='Uses LEGH Standard Salary',
        compute='_compute_uses_legh_structure',
        help="The Salary Setup / PF boxes are read only by the LEGH Standard "
             "Salary structure.")

    @api.depends('struct_id', 'contract_template_id.struct_id')
    def _compute_uses_legh_structure(self):
        legh = self.env.ref('hr_payroll_community.structure_legh_standard',
                            raise_if_not_found=False)
        for version in self:
            struct = version.get_payroll_structure()
            version.uses_legh_structure = bool(
                legh and struct and legh in struct._get_parent_structure())

    def get_payroll_structure(self):
        """Salary structure of the contract, else of its template."""
        self.ensure_one()
        return self.struct_id or self.contract_template_id.struct_id

    def _get_whitelist_fields_from_template(self):
        """Copy the payroll setup too when a contract template is loaded."""
        return super()._get_whitelist_fields_from_template() + [
            'struct_id', 'schedule_pay', 'salary_type', 'hra_rate', 'hra',
            'da', 'travel_allowance', 'meal_allowance', 'medical_allowance',
            'other_allowance', 'pf_eligible', 'pf_employee_rate',
            'pf_employer_rate', 'gins_employee_amount',
            'gins_employer_amount', 'stamp_amount',
        ]

    def get_all_structures(self):
        """
        @return: the structures linked to the given contracts, ordered by
        hierarchy (parent=False first,then first level children and so on)
        and without duplicate
        """
        structures = self.env['hr.payroll.structure'].union(
            *[contract.get_payroll_structure() for contract in self])

        if not structures:
            return []
        # YTI TODO return browse records
        return list(set(structures._get_parent_structure().ids))

    def get_attribute(self, code, attribute):
        """Function for return code for Contract"""
        return self.env['hr.contract.advantage.template'].search(
                [('code', '=', code)],
                limit=1)[attribute]

    def set_attribute_value(self, code, active):
        """Function for set code for Contract"""
        for contract in self:
            if active:
                value = self.env['hr.contract.advantage.template'].search(
                    [('code', '=', code)], limit=1).default_value
                contract[code] = value
            else:
                contract[code] = 0.0
