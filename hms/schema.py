"""Database schema, default permissions and settings."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS departments(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, description TEXT, active INTEGER DEFAULT 1, demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS shifts(id INTEGER PRIMARY KEY, name TEXT NOT NULL, start_time TEXT NOT NULL, end_time TEXT NOT NULL, demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
  role TEXT NOT NULL, active INTEGER DEFAULT 1, dept_id INTEGER, phone TEXT, job_title TEXT, specialty TEXT, emp_status TEXT DEFAULT 'Active',
  shift_id INTEGER, patient_id INTEGER, must_change INTEGER DEFAULT 0, failed INTEGER DEFAULT 0, locked_until TEXT, created_at TEXT, last_login TEXT, demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS role_perms(role TEXT, module TEXT, level TEXT, PRIMARY KEY(role,module));
CREATE TABLE IF NOT EXISTS user_perms(user_id INTEGER, module TEXT, level TEXT, PRIMARY KEY(user_id,module));
CREATE TABLE IF NOT EXISTS doctor_schedules(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, weekday INTEGER NOT NULL, start_time TEXT NOT NULL, end_time TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS patients(id INTEGER PRIMARY KEY, code TEXT UNIQUE, name TEXT NOT NULL, dob TEXT, gender TEXT, phone TEXT, email TEXT,
  national_id TEXT, address TEXT, emergency_name TEXT, emergency_phone TEXT, allergies TEXT, medical_history TEXT, blood_type TEXT,
  status TEXT DEFAULT 'Active', created_at TEXT, demo INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_pat_name ON patients(name);
CREATE INDEX IF NOT EXISTS ix_pat_nid ON patients(national_id);
CREATE TABLE IF NOT EXISTS appointments(id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL, doctor_id INTEGER NOT NULL, dept_id INTEGER,
  date TEXT NOT NULL, time TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Confirmed', reason TEXT, checkin_at TEXT, reminded INTEGER DEFAULT 0, created_by INTEGER, created_at TEXT);
CREATE INDEX IF NOT EXISTS ix_app_date ON appointments(date, doctor_id);
-- Database-level protection against simultaneous duplicate active bookings.
CREATE TRIGGER IF NOT EXISTS trg_appointment_no_doctor_overlap_insert
BEFORE INSERT ON appointments
WHEN NEW.status NOT IN ('Cancelled','No Show') AND EXISTS (
  SELECT 1 FROM appointments a WHERE a.doctor_id=NEW.doctor_id AND a.date=NEW.date AND a.time=NEW.time
    AND a.status NOT IN ('Cancelled','No Show'))
BEGIN SELECT RAISE(ABORT, 'Doctor already has an active appointment at this time'); END;
CREATE TRIGGER IF NOT EXISTS trg_appointment_no_doctor_overlap_update
BEFORE UPDATE OF doctor_id,date,time,status ON appointments
WHEN NEW.status NOT IN ('Cancelled','No Show') AND EXISTS (
  SELECT 1 FROM appointments a WHERE a.id<>NEW.id AND a.doctor_id=NEW.doctor_id AND a.date=NEW.date AND a.time=NEW.time
    AND a.status NOT IN ('Cancelled','No Show'))
BEGIN SELECT RAISE(ABORT, 'Doctor already has an active appointment at this time'); END;
CREATE TRIGGER IF NOT EXISTS trg_appointment_no_patient_overlap_insert
BEFORE INSERT ON appointments
WHEN NEW.status NOT IN ('Cancelled','No Show') AND EXISTS (
  SELECT 1 FROM appointments a WHERE a.patient_id=NEW.patient_id AND a.date=NEW.date AND a.time=NEW.time
    AND a.status NOT IN ('Cancelled','No Show'))
BEGIN SELECT RAISE(ABORT, 'Patient already has an active appointment at this time'); END;
CREATE TRIGGER IF NOT EXISTS trg_appointment_no_patient_overlap_update
BEFORE UPDATE OF patient_id,date,time,status ON appointments
WHEN NEW.status NOT IN ('Cancelled','No Show') AND EXISTS (
  SELECT 1 FROM appointments a WHERE a.id<>NEW.id AND a.patient_id=NEW.patient_id AND a.date=NEW.date AND a.time=NEW.time
    AND a.status NOT IN ('Cancelled','No Show'))
BEGIN SELECT RAISE(ABORT, 'Patient already has an active appointment at this time'); END;
CREATE TABLE IF NOT EXISTS consultations(id INTEGER PRIMARY KEY, appointment_id INTEGER UNIQUE, patient_id INTEGER NOT NULL, doctor_id INTEGER NOT NULL,
  complaint TEXT, symptoms TEXT, diagnosis TEXT, treatment_plan TEXT, notes TEXT, followup_date TEXT, status TEXT DEFAULT 'Open', created_at TEXT, completed_at TEXT);
CREATE TABLE IF NOT EXISTS vitals(id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL, appointment_id INTEGER, admission_id INTEGER, bp TEXT, heart_rate TEXT,
  temperature TEXT, spo2 TEXT, resp_rate TEXT, weight TEXT, note TEXT, recorded_by INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL, admission_id INTEGER, kind TEXT, text TEXT, author_id INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS services(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, price REAL DEFAULT 0, dept_id INTEGER, active INTEGER DEFAULT 1, demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, patient_id INTEGER NOT NULL, consultation_id INTEGER, doctor_id INTEGER,
  name TEXT NOT NULL, status TEXT DEFAULT 'Pending', priority TEXT DEFAULT 'Routine', scheduled_at TEXT, sample_at TEXT, result TEXT, details TEXT,
  performed_by INTEGER, approved_by INTEGER, approved_at TEXT, price REAL DEFAULT 0, created_at TEXT, updated_at TEXT);
CREATE INDEX IF NOT EXISTS ix_ord ON orders(kind, status);
CREATE TABLE IF NOT EXISTS medicines(id INTEGER PRIMARY KEY, name TEXT NOT NULL, generic TEXT, category TEXT, unit TEXT DEFAULT 'unit', price REAL DEFAULT 0,
  reorder_level INTEGER DEFAULT 20, active INTEGER DEFAULT 1, demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS batches(id INTEGER PRIMARY KEY, medicine_id INTEGER NOT NULL, batch_no TEXT, expiry TEXT, qty INTEGER DEFAULT 0, cost REAL DEFAULT 0, received_at TEXT);
CREATE TABLE IF NOT EXISTS prescriptions(id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL, consultation_id INTEGER, doctor_id INTEGER,
  status TEXT DEFAULT 'Pending', created_at TEXT, dispensed_by INTEGER, dispensed_at TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS rx_items(id INTEGER PRIMARY KEY, rx_id INTEGER NOT NULL, medicine_id INTEGER NOT NULL, dosage TEXT, frequency TEXT, duration TEXT, qty INTEGER DEFAULT 1, dispensed INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS dispensing(id INTEGER PRIMARY KEY, rx_item_id INTEGER, batch_id INTEGER, qty INTEGER, by_user INTEGER, at TEXT);
CREATE TABLE IF NOT EXISTS buildings(id INTEGER PRIMARY KEY, name TEXT NOT NULL, demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS floors(id INTEGER PRIMARY KEY, building_id INTEGER NOT NULL, name TEXT NOT NULL, demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS rooms(id INTEGER PRIMARY KEY, floor_id INTEGER NOT NULL, room_no TEXT NOT NULL, type TEXT DEFAULT 'General', daily_rate REAL DEFAULT 0, demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS beds(id INTEGER PRIMARY KEY, room_id INTEGER NOT NULL, bed_no TEXT NOT NULL, status TEXT DEFAULT 'Available', demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS admissions(id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL, doctor_id INTEGER, bed_id INTEGER, status TEXT DEFAULT 'Requested',
  reason TEXT, requested_at TEXT, admitted_at TEXT, decision_at TEXT, discharged_at TEXT, summary TEXT, requested_by INTEGER, emergency INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS charges(id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL, description TEXT, qty REAL DEFAULT 1, unit_price REAL DEFAULT 0, amount REAL DEFAULT 0,
  source TEXT, source_id INTEGER, invoice_id INTEGER, created_by INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS invoices(id INTEGER PRIMARY KEY, number TEXT UNIQUE, patient_id INTEGER NOT NULL, total REAL DEFAULT 0, paid REAL DEFAULT 0,
  status TEXT DEFAULT 'Unpaid', notes TEXT, created_by INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL, amount REAL NOT NULL, method TEXT, kind TEXT DEFAULT 'payment', note TEXT, by_user INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS attendance(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, date TEXT NOT NULL, check_in TEXT, check_out TEXT, hours REAL, late_min INTEGER DEFAULT 0, UNIQUE(user_id,date));
CREATE TABLE IF NOT EXISTS leaves(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, kind TEXT, start_date TEXT, end_date TEXT, reason TEXT, status TEXT DEFAULT 'Pending', decided_by INTEGER, decided_at TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS inv_categories(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS suppliers(id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT, email TEXT, demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS inv_items(id INTEGER PRIMARY KEY, name TEXT NOT NULL, category_id INTEGER, supplier_id INTEGER, unit TEXT DEFAULT 'unit', reorder_level INTEGER DEFAULT 10, expiry TEXT, active INTEGER DEFAULT 1, demo INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS inv_stock(item_id INTEGER, location TEXT, qty INTEGER DEFAULT 0, PRIMARY KEY(item_id,location));
CREATE TABLE IF NOT EXISTS inv_moves(id INTEGER PRIMARY KEY, item_id INTEGER, kind TEXT, qty INTEGER, from_loc TEXT, to_loc TEXT, note TEXT, by_user INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY, user_id INTEGER, message TEXT, link TEXT, read INTEGER DEFAULT 0, created_at TEXT);
CREATE INDEX IF NOT EXISTS ix_not ON notifications(user_id, read);
CREATE TABLE IF NOT EXISTS audit_logs(id INTEGER PRIMARY KEY, user_id INTEGER, user_name TEXT, action TEXT, details TEXT, ip TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS complaints(id INTEGER PRIMARY KEY, patient_id INTEGER, message TEXT, status TEXT DEFAULT 'New', created_at TEXT, handled_by INTEGER, response TEXT);
"""

ROLES = {
 'sysadmin': 'System Administrator', 'hospadmin': 'Hospital Administrator', 'reception': 'Receptionist', 'doctor': 'Doctor',
 'nurse': 'Nurse', 'lab': 'Laboratory Technician', 'radiology': 'Radiology Technician', 'pharmacist': 'Pharmacist',
 'accountant': 'Accountant', 'hr': 'HR / Attendance Officer', 'store': 'Storekeeper', 'patient': 'Patient',
}

MODULES = {
 'dashboard': 'Dashboard', 'patients': 'Patients', 'appointments': 'Appointments', 'doctors': 'Doctors', 'staff': 'Staff',
 'departments': 'Departments & Services', 'emr': 'Medical Records (EMR)', 'consultations': 'Consultations', 'lab': 'Laboratory',
 'radiology': 'Radiology', 'pharmacy': 'Pharmacy', 'admissions': 'Admissions & Discharge', 'beds': 'Rooms & Beds',
 'billing': 'Billing & Payments', 'attendance': 'Attendance & Leave (manage)', 'inventory': 'Inventory', 'users': 'Users & Permissions',
 'reports': 'Reports', 'settings': 'Hospital Settings', 'complaints': 'Complaints', 'portal': 'Patient Portal',
}

DEFAULT_PERMS = {
 'sysadmin':   {'dashboard': 'r', 'users': 'w', 'settings': 'w', 'reports': 'r', 'departments': 'r', 'staff': 'r', 'beds': 'r'},
 'hospadmin':  {'dashboard': 'r', 'patients': 'r', 'appointments': 'r', 'doctors': 'w', 'staff': 'w', 'departments': 'w', 'lab': 'r',
                'radiology': 'r', 'pharmacy': 'r', 'admissions': 'w', 'beds': 'w', 'billing': 'r', 'attendance': 'r', 'inventory': 'r',
                'users': 'w', 'reports': 'r', 'settings': 'w', 'complaints': 'w'},
 'reception':  {'dashboard': 'r', 'patients': 'w', 'appointments': 'w', 'doctors': 'r', 'complaints': 'r'},
 'doctor':     {'dashboard': 'r', 'patients': 'r', 'appointments': 'r', 'doctors': 'r', 'emr': 'w', 'consultations': 'w', 'lab': 'r',
                'radiology': 'r', 'admissions': 'w', 'beds': 'r'},
 'nurse':      {'dashboard': 'r', 'patients': 'r', 'appointments': 'r', 'emr': 'w', 'admissions': 'w', 'beds': 'w'},
 'lab':        {'dashboard': 'r', 'lab': 'w'},
 'radiology':  {'dashboard': 'r', 'radiology': 'w'},
 'pharmacist': {'dashboard': 'r', 'pharmacy': 'w', 'reports': 'r'},
 'accountant': {'dashboard': 'r', 'billing': 'w', 'reports': 'r'},
 'hr':         {'dashboard': 'r', 'staff': 'w', 'attendance': 'w', 'reports': 'r'},
 'store':      {'dashboard': 'r', 'inventory': 'w', 'pharmacy': 'r', 'reports': 'r'},
 'patient':    {'portal': 'w'},
}

DEFAULT_SETTINGS = {
 'hospital_name': 'General Hospital', 'address': '', 'phone': '', 'email': '', 'country': '', 'city': '', 'currency': 'EGP',
 'timezone': 'Africa/Cairo', 'work_start': '09:00', 'work_end': '17:00', 'slot_minutes': '30', 'late_grace_min': '10',
 'weekend_days': '4,5', 'consult_fee': '200', 'demo_loaded': '0',
}
