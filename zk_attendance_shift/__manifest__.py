# -*- coding: utf-8 -*-
{
    'name': 'ZK Attendance with Shift Management',
    'version': '19.0.6.0.0',
    'summary': 'Biometric attendance with shift management, late/early tracking, and reporting',
    'description': """
ZK Attendance with Shift Management
==================================

Features:
---------
- Connect ZKTeco biometric devices
- Download and store raw punches (no duplicates)
- Assign shifts to employees (morning / day / night / overnight / split)
- Configure weekend days per shift assignment
- Process raw punches into hr.attendance with shift context
- Late coming and early out detection with configurable thresholds per shift
- Holiday work detection against Odoo public holidays
- Mass shift assignment: manual UI or Excel upload (.xlsx)
- Attendance report: Present / Absent / On Leave / Weekend / Public Holiday / Holiday Work
- Exception tracking for HR review
    """,
    'category': 'Human Resources/Attendance',
    'author': 'Your Company',
    'website': 'https://yourcompany.com',
    'license': 'LGPL-3',
    'depends': [
        'hr',
        'hr_attendance',
        'hr_holidays',
    ],
    'data': [
        'security/ir.model.access.csv',
        'views/biometric_device_views.xml',
        'views/raw_punch_views.xml',
        'views/shift_template_views.xml',
        'views/shift_assignment_views.xml',
        'views/weekend_calendar_views.xml',
        'views/roster_exception_views.xml',
        'views/hr_employee_views.xml',
        'views/hr_attendance_views.xml',
        'views/shift_mass_assign_wizard_views.xml',
        'views/attendance_report_wizard_views.xml',
        'views/attendance_report_views.xml',
        'views/ot_report_wizard_views.xml',
        'report/ot_report_template.xml',
        'views/menus.xml',
        'data/ir_cron.xml',
    ],
    'demo': [],
    'installable': True,
    'application': True,
    'auto_install': False,
}
