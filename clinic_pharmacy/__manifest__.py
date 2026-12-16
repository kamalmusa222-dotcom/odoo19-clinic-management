{
    'name': 'Clinic - Pharmacy Bridge',
    'summary': 'Send prescriptions issued in the clinic to the pharmacy, with its drug-interaction checks',
    'version': '19.0.1.0.0',
    'category': 'Healthcare/Clinic',
    'author': 'Kamal',
    'license': 'LGPL-3',
    'depends': ['clinic_management', 'pharmacy_management'],
    'data': [
        'views/clinic_prescription_views.xml',
    ],
    'auto_install': True,
    'installable': True,
}
