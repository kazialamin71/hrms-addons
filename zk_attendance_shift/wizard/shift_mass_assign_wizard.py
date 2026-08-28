# -*- coding: utf-8 -*-
import base64
import io
from datetime import date as date_type, timedelta

from odoo import fields, models
from odoo.exceptions import UserError, ValidationError

# Day column name → Python weekday number (Mon=0 … Sun=6)
_DAY_WEEKDAY = {
    'sat': 5, 'sun': 6, 'mon': 0, 'tue': 1, 'wed': 2, 'thu': 3, 'fri': 4,
}


class ShiftMassAssignWizard(models.TransientModel):
    _name = 'shift.mass.assign.wizard'
    _description = 'Mass Shift Assignment Wizard'

    mode = fields.Selection([
        ('manual', 'Manual'),
        ('excel', 'Excel Upload (Date Range)'),
        ('excel_weekly', 'Weekly Roster (Excel)'),
    ], default='manual', required=True, string='Mode')

    # Shared fields
    shift_id = fields.Many2one('hr.shift.template')
    employee_ids = fields.Many2many('hr.employee')
    date_from = fields.Date()
    date_to = fields.Date()

    # Excel file (used by both excel modes)
    excel_file = fields.Binary(string='Excel File (.xlsx)')
    excel_filename = fields.Char()

    # Weekend days (manual and date-range excel modes)
    weekend_mon = fields.Boolean('Monday')
    weekend_tue = fields.Boolean('Tuesday')
    weekend_wed = fields.Boolean('Wednesday')
    weekend_thu = fields.Boolean('Thursday')
    weekend_fri = fields.Boolean('Friday', default=True)
    weekend_sat = fields.Boolean('Saturday', default=True)
    weekend_sun = fields.Boolean('Sunday')

    import_result = fields.Text(readonly=True)

    # -------------------------------------------------------------------------

    def _weekend_vals(self):
        return {
            'weekend_mon': self.weekend_mon,
            'weekend_tue': self.weekend_tue,
            'weekend_wed': self.weekend_wed,
            'weekend_thu': self.weekend_thu,
            'weekend_fri': self.weekend_fri,
            'weekend_sat': self.weekend_sat,
            'weekend_sun': self.weekend_sun,
        }

    # -------------------------------------------------------------------------
    # MANUAL MODE
    # -------------------------------------------------------------------------

    def action_assign_shift(self):
        if not self.shift_id:
            raise UserError('Please select a shift.')
        if not self.employee_ids:
            raise UserError('Please select at least one employee.')
        if not self.date_from or not self.date_to:
            raise UserError('Please set date range.')
        if self.date_to < self.date_from:
            raise ValidationError('End date must be after start date.')

        Assignment = self.env['hr.employee.shift.assignment']
        weekend = self._weekend_vals()
        for employee in self.employee_ids:
            Assignment.create({
                'employee_id': employee.id,
                'shift_id': self.shift_id.id,
                'date_from': self.date_from,
                'date_to': self.date_to,
                **weekend,
            })
        return {'type': 'ir.actions.act_window_close'}

    # -------------------------------------------------------------------------
    # DATE-RANGE EXCEL MODE
    # -------------------------------------------------------------------------

    def action_import_excel(self):
        if not self.excel_file:
            raise UserError('Please upload an Excel file (.xlsx).')
        if not self.shift_id:
            raise UserError('Please select a shift to assign.')

        openpyxl = self._load_openpyxl()
        file_data = base64.b64decode(self.excel_file)
        try:
            wb = openpyxl.load_workbook(io.BytesIO(file_data), data_only=True)
        except Exception as e:
            raise UserError('Could not read Excel file: %s' % str(e))

        ws = wb.active
        rows = list(ws.iter_rows(min_row=2, values_only=True))

        Employee = self.env['hr.employee']
        Assignment = self.env['hr.employee.shift.assignment']
        weekend = self._weekend_vals()

        created = 0
        errors = []

        for idx, row in enumerate(rows, start=2):
            if not any(row):
                continue

            emp_id_val = str(row[0]).strip() if row[0] else ''
            emp_name = str(row[1]).strip() if row[1] else ''
            date_from_raw = row[2]
            date_to_raw = row[3]

            employee = self._resolve_employee(Employee, emp_id_val, emp_name)
            if not employee:
                errors.append('Row %d: Employee not found (emp_id=%r, name=%r)' % (idx, emp_id_val, emp_name))
                continue

            date_from = self._parse_date(date_from_raw)
            date_to = self._parse_date(date_to_raw)
            if not date_from:
                errors.append('Row %d: Invalid date_from: %r' % (idx, date_from_raw))
                continue
            if not date_to:
                errors.append('Row %d: Invalid date_to: %r' % (idx, date_to_raw))
                continue
            if date_to < date_from:
                errors.append('Row %d: date_to before date_from for %s' % (idx, employee.name))
                continue

            try:
                Assignment.create({
                    'employee_id': employee.id,
                    'shift_id': self.shift_id.id,
                    'date_from': date_from,
                    'date_to': date_to,
                    **weekend,
                })
                created += 1
            except Exception as e:
                errors.append('Row %d (%s): %s' % (idx, employee.name, str(e)))

        summary = 'Created: %d assignment(s).' % created
        if errors:
            summary += '\n\nErrors:\n' + '\n'.join(errors)
        self.import_result = summary

        return {
            'type': 'ir.actions.act_window',
            'res_model': 'shift.mass.assign.wizard',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_download_template(self):
        openpyxl = self._load_openpyxl()
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = 'Shift Assignment'
        ws.append(['emp_id', 'name', 'date_from', 'date_to'])
        ws.append(['EMP001', 'John Doe', '2025-01-01', '2025-12-31'])
        return self._save_and_download(wb, 'shift_assignment_template.xlsx')

    # -------------------------------------------------------------------------
    # WEEKLY ROSTER EXCEL MODE
    # -------------------------------------------------------------------------

    def action_import_weekly_excel(self):
        if not self.excel_file:
            raise UserError('Please upload an Excel file (.xlsx).')
        if not self.date_from or not self.date_to:
            raise UserError('Please set the date range (From / To).')
        if self.date_to < self.date_from:
            raise ValidationError('End date must be after start date.')

        openpyxl = self._load_openpyxl()
        file_data = base64.b64decode(self.excel_file)
        try:
            wb = openpyxl.load_workbook(io.BytesIO(file_data), data_only=True)
        except Exception as e:
            raise UserError('Could not read Excel file: %s' % str(e))

        ws = wb.active
        all_rows = list(ws.iter_rows(min_row=1, values_only=True))
        if not all_rows:
            raise UserError('Excel file is empty.')

        # --- Parse header ---
        header = [str(c).strip().lower() if c else '' for c in all_rows[0]]
        emp_id_col = header.index('emp_id') if 'emp_id' in header else 0
        name_col = header.index('name') if 'name' in header else 1

        # Identify day columns and their column indices
        day_col_indices = {}   # col_name -> column index in the row
        for col_idx, col_name in enumerate(header):
            if col_name in _DAY_WEEKDAY:
                day_col_indices[col_name] = col_idx

        if not day_col_indices:
            raise UserError(
                'No day columns found in the header. '
                'Expected: sat, sun, mon, tue, wed, thu, fri.'
            )

        # Find the Saturday on or before date_from to start the first week
        days_since_sat = (self.date_from.weekday() - 5) % 7
        first_sat = self.date_from - timedelta(days=days_since_sat)

        Employee = self.env['hr.employee']
        Assignment = self.env['hr.employee.shift.assignment']

        created = 0
        errors = []

        for row_idx, row in enumerate(all_rows[1:], start=2):
            if not any(row):
                continue

            emp_id_val = str(row[emp_id_col]).strip() if emp_id_col < len(row) and row[emp_id_col] else ''
            emp_name = str(row[name_col]).strip() if name_col < len(row) and row[name_col] else ''

            employee = self._resolve_employee(Employee, emp_id_val, emp_name)
            if not employee:
                errors.append('Row %d: Employee not found (emp_id=%r, name=%r)' % (row_idx, emp_id_val, emp_name))
                continue

            # Delete all existing assignments for this employee within the range
            Assignment.search([
                ('employee_id', '=', employee.id),
                ('date_from', '<=', self.date_to),
                ('date_to', '>=', self.date_from),
            ]).unlink()

            # Resolve shift per day-of-week from the Excel row
            row_errors = []
            day_shifts = {}  # day_name -> shift record or False
            for day_name, col_idx in day_col_indices.items():
                cell_val = str(row[col_idx]).strip() if col_idx < len(row) and row[col_idx] else ''
                if not cell_val or cell_val.lower() in ('off', 'none', '-', ''):
                    day_shifts[day_name] = False
                    continue
                shift = self._find_shift_by_code(cell_val)
                if not shift:
                    row_errors.append('%s: unknown shift code %r' % (day_name.upper(), cell_val))
                    day_shifts[day_name] = False
                else:
                    day_shifts[day_name] = shift

            if not any(day_shifts.values()):
                row_errors.append('All days are Off — no assignment created.')
            else:
                # One assignment record covers the entire date range
                try:
                    Assignment.create({
                        'employee_id': employee.id,
                        'shift_id': False,
                        'use_weekly_pattern': True,
                        'date_from': self.date_from,
                        'date_to': self.date_to,
                        'shift_sat': day_shifts.get('sat', False) and day_shifts['sat'].id or False,
                        'shift_sun': day_shifts.get('sun', False) and day_shifts['sun'].id or False,
                        'shift_mon': day_shifts.get('mon', False) and day_shifts['mon'].id or False,
                        'shift_tue': day_shifts.get('tue', False) and day_shifts['tue'].id or False,
                        'shift_wed': day_shifts.get('wed', False) and day_shifts['wed'].id or False,
                        'shift_thu': day_shifts.get('thu', False) and day_shifts['thu'].id or False,
                        'shift_fri': day_shifts.get('fri', False) and day_shifts['fri'].id or False,
                    })
                    created += 1
                except Exception as e:
                    row_errors.append(str(e))

            if row_errors:
                errors.append('Row %d (%s): %s' % (row_idx, employee.name, '; '.join(row_errors)))

        summary = 'Range %s – %s | Roster created for %d employee(s).' % (
            self.date_from.strftime('%d %b %Y'),
            self.date_to.strftime('%d %b %Y'),
            created,
        )
        if errors:
            summary += '\n\nErrors:\n' + '\n'.join(errors)
        self.import_result = summary

        return {
            'type': 'ir.actions.act_window',
            'res_model': 'shift.mass.assign.wizard',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_download_weekly_template(self):
        openpyxl = self._load_openpyxl()
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = 'Weekly Roster'
        ws.append(['emp_id', 'name', 'sat', 'sun', 'mon', 'tue', 'wed', 'thu', 'fri'])
        ws.append(['EMP001', 'Kazi Al Amin', 'M', 'Off', 'M', 'D', 'M', 'N', 'M'])
        ws.append(['EMP002', 'Jane Doe', 'Off', 'Off', 'G', 'G', 'G', 'G', 'G'])

        try:
            from openpyxl.styles import Font, PatternFill
            header_fill = PatternFill(start_color='1F4E79', end_color='1F4E79', fill_type='solid')
            header_font = Font(color='FFFFFF', bold=True)
            for cell in ws[1]:
                cell.fill = header_fill
                cell.font = header_font
        except Exception:
            pass

        for col in ws.columns:
            max_len = max(len(str(cell.value or '')) for cell in col)
            ws.column_dimensions[col[0].column_letter].width = max(max_len + 4, 10)

        return self._save_and_download(wb, 'weekly_roster_template.xlsx')

    # -------------------------------------------------------------------------
    # HELPERS
    # -------------------------------------------------------------------------

    def _find_shift_by_code(self, code_str):
        code = (code_str or '').strip()
        if not code:
            return False
        company_id = self.env.company.id
        shift = self.env['hr.shift.template'].search([
            ('code', '=ilike', code),
            ('company_id', '=', company_id),
        ], limit=1)
        if not shift:
            shift = self.env['hr.shift.template'].search([
                ('name', '=ilike', code),
                ('company_id', '=', company_id),
            ], limit=1)
        return shift

    @staticmethod
    def _resolve_employee(Employee, emp_id_val, emp_name):
        employee = False
        if emp_id_val and emp_id_val.lower() != 'none':
            employee = Employee.search([('barcode', '=', emp_id_val)], limit=1)
        if not employee and emp_name:
            employee = Employee.search([('name', '=ilike', emp_name)], limit=1)
        return employee

    @staticmethod
    def _load_openpyxl():
        try:
            import openpyxl
            return openpyxl
        except ImportError:
            raise UserError('openpyxl is required. Please install it: pip install openpyxl')

    def _save_and_download(self, wb, filename):
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        attachment = self.env['ir.attachment'].create({
            'name': filename,
            'type': 'binary',
            'datas': base64.b64encode(buf.read()).decode(),
            'mimetype': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        })
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/%d?download=true' % attachment.id,
            'target': 'self',
        }

    @staticmethod
    def _parse_date(value):
        if not value:
            return False
        if isinstance(value, date_type):
            return value
        try:
            from datetime import datetime
            if isinstance(value, datetime):
                return value.date()
            s = str(value).strip()
            for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%m/%d/%Y'):
                try:
                    return datetime.strptime(s, fmt).date()
                except ValueError:
                    pass
        except Exception:
            pass
        return False
