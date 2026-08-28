# -*- coding: utf-8 -*-
"""Inbound API for a payroll instance to push PF contributions.

This endpoint is built but dormant until the payroll-side connector is
deployed. It authenticates with a shared token stored in the PF instance
configuration (``legh_provident_fund.api_token``). If no token is configured
the endpoint refuses every request, so it is safe by default.
"""
import logging

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)


class PfApiController(http.Controller):

    @http.route('/pf/api/contributions', type='json', auth='public',
                methods=['POST'], csrf=False)
    def push_contributions(self, **kwargs):
        params = request.get_json_data() if hasattr(
            request, 'get_json_data') else kwargs
        token = (params or {}).get('token')
        rows = (params or {}).get('rows') or []

        configured = request.env['ir.config_parameter'].sudo().get_param(
            'legh_provident_fund.api_token')
        if not configured or token != configured:
            return {'error': 'unauthorized'}

        try:
            summary = request.env['pf.contribution.import'].sudo().import_batch(
                rows)
        except Exception as exc:  # noqa: BLE001 - never leak a traceback
            _logger.exception('PF contribution import failed')
            return {'error': 'import_failed', 'detail': str(exc)}
        return {'status': 'ok', 'summary': summary}
