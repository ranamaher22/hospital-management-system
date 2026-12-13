import os, sys, tempfile, re
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hms import create_app
from hms.schema import DEFAULT_PERMS

app = create_app(db_path=os.path.join(tempfile.mkdtemp(), 't.db')); app.config['TESTING'] = True
ACCOUNTS = {'hospadmin': 'hospital@demo.test', 'reception': 'reception@demo.test', 'doctor': 'doctor@demo.test', 'nurse': 'nurse@demo.test', 'lab': 'lab@demo.test', 'radiology': 'radiology@demo.test',
            'pharmacist': 'pharmacist@demo.test', 'accountant': 'accountant@demo.test', 'hr': 'hr@demo.test', 'store': 'store@demo.test', 'patient': 'patient@demo.test'}

def login(email, pw='demo123'):
    c = app.test_client(); c.get('/login')
    with c.session_transaction() as s: tok = s['csrf']
    r = c.post('/login', data={'email': email, 'password': pw, '_csrf': tok})
    assert r.status_code == 302, (email, r.status_code)
    return c

bad = []
GET_URLS = ['/dashboard', '/patients', '/patients/new', '/patients/1', '/patients/1/edit', '/patients/1/emr', '/appointments', '/appointments/new', '/appointments/waiting', '/appointments/calendar',
            '/consultations', '/lab', '/radiology', '/pharmacy', '/pharmacy/medicines', '/pharmacy/medicines/1', '/pharmacy/rx/1', '/admissions', '/admissions/1', '/admissions/new', '/admissions/emergency', '/beds',
            '/doctors', '/doctors/new', '/doctors/3', '/staff', '/staff/new', '/departments', '/departments/1', '/services', '/billing', '/billing/unbilled', '/billing/outstanding', '/billing/payments', '/billing/1',
            '/billing/1/receipt', '/billing/charge/new', '/attendance', '/attendance/leaves', '/attendance/shifts', '/my/attendance', '/inventory', '/inventory/1', '/inventory/alerts', '/inventory/movements',
            '/inventory/categories', '/inventory/suppliers', '/reports', '/reports/patients', '/reports/financial', '/reports/attendance', '/reports/inventory', '/users', '/users/log', '/settings', '/complaints',
            '/notifications', '/order/1', '/portal', '/portal/appointments', '/portal/appointments/new', '/portal/results', '/portal/prescriptions', '/portal/invoices', '/portal/history', '/portal/profile',
            '/portal/complaint', '/password', '/appointments/slots?doctor_id=3&date=2099-01-05']
codes = {}
for role, email in list(ACCOUNTS.items()) + [('sysadmin', None)]:
    if role == 'sysadmin':
        c = app.test_client(); c.get('/login')
        with c.session_transaction() as s: tok = s['csrf']
        c.post('/login', data={'email': 'admin@hospital.local', 'password': 'Admin@12345', '_csrf': tok})
        with c.session_transaction() as s: tok = s['csrf']
        r = c.get('/dashboard'); assert r.status_code == 302 and '/password' in r.location, 'sysadmin must change password'
        r = c.post('/password', data={'current': 'Admin@12345', 'new': 'NewPass123', 'confirm': 'NewPass123', '_csrf': tok}); assert r.status_code == 302, r.status_code
    else: c = login(email)
    for u in GET_URLS:
        r = c.get(u)
        codes[(role, u)] = r.status_code
        if r.status_code >= 500: bad.append((role, u, r.status_code))
print('500 errors:', bad)
# permission expectations
exp = {'/patients': 'patients', '/appointments': 'appointments', '/consultations': 'consultations', '/lab': 'lab', '/radiology': 'radiology', '/pharmacy': 'pharmacy', '/admissions': 'admissions',
       '/beds': 'beds', '/doctors': 'doctors', '/staff': 'staff', '/departments': 'departments', '/billing': 'billing', '/attendance': 'attendance', '/inventory': 'inventory', '/reports': 'reports',
       '/users': 'users', '/settings': 'settings', '/complaints': 'complaints', '/dashboard': 'dashboard'}
errs = []
for (role, u), code in codes.items():
    if u in exp and role != 'sysadmin':
        has = exp[u] in DEFAULT_PERMS[role]
        if has and code != 200: errs.append((role, u, code, 'expected 200'))
        if not has and code == 200 and role != 'patient': errs.append((role, u, code, 'expected 403'))
        if role == 'patient' and code == 200: errs.append((role, u, code, 'patient must not open staff page'))
print('permission mismatches:', errs)
for role in ('patient', 'doctor', 'hospadmin'):
    print(role, {u: c for (r, u), c in codes.items() if r == role and c not in (200,)})
