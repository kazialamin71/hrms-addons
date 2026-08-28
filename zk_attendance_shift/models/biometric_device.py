# -*- coding: utf-8 -*-
import logging
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

try:
    from zk import ZK
except ImportError:
    _logger.error("Please install pyzk library.")


class ZkBiometricDevice(models.Model):
    _name = 'zk.biometric.device'
    _description = 'ZK Biometric Device'

    name = fields.Char(required=True)
    device_ip = fields.Char(required=True)
    port_number = fields.Integer(required=True, default=4370)
    company_id = fields.Many2one(
        'res.company',
        default=lambda self: self.env.company,
        required=True
    )
    location_id = fields.Many2one('res.partner', string='Working Address')
    active = fields.Boolean(default=True)

    def _get_connection(self):
        self.ensure_one()
        try:
            zk = ZK(
                self.device_ip,
                port=self.port_number,
                timeout=20,
                password=0,
                force_udp=False,
                ommit_ping=False
            )
            conn = zk.connect()
            return conn
        except Exception as e:
            raise UserError(_("Unable to connect device %s: %s") % (self.name, e))

    def action_test_connection(self):
        for rec in self:
            conn = rec._get_connection()
            if conn:
                conn.disconnect()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'message': _('Connection successful'),
                'type': 'success',
                'sticky': False,
            }
        }

    def action_set_timezone(self):
        for rec in self:
            conn = rec._get_connection()
            try:
                user_tz = self.env.user.tz or 'UTC'
                user_timezone_time = pytz.utc.localize(fields.Datetime.now())
                user_timezone_time = user_timezone_time.astimezone(pytz.timezone(user_tz))
                conn.set_time(user_timezone_time)
            finally:
                conn.disconnect()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'message': _('Device time updated successfully'),
                'type': 'success',
                'sticky': False,
            }
        }

    def action_download_raw_punches(self):
        RawPunch = self.env['zk.raw.punch']
        Employee = self.env['hr.employee']

        for rec in self:
            conn = rec._get_connection()
            try:
                conn.disable_device()
                users = conn.get_users()
                attendances = conn.get_attendance() or []

                user_map = {str(u.user_id): u for u in users}

                for att in attendances:
                    device_user_id = str(att.user_id)
                    employee = Employee.search([('device_id_num', '=', device_user_id)], limit=1)
                    # if not employee:
                    #     user_name = user_map.get(device_user_id).name if user_map.get(device_user_id) else device_user_id
                    #     employee = Employee.create({
                    #         'name': user_name,
                    #         'device_id_num': device_user_id,
                    #     })

                    if not employee:
                        continue

                    device_tz = pytz.timezone('Asia/Dhaka')
                    local_dt = device_tz.localize(att.timestamp, is_dst=None)
                    utc_dt = local_dt.astimezone(pytz.UTC).replace(tzinfo=None)
                    punch_dt = fields.Datetime.to_string(utc_dt)

                    existing = RawPunch.search([
                        ('employee_id', '=', employee.id),
                        ('punch_time', '=', punch_dt),
                    ], limit=1)
                    if existing:
                        continue

                    RawPunch.create({
                        'employee_id': employee.id,
                        'device_id_num': device_user_id,
                        'device_id': rec.id,
                        'punch_time': punch_dt,
                        'device_punch_code': str(att.punch),
                        'attendance_type': str(att.status),
                        'work_date': att.timestamp.date(),
                    })

            finally:
                try:
                    conn.enable_device()
                except Exception:
                    pass
                conn.disconnect()

        return True

    @api.model
    def cron_download_raw_punches(self):
        devices = self.search([('active', '=', True)])
        devices.action_download_raw_punches()