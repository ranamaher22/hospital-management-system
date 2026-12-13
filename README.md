# Hospital Management System (HMS)

A complete, integrated Hospital Management System: patients, appointments, doctors, staff, departments, medical records, consultations,
laboratory, radiology, pharmacy, admissions and beds, billing, attendance and leave, inventory, reports, notifications, and a separate patient portal.
It uses **one central database** shared by all modules, **role-based access control (RBAC)** enforced on the server, and no internet connection after installation.

## تشغيل السيستم بسرعة (Quick start)

1. ثبّتي **Python 3.9 أو أحدث** من python.org (اختاري Add Python to PATH أثناء التثبيت).
2. **Windows:** دوبل كليك على `run.bat`.  **Mac / Linux:** افتحي الترمنال واكتبي `./run.sh`.
3. المتصفح هيفتح لوحده على `http://localhost:5000`. (أول مرة بتحتاج إنترنت لتنزيل Flask مرة واحدة فقط.)

Python 3.9+ is required. The first run installs Flask once (internet needed only then).

## Logging in

| Account | Email | Password |
|---|---|---|
| System administrator (real account) | `admin@hospital.local` | `Admin@12345` (you **must** change it at first login) |
| Demo accounts (test data only) | see the login page | `demo123` |

Demo accounts: hospital@demo.test, reception@demo.test, doctor@demo.test (also doctor2, doctor3), nurse@demo.test, lab@demo.test, radiology@demo.test,
pharmacist@demo.test, accountant@demo.test, hr@demo.test, store@demo.test, patient@demo.test.

## Delivering it to a hospital

The first start loads **clearly labelled demo data** so the system can be presented. Before real use:

1. Log in as the system administrator → **Hospital Settings** → **Clear demo data** (type CLEAR). This removes all demo users, patients, doctors, medicines, beds and all records.
2. The hospital then enters its own data from inside the system (no code needed):
   - **Hospital Settings:** name, logo, address, currency, working hours, appointment slot length.
   - **Departments & Services:** departments, and the lab tests / radiology exams / consultation prices.
   - **Rooms & Beds:** buildings, floors, rooms, beds and daily room rates.
   - **Doctors / Staff:** add people (each gets a login with a temporary password) and set doctors' working schedules.
   - **Pharmacy:** medicines and batches (with expiry dates). **Inventory:** items, categories, suppliers.
3. For a clean install without any demo data, start with `python run.py --no-demo` (only on the very first run, before the database exists).

## Roles and access (defaults)

Every role has default access to modules; the System Administrator can change role defaults (Users & Permissions → Role permissions) and override any single user.
Permissions are checked on the server for every page and every action, not only hidden in the menu.

| Role | Can open |
|---|---|
| System Administrator | Dashboard, Users & Permissions, Settings, Reports, (read) departments/staff/beds |
| Hospital Administrator | Hospital-wide: doctors, staff, departments, services, beds, admissions, users, settings, complaints; read patients, appointments, billing, lab, radiology, pharmacy, inventory, attendance, reports |
| Receptionist | Patients (register/edit/duplicate check), appointments, check-in, waiting list, create patient portal accounts, emergency registration |
| Doctor | Own appointments, consultations, medical records, prescriptions, lab/radiology requests (own), admissions and discharge decisions |
| Nurse | Patients (read), medical record vitals and nursing notes, admissions care, beds |
| Laboratory Technician | Lab requests, samples, results, approval |
| Radiology Technician | Radiology requests, scheduling, reports, approval |
| Pharmacist | Prescriptions, dispensing, medicines, batches and expiry, stock |
| Accountant | Invoices, payments, refunds, receipts, outstanding balances, financial report |
| HR / Attendance Officer | Staff records, attendance, shifts, leave approval, attendance report |
| Storekeeper | Inventory, stock movements, suppliers, alerts (read pharmacy stock) |
| Patient | Separate **Patient Portal**: own profile, history, appointments, approved results, prescriptions, invoices, notifications, complaints. Cannot change medical data |

Clinical information (diagnosis, prescriptions, results) can only be created by the authorized medical roles. Lab and radiology results are visible to doctors and patients only after approval.

## Security notes

- Passwords are hashed; first-login password change is forced for new and reset accounts; accounts lock for 10 minutes after 5 wrong passwords.
- Session cookies are HttpOnly and SameSite=Lax. For HTTPS deployments set `HMS_COOKIE_SECURE=1` and provide a long random `HMS_SECRET_KEY` through the deployment environment; keep it stable and private.
- Appointment conflicts are checked in application logic and protected again by SQLite triggers to reduce double-booking race conditions.
- The installable web app uses a network-only service worker. It deliberately does not cache patient data or authenticated pages offline. Installability requires HTTPS (or localhost).
- Create a consistent database backup with `python backup.py` (or `python backup.py D:\HospitalBackups`). Store backups encrypted and separately from the application server, and regularly test restoration.
- Every form is protected against CSRF; all database queries are parameterized; all output is escaped.
- Sensitive actions are written to the **user activity log** (Users & Permissions → Activity log).
- Data is stored in `instance/hospital.db`. Use `python backup.py` for a consistent online backup. `instance/secret.key` signs login sessions; keep it private and include it in a protected deployment recovery plan.
- To use on a hospital network, set `HMS_HOST=0.0.0.0` and put the system behind HTTPS (for example a reverse proxy such as nginx or Caddy). Do not expose it to the internet without HTTPS.
- This is still a project build, not a certified clinical product. These safeguards do not replace independent penetration testing, clinical workflow validation, disaster-recovery testing, deployment hardening, staff training, or legal/privacy compliance review. Do not use it for real patient care until the hospital formally accepts and validates it.

## Project layout

```
run.py / run.bat / run.sh   start the system
backup.py                  create and verify a consistent SQLite backup
hms/                        application code (one file per module) + templates + static files
instance/                   created at first run: database, secret key, uploaded logo
tests/                      automated tests (python tests/sweep.py, python tests/workflow.py)
```

## Scope

Follows the agreed basic scope. Not included on purpose: AI diagnosis, telemedicine, ambulance tracking, complex insurance integration, blood bank, multi-branch management, payroll.
