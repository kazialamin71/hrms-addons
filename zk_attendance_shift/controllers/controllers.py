# from odoo import http


# class ZkAttendanceShift(http.Controller):
#     @http.route('/zk_attendance_shift/zk_attendance_shift', auth='public')
#     def index(self, **kw):
#         return "Hello, world"

#     @http.route('/zk_attendance_shift/zk_attendance_shift/objects', auth='public')
#     def list(self, **kw):
#         return http.request.render('zk_attendance_shift.listing', {
#             'root': '/zk_attendance_shift/zk_attendance_shift',
#             'objects': http.request.env['zk_attendance_shift.zk_attendance_shift'].search([]),
#         })

#     @http.route('/zk_attendance_shift/zk_attendance_shift/objects/<model("zk_attendance_shift.zk_attendance_shift"):obj>', auth='public')
#     def object(self, obj, **kw):
#         return http.request.render('zk_attendance_shift.object', {
#             'object': obj
#         })

