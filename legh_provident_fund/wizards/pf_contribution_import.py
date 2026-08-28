# -*- coding: utf-8 -*-
import json
import logging

from odoo import api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class PfContributionImport(models.TransientModel):
    """Import monthly contributions in bulk.

    ``import_batch`` is the single entry point used by this wizard, by
    XML-RPC clients, and by the JSON controller. It is idempotent: re-posting
    the same ``(member_code, period, batch_ref)`` never creates duplicate
    transactions. Unknown member codes are collected and reported, never
    raised, so one bad row cannot abort a whole payroll batch.
    """
    _name = 'pf.contribution.import'
    _description = 'PF Contribution Import'

    payload = fields.Text(
        string='JSON Payload',
        help='List of objects: '
             '[{"member_code": "PF00001", "period": "2025-07", '
             '"basic": 30000, "own": 3000, "employer": 3000, '
             '"batch_ref": "JUL25"}]')
    result = fields.Text(string='Result', readonly=True)

    @api.model
    def _period_to_date(self, period):
        """Accept 'YYYY-MM' or 'YYYY-MM-DD' and return a Date."""
        if not period:
            return fields.Date.context_today(self)
        period = str(period).strip()
        if len(period) == 7:
            period = period + '-01'
        return fields.Date.to_date(period)

    @api.model
    def import_batch(self, rows):
        """Post a batch of contributions.

        :param rows: iterable of dicts with keys ``member_code`` (required),
            ``period``, ``basic``, ``own``, ``employer``, ``batch_ref``.
        :return: summary dict with ``created``, ``skipped`` and ``rejected``.
        """
        Member = self.env['pf.member']
        Txn = self.env['pf.transaction']
        created = skipped = 0
        rejected = []
        for row in (rows or []):
            code = (row.get('member_code') or '').strip()
            if not code:
                rejected.append({'row': row, 'error': 'missing member_code'})
                continue
            member = Member.search([('member_code', '=', code)], limit=1)
            if not member:
                rejected.append({'row': row, 'error': 'unknown member_code'})
                continue
            if member.state != 'active':
                rejected.append({'row': row, 'error': 'member not active'})
                continue
            date = self._period_to_date(row.get('period'))
            basic = float(row.get('basic') or 0.0)
            own = row.get('own')
            employer = row.get('employer')
            own = float(own) if own is not None else round(
                basic * member.contribution_rate / 100.0, 2)
            employer = float(employer) if employer is not None else round(
                basic * member.employer_rate / 100.0, 2)
            batch_ref = row.get('batch_ref') or ''
            source_ref = '%s|%s' % (batch_ref, row.get('period') or date)
            if Txn.search_count([
                ('member_id', '=', member.id),
                ('source_ref', '=', source_ref),
                ('entry_type', '=', 'contribution'),
            ]):
                skipped += 1
                continue
            member._post_contribution(
                date=date, basic=basic, own_amount=own,
                employer_amount=employer, source_ref=source_ref,
                description='Contribution %s' % (row.get('period') or ''))
            created += 1
        # Refresh yearly ledgers for the affected members.
        self.env['pf.member'].search([('state', '=', 'active')])._rebuild_years()
        return {'created': created, 'skipped': skipped, 'rejected': rejected}

    def action_import(self):
        self.ensure_one()
        try:
            rows = json.loads(self.payload or '[]')
        except (ValueError, TypeError) as exc:
            raise UserError('Invalid JSON: %s' % exc)
        if not isinstance(rows, list):
            raise UserError('Payload must be a JSON list of objects.')
        summary = self.import_batch(rows)
        self.result = json.dumps(summary, indent=2, default=str)
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'pf.contribution.import',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }
