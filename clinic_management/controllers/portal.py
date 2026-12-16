from datetime import timedelta

from odoo import fields, http
from odoo.exceptions import AccessError, MissingError
from odoo.http import request

from odoo.addons.portal.controllers.portal import CustomerPortal

REPORTS = {
    'prescription': ('clinic.prescription', 'clinic_management.action_report_clinic_prescription', ('confirmed',)),
    'lab': ('clinic.lab.request', 'clinic_management.action_report_clinic_lab', ('done',)),
    'certificate': ('clinic.certificate', 'clinic_management.action_report_clinic_certificate', ('issued',)),
}


class ClinicPortal(CustomerPortal):

    def _clinic_patients(self):
        partner = request.env.user.partner_id
        return request.env['clinic.patient'].sudo().search(
            ['|', ('partner_id', '=', partner.id), ('partner_id.parent_id', '=', partner.id)])

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        if 'clinic_count' in counters:
            patients = self._clinic_patients()
            values['clinic_count'] = request.env['clinic.appointment'].sudo().search_count([
                ('patient_id', 'in', patients.ids), ('state', 'in', ('draft', 'confirmed')),
                ('start', '>=', fields.Datetime.now())]) if patients else 0
        return values

    @http.route('/my/clinic', type='http', auth='user', website=True)
    def portal_my_clinic(self, **kwargs):
        env = request.env
        patients = self._clinic_patients()
        now = fields.Datetime.now()
        Appt = env['clinic.appointment'].sudo()
        values = self._prepare_portal_layout_values()
        values.update({
            'page_name': 'clinic',
            'patients': patients,
            'upcoming': Appt.search([('patient_id', 'in', patients.ids), ('state', 'in', ('draft', 'confirmed')),
                                     ('start', '>=', now - timedelta(hours=1))], order='start'),
            'past': Appt.search([('patient_id', 'in', patients.ids), ('state', 'in', ('done', 'no_show', 'cancel'))],
                                order='start desc', limit=20),
            'prescriptions': env['clinic.prescription'].sudo().search(
                [('patient_id', 'in', patients.ids), ('state', '=', 'confirmed')], limit=30),
            'labs': env['clinic.lab.request'].sudo().search(
                [('patient_id', 'in', patients.ids), ('state', '=', 'done'), ('portal_visible', '=', True)],
                limit=30),
            'certificates': env['clinic.certificate'].sudo().search(
                [('patient_id', 'in', patients.ids), ('state', '=', 'issued')], limit=30),
            'cancel_limit': timedelta(hours=env.company.clinic_cancel_hours or 0),
            'now': now,
        })
        return request.render('clinic_management.portal_my_clinic', values)

    @http.route('/my/clinic/appointment/<int:appt_id>', type='http', auth='public', website=True)
    def portal_clinic_appointment(self, appt_id, access_token=None, **kwargs):
        try:
            appt = self._document_check_access('clinic.appointment', appt_id, access_token)
        except (AccessError, MissingError):
            appt = request.env['clinic.appointment'].sudo().browse(appt_id).exists()
            if not appt or request.env.user._is_public() or appt.patient_id not in self._clinic_patients():
                return request.redirect('/my')
        token = access_token or appt._portal_ensure_token()
        return request.redirect(f'/clinic/book/done/{appt.id}?access_token={token}')

    @http.route('/my/clinic/report/<string:kind>/<int:res_id>', type='http', auth='user', website=True)
    def portal_clinic_report(self, kind, res_id, **kwargs):
        if kind not in REPORTS:
            return request.not_found()
        model, report_ref, states = REPORTS[kind]
        record = request.env[model].sudo().browse(res_id).exists()
        if not record or record.patient_id not in self._clinic_patients() or record.state not in states:
            return request.not_found()
        if kind == 'lab' and not record.portal_visible:
            return request.not_found()
        pdf, __ = request.env['ir.actions.report'].sudo()._render_qweb_pdf(report_ref, [record.id])
        filename = f'{record.name.replace("/", "-")}.pdf'
        return request.make_response(pdf, headers=[
            ('Content-Type', 'application/pdf'), ('Content-Length', len(pdf)),
            ('Content-Disposition', f'inline; filename="{filename}"'),
        ])
