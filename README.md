# Clinic Management for Odoo 19

`clinic_management` is a complete medical clinic module for Odoo 19 (Community). It covers reception, consultation, billing and the patient's side, and it comes with a full Arabic translation. `clinic_pharmacy` is a small bridge that installs itself when the [pharmacy module](https://github.com/kamalmusa222-dotcom/odoo19-pharmacy-management) is also installed.

## Features

- **Patient file (EMR)**: medical record number, national ID / Iqama check, date of birth and age, blood group, allergies, chronic diseases (ICD-10), surgical and family history, current medication, insurance card and a medical timeline.
- **Doctors**: specialty, SCFHS licence, consultation and follow-up fees, weekly schedule, leaves, slot length, signature and a profile for the booking page.
- **Appointments**: calendar, doctor and patient conflict checks, automatic new / follow-up detection, tele-consultation video links, e-mail reminders (SMS in simulation) and automatic no-shows.
- **Online booking** (`/clinic/book`): specialty → doctor → day → free slot → confirmation. Only free slots inside the schedule are offered. Patients can cancel online, and logged-in users can book for family members.
- **Reception and queue**: check-in with a queue number per doctor, waiting times, and a calling screen (`/clinic/queue`) that announces patients by voice.
- **Consultation**: vital signs with abnormal-value alerts and BMI, SOAP notes, ICD-10 diagnoses (107 common codes in English and Arabic), services, and follow-up booking. A completed visit is locked; later notes go in an addendum.
- **E-prescriptions** with allergy alerts. A QR code links to a public verification page.
- **Lab and radiology**: requests, sample collection, results with automatic high / low flags, reports and attachments. Requested tests are added to the visit bill.
- **Sick leaves and medical reports**, with QR verification and a Seha leave number (simulation).
- **Billing and insurance**: the visit is invoiced when it is completed. The amount is split between the patient and the insurer according to the coverage %, a fixed co-pay, a ceiling per visit and pre-approval rules. Monthly claims group the insurer invoices (NPHIES submission in simulation).
- **Treatment packages**: multi-session packages are consumed automatically during visits.
- **Patient portal** (`/my/clinic`): appointments, prescriptions, results and sick leaves as PDF.
- **OWL dashboard**: today's appointments, waiting room, average wait, no-show rate, visits over 14 days, top diagnoses, doctors' load and revenue.
- **Security**: Receptionist (no access to clinical notes), Nurse / Lab Technician, Doctor (sees the records of their own patients only), Clinic Accountant and Clinic Manager, plus multi-company rules.
- **Pharmacy bridge** (`clinic_pharmacy`): an issued prescription is sent to the pharmacy with its drug-interaction checks, and allergies are also matched on active ingredients.

NPHIES, Seha and SMS run in simulation mode until official credentials are configured. The ICD-10 list and the clinical thresholds are a starting point; review them with your medical staff.

## Installation

1. Copy `clinic_management` (and `clinic_pharmacy` if you use `pharmacy_management`) into your addons path.
2. Update the apps list and install **Clinic Management**.
   Dependencies: `mail`, `portal`, `account`, `website`.
3. Set it up in **Clinic → Configuration**:
   - **Doctors**: specialty, consultation service, linked user and weekly schedule (needed for online booking).
   - **Rooms**, **Services & Prices**, **Lab & Radiology Tests**, **Treatment Packages**.
   - **Insurance Companies** and **Insurance Policies**.
   - **Settings**: follow-up window, reminders, booking horizon, auto-confirmation, cancellation limit, simulation mode.
4. Give users one of the **Clinic** access levels.

## Tests

```
odoo -d <db> -i clinic_management,clinic_pharmacy --test-tags /clinic_management,/clinic_pharmacy --stop-after-init
```

## License

LGPL-3

---

# نظام إدارة العيادات لـ Odoo 19

موديول متكامل لإدارة العيادات الطبية على Odoo 19 (النسخة المجتمعية)، مع ترجمة عربية كاملة.

## المزايا

- **ملف المريض الإلكتروني**: رقم ملف، التحقق من رقم الهوية أو الإقامة، فصيلة الدم، الحساسية، الأمراض المزمنة، التاريخ الجراحي والعائلي، بطاقة التأمين، وسجل زمني للزيارات.
- **الأطباء**: التخصص، ترخيص الهيئة، رسوم الكشف والمراجعة، الجدول الأسبوعي، الإجازات، والتوقيع.
- **المواعيد**: تقويم، منع التعارض، تمييز الزيارة الجديدة من المراجعة تلقائياً، استشارات مرئية عن بُعد، تذكير، وتسجيل عدم الحضور تلقائياً.
- **الحجز الإلكتروني** (`/clinic/book`): يعرض الأوقات المتاحة فقط، ويتيح الحجز لأفراد العائلة والإلغاء إلكترونياً.
- **الاستقبال**: تسجيل الوصول برقم دور، وشاشة نداء بالصوت (`/clinic/queue`).
- **الكشف الطبي**: العلامات الحيوية مع تنبيهات القيم غير الطبيعية، ملاحظات SOAP، تشخيص بأكواد ICD-10، وحجز المراجعة.
- **الوصفات الإلكترونية** مع تنبيه الحساسية ورمز QR للتحقق.
- **المختبر والأشعة**: الطلبات والنتائج مع تمييز القيم المرتفعة والمنخفضة.
- **الإجازات المرضية والتقارير الطبية** مع رمز QR ورقم إجازة صحة (محاكاة).
- **الفوترة والتأمين**: فاتورة تلقائية بعد الزيارة، وتقسيم المبلغ بين المريض وشركة التأمين، ومطالبات شهرية (نفيس بالمحاكاة).
- **الباقات العلاجية** متعددة الجلسات.
- **بوابة المريض** (`/my/clinic`) و**لوحة تحكم** حية.
- **الصلاحيات**: استقبال، تمريض ومختبر، طبيب (يرى مرضاه فقط)، محاسب، مدير.
- **الربط مع الصيدلية**: الوصفة الصادرة من العيادة تصل إلى الصيدلية جاهزة للصرف.

الربط مع نفيس وصحة والرسائل النصية يعمل بالمحاكاة إلى أن تتوفر بيانات الربط الرسمية.
