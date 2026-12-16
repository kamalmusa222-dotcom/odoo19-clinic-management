from datetime import timedelta

from odoo import api, fields, models


class ClinicDashboard(models.AbstractModel):
    _name = 'clinic.dashboard'
    _description = 'Clinic Dashboard'

    @api.model
    def get_dashboard_data(self):
        env = self.env
        user = env.user
        is_manager = user.has_group('clinic_management.group_clinic_manager')
        is_clinical = user.has_group('clinic_management.group_clinic_doctor') or \
            user.has_group('clinic_management.group_clinic_nurse')
        my_doctor = env['clinic.doctor'].search([('user_id', '=', user.id)], limit=1)
        only_mine = bool(my_doctor) and not is_manager
        Appt = env['clinic.appointment']
        Doctor = env['clinic.doctor']
        today = fields.Date.context_today(self)
        ref_doctor = my_doctor or Doctor.search([], limit=1) or Doctor
        day_start, day_end = ref_doctor._utc_day_bounds(today) if ref_doctor else (
            fields.Datetime.to_datetime(today), fields.Datetime.to_datetime(today) + timedelta(days=1))
        base = [('company_id', 'in', env.companies.ids)]
        if only_mine:
            base.append(('doctor_id', '=', my_doctor.id))

        today_appts = Appt.search(base + [('start', '>=', day_start), ('start', '<', day_end)], order='start')
        by_state = {s: len(today_appts.filtered(lambda a, s=s: a.state == s)) for s in
                    ('draft', 'confirmed', 'arrived', 'in_consultation', 'done', 'no_show', 'cancel')}
        waited = today_appts.filtered(lambda a: a.wait_minutes)
        avg_wait = round(sum(waited.mapped('wait_minutes')) / len(waited)) if waited else 0

        # Visits of the last 14 days
        since = day_start - timedelta(days=13)
        daily = {(today - timedelta(days=13 - i)): 0 for i in range(14)}
        for appt in Appt.search(base + [('state', '=', 'done'), ('start', '>=', since), ('start', '<', day_end)]):
            local_day = ref_doctor._to_local(appt.start).date() if ref_doctor else appt.start.date()
            if local_day in daily:
                daily[local_day] += 1
        visits = [{'day': d.strftime('%d/%m'), 'weekday': d.strftime('%a'), 'value': v} for d, v in daily.items()]

        month_ago = day_start - timedelta(days=30)
        last30 = Appt.search(base + [('start', '>=', month_ago), ('start', '<', day_start)])
        closed = last30.filtered(lambda a: a.state in ('done', 'no_show'))
        no_show_rate = round(100.0 * len(closed.filtered(lambda a: a.state == 'no_show')) / len(closed)) \
            if closed else 0
        new_patients = env['clinic.patient'].search_count([('create_date', '>=', month_ago)])

        top_diagnoses = []
        if is_clinical or is_manager:
            diag_domain = [('encounter_id.state', '=', 'done'), ('date', '>=', month_ago)]
            if only_mine:
                diag_domain.append(('encounter_id.doctor_id', '=', my_doctor.id))
            for icd, count in env['clinic.encounter.diagnosis']._read_group(
                    diag_domain, ['icd_id'], ['__count'], order='__count desc', limit=6):
                top_diagnoses.append({'code': icd.code, 'name': icd.display_name, 'count': count})

        doctors = []
        for doctor in (my_doctor if only_mine else Doctor.search([])):
            mine = today_appts.filtered(lambda a, d=doctor: a.doctor_id == d)
            if not mine and only_mine is False and not doctor.schedule_ids.filtered(
                    lambda s: s.weekday == str(today.weekday())):
                continue
            current = mine.filtered(lambda a: a.state == 'in_consultation')[:1]
            doctors.append({
                'id': doctor.id, 'name': doctor.name, 'specialty': doctor.specialty_id.name,
                'total': len(mine.filtered(lambda a: a.state not in ('cancel', 'no_show'))),
                'done': len(mine.filtered(lambda a: a.state == 'done')),
                'waiting': len(mine.filtered(lambda a: a.state == 'arrived')),
                'current': current.patient_id.name if current else False,
            })

        queue = [{
            'id': a.id, 'number': a.queue_number, 'patient': a.patient_id.name, 'doctor': a.doctor_id.name,
            'state': a.state, 'wait': int((fields.Datetime.now() - a.arrived_time).total_seconds() // 60)
            if a.arrived_time else 0,
        } for a in today_appts.filtered(lambda a: a.state in ('arrived', 'in_consultation'))]
        upcoming = [{
            'id': a.id, 'time': ref_doctor._to_local(a.start).strftime('%H:%M') if ref_doctor else '',
            'patient': a.patient_id.name, 'doctor': a.doctor_id.name,
            'type': dict(a._fields['appointment_type']._description_selection(env)).get(a.appointment_type),
            'state': a.state,
        } for a in today_appts.filtered(lambda a: a.state in ('draft', 'confirmed'))[:8]]

        revenue = {'today': 0.0, 'month': 0.0, 'insurer_unclaimed': 0.0, 'to_invoice': 0}
        if user.has_group('account.group_account_invoice') or is_manager:
            Move = env['account.move']
            inv_base = [('company_id', 'in', env.companies.ids), ('state', '=', 'posted'),
                        ('move_type', '=', 'out_invoice'), ('clinic_invoice_role', '!=', False)]
            revenue['today'] = sum(Move.search(inv_base + [('invoice_date', '=', today)]).mapped('amount_untaxed'))
            revenue['month'] = sum(Move.search(inv_base + [('invoice_date', '>=', today.replace(day=1))]).mapped(
                'amount_untaxed'))
            revenue['insurer_unclaimed'] = sum(Move.search(inv_base + [
                ('clinic_invoice_role', '=', 'insurer'), ('clinic_claim_id', '=', False)]).mapped('amount_total'))
            revenue['to_invoice'] = env['clinic.encounter'].search_count(
                [('billing_state', '=', 'to_invoice'), ('company_id', 'in', env.companies.ids)])

        labs_pending = 0
        if env['clinic.lab.request'].has_access('read'):
            lab_domain = [('state', 'in', ('requested', 'sample', 'in_progress'))]
            if only_mine:
                lab_domain.append(('doctor_id', '=', my_doctor.id))
            labs_pending = env['clinic.lab.request'].search_count(lab_domain)

        return {
            'user_name': user.name,
            'doctor_name': my_doctor.name if only_mine else False,
            'is_manager': is_manager,
            'currency_id': env.company.currency_id.id,
            'kpis': {
                'today_total': len(today_appts.filtered(lambda a: a.state not in ('cancel',))),
                'waiting': by_state['arrived'],
                'in_consultation': by_state['in_consultation'],
                'done': by_state['done'],
                'to_come': by_state['draft'] + by_state['confirmed'],
                'no_show_today': by_state['no_show'],
                'avg_wait': avg_wait,
                'no_show_rate': no_show_rate,
                'new_patients': new_patients,
                'labs_pending': labs_pending,
            },
            'revenue': revenue,
            'visits': visits,
            'top_diagnoses': top_diagnoses,
            'doctors': doctors,
            'queue': queue,
            'upcoming': upcoming,
        }
