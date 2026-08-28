# -*- coding: utf-8 -*-
from odoo import fields, models
from odoo.exceptions import UserError


class ZkRosterExceptionRejectWizard(models.TransientModel):
    _name = 'zk.roster.exception.reject.wizard'
    _description = 'Reject Roster Exception'

    exception_id = fields.Many2one('zk.roster.exception', required=True, ondelete='cascade')
    rejection_reason = fields.Text(required=True, string='Reason for Rejection')

    def action_confirm_reject(self):
        self.ensure_one()
        exc = self.exception_id
        if exc.state != 'draft':
            raise UserError('Only pending exceptions can be rejected.')
        exc.write({
            'state': 'rejected',
            'rejection_reason': self.rejection_reason,
        })
        return {'type': 'ir.actions.act_window_close'}
