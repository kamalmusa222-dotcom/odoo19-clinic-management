{
    'name': 'Clinic Management',
    'summary': 'Complete medical clinic suite: electronic medical records, doctor schedules, online booking, '
               'reception queue with calling screen, SOAP consultations with ICD-10, e-prescriptions, lab & '
               'radiology, sick leaves, insurance split billing and claims, treatment packages, patient '
               'portal and live dashboard',
    'description': """
Clinic Management for Odoo 19
=============================
* Patient file (EMR): file number, national ID, blood type, allergies,
  chronic diseases, surgical/family history, insurance card, medical timeline
* Doctors, specialties, rooms, weekly schedules, leaves and slot length
* Appointments: calendar, conflict checks, new / follow-up detection,
  tele-consultation video links, reminders, automatic no-show
* Online booking (/clinic/book) that only offers free slots
* Reception: check-in, queue numbers, waiting time, calling screen
  (/clinic/queue) with voice announcements
* Consultation: vital signs with abnormal-value alerts and BMI, SOAP notes,
  ICD-10 diagnoses, services, follow-up booking
* E-prescriptions with allergy checks and QR verification
* Lab and radiology requests with results and abnormal flags
* Sick leaves and medical reports with QR verification
* Billing: invoice after the visit, insurer / patient split, co-pay,
  coverage ceiling, insurance claims
* Treatment packages (multi-session)
* Patient portal (/my/clinic) and OWL dashboard
* NPHIES eligibility and Seha sick-leave integration in simulation mode
""",
    'version': '19.0.1.0.0',
    'category': 'Healthcare/Clinic',
    'author': 'Kamal',
    'license': 'LGPL-3',
    'depends': ['mail', 'portal', 'account', 'website'],
    'data': [
        'security/clinic_security.xml',
        'security/ir.model.access.csv',
        'data/ir_sequence_data.xml',
        'data/clinic_data.xml',
        'data/clinic_icd_data.xml',
        'data/mail_template_data.xml',
        'data/ir_cron_data.xml',
        'data/website_data.xml',
        'report/clinic_reports.xml',
        'views/clinic_master_views.xml',
        'views/product_views.xml',
        'views/clinic_doctor_views.xml',
        'views/clinic_insurance_views.xml',
        'views/clinic_patient_views.xml',
        'views/clinic_package_views.xml',
        'views/clinic_appointment_views.xml',
        'views/clinic_encounter_views.xml',
        'views/clinic_prescription_views.xml',
        'views/clinic_lab_views.xml',
        'views/clinic_certificate_views.xml',
        'views/account_move_views.xml',
        'views/res_config_settings_views.xml',
        'views/clinic_dashboard_views.xml',
        'report/clinic_report_templates.xml',
        'views/website_templates.xml',
        'views/portal_templates.xml',
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'clinic_management/static/src/dashboard/*',
        ],
    },
    'installable': True,
    'application': True,
}
