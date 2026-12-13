"""Demo (test) data and the 'clear demo data' routine. Everything created here is flagged demo=1 so it can be removed."""
import datetime as dt
from werkzeug.security import generate_password_hash
from .core import db, ex, q, q1, val, now, set_setting

OPERATIONAL = ['appointments', 'consultations', 'vitals', 'notes', 'orders', 'prescriptions', 'rx_items', 'dispensing', 'admissions', 'charges', 'invoices',
               'payments', 'attendance', 'leaves', 'inv_moves', 'notifications', 'audit_logs', 'complaints', 'patients']

def D(days=0, t='09:00'):
    d = (dt.date.today() + dt.timedelta(days=days)).isoformat()
    return d, '%s %s:00' % (d, t)

def seed_demo():
    pw = generate_password_hash('demo123')
    dept = {}
    for n, desc in [('General Medicine', 'Outpatient clinic for adults'), ('Pediatrics', 'Children health'), ('Cardiology', 'Heart and blood vessels'), ('Orthopedics', 'Bones and joints'),
                    ('Emergency', 'Emergency department'), ('Laboratory', 'Medical laboratory'), ('Radiology', 'Imaging department'), ('Pharmacy', 'Hospital pharmacy')]:
        dept[n] = ex('INSERT INTO departments(name,description,demo) VALUES(?,?,1)', (n, desc))
    sh = {n: ex('INSERT INTO shifts(name,start_time,end_time,demo) VALUES(?,?,?,1)', (n, a, b)) for n, a, b in [('Morning', '08:00', '16:00'), ('Evening', '16:00', '23:59')]}
    U = {}
    for key, name, role, d, title, spec, email, shift in [
        ('admin', 'Hana Fouad', 'hospadmin', None, 'Hospital Manager', '', 'hospital@demo.test', 'Morning'), ('rec', 'Rana Adel', 'reception', 'General Medicine', 'Receptionist', '', 'reception@demo.test', 'Morning'),
        ('d1', 'Dr. Omar Nabil', 'doctor', 'Cardiology', 'Consultant', 'Cardiologist', 'doctor@demo.test', None), ('d2', 'Dr. Laila Samir', 'doctor', 'Pediatrics', 'Specialist', 'Pediatrician', 'doctor2@demo.test', None),
        ('d3', 'Dr. Karim Hassan', 'doctor', 'General Medicine', 'General Practitioner', 'General medicine', 'doctor3@demo.test', None),
        ('nur', 'Nora Ali', 'nurse', 'General Medicine', 'Head Nurse', '', 'nurse@demo.test', 'Morning'), ('lab', 'Lina Hassan', 'lab', 'Laboratory', 'Lab Technician', '', 'lab@demo.test', 'Morning'),
        ('rad', 'Rami Gad', 'radiology', 'Radiology', 'Radiology Technician', '', 'radiology@demo.test', 'Morning'), ('ph', 'Peter Sami', 'pharmacist', 'Pharmacy', 'Pharmacist', '', 'pharmacist@demo.test', 'Morning'),
        ('acc', 'Amir Said', 'accountant', None, 'Accountant', '', 'accountant@demo.test', 'Morning'), ('hr', 'Heba Wael', 'hr', None, 'HR Officer', '', 'hr@demo.test', 'Morning'),
        ('st', 'Sara Mostafa', 'store', None, 'Storekeeper', '', 'store@demo.test', 'Morning')]:
        U[key] = ex('INSERT INTO users(name,email,password_hash,role,dept_id,phone,job_title,specialty,shift_id,created_at,demo) VALUES(?,?,?,?,?,?,?,?,?,?,1)',
                    (name, email, pw, role, dept.get(d), '01000000%02d' % len(U), title, spec, sh.get(shift), now()))
    for d in ('d1', 'd2', 'd3'):
        for wd in (6, 0, 1, 2, 3):
            ex('INSERT INTO doctor_schedules(user_id,weekday,start_time,end_time) VALUES(?,?,?,?)', (U[d], wd, '09:00', '15:00'))
    # services and prices
    for kind, name, price in [('consultation', 'Consultation', 200), ('lab', 'CBC (complete blood count)', 150), ('lab', 'Lipid profile', 220), ('lab', 'Blood glucose', 60), ('lab', 'Urinalysis', 80), ('lab', 'Liver function tests', 250),
                              ('radiology', 'Chest X-ray', 250), ('radiology', 'Abdominal ultrasound', 300), ('radiology', 'CT brain', 900), ('radiology', 'MRI knee', 1500)]:
        ex('INSERT INTO services(kind,name,price,dept_id,demo) VALUES(?,?,?,?,1)', (kind, name, price, dept['Laboratory'] if kind == 'lab' else dept['Radiology'] if kind == 'radiology' else None))
    # medicines
    M = {}
    soon = (dt.date.today() + dt.timedelta(days=45)).isoformat(); far = (dt.date.today() + dt.timedelta(days=500)).isoformat(); past = (dt.date.today() - dt.timedelta(days=20)).isoformat()
    for key, name, generic, cat, price, reorder, batches in [
        ('pc', 'Paracetamol 500 mg', 'paracetamol', 'Analgesic', 2, 50, [('PC-101', far, 300)]), ('am', 'Amoxicillin 500 mg', 'penicillin', 'Antibiotic', 6, 40, [('AM-220', soon, 60), ('AM-221', far, 80)]),
        ('ib', 'Ibuprofen 400 mg', 'ibuprofen', 'Anti-inflammatory', 3, 40, [('IB-310', far, 150)]), ('me', 'Metformin 850 mg', 'metformin', 'Diabetes', 4, 40, [('ME-410', far, 200)]),
        ('om', 'Omeprazole 20 mg', 'omeprazole', 'Stomach', 5, 30, [('OM-510', far, 90), ('OM-509', past, 30)]), ('sa', 'Salbutamol inhaler', 'salbutamol', 'Respiratory', 45, 15, [('SA-610', far, 8)])]:
        M[key] = ex('INSERT INTO medicines(name,generic,category,unit,price,reorder_level,demo) VALUES(?,?,?,?,?,?,1)', (name, generic, cat, 'unit', price, reorder))
        for b, e, n in batches: ex('INSERT INTO batches(medicine_id,batch_no,expiry,qty,cost,received_at) VALUES(?,?,?,?,?,?)', (M[key], b, e, n, price * 0.6, now()))
    # buildings and beds
    bl = ex('INSERT INTO buildings(name,demo) VALUES(?,1)', ('Main Building',)); fl = {n: ex('INSERT INTO floors(building_id,name,demo) VALUES(?,?,1)', (bl, n)) for n in ('Ground floor', 'First floor')}
    B = []
    for floor, room, typ, rate, beds in [('Ground floor', '101', 'General', 400, 'AB'), ('Ground floor', '102', 'General', 400, 'AB'), ('First floor', '201', 'Private', 900, 'A'), ('First floor', 'ICU-1', 'ICU', 2000, '12')]:
        rid = ex('INSERT INTO rooms(floor_id,room_no,type,daily_rate,demo) VALUES(?,?,?,?,1)', (fl[floor], room, typ, rate))
        for b in beds: B.append(ex('INSERT INTO beds(room_id,bed_no,demo) VALUES(?,?,1)', (rid, b)))
    ex("UPDATE beds SET status='Cleaning' WHERE id=?", (B[3],)); ex("UPDATE beds SET status='Maintenance' WHERE id=?", (B[6],))
    # patients
    P = {}
    people = [('Ali Hamed', '1990-03-14', 'Male', 'Penicillin'), ('Mona Khaled', '1995-07-02', 'Female', 'None'), ('Youssef Adel', '2016-11-20', 'Male', 'None'), ('Salma Ibrahim', '1983-01-09', 'Female', 'Aspirin'),
              ('Hassan Mahmoud', '1958-05-30', 'Male', 'None'), ('Nadia Farouk', '1972-09-12', 'Female', 'None'), ('Tamer Saeed', '2001-12-25', 'Male', 'None'), ('Dina Wael', '1988-04-18', 'Female', 'Latex'),
              ('Karim Mostafa', '2012-02-05', 'Male', 'None'), ('Hoda Salah', '1965-08-21', 'Female', 'None')]
    for i, (n, dob, g, al) in enumerate(people, 1):
        P[i] = ex('INSERT INTO patients(code,name,dob,gender,phone,email,national_id,address,emergency_name,emergency_phone,allergies,medical_history,blood_type,created_at,demo) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)',
                  ('P%05d' % i, n, dob, g, '0111000%04d' % i, 'patient%d@demo.test' % i if i == 1 else '', '2%013d' % (9000000000 + i), 'Demo address %d' % i, 'Relative of ' + n.split()[0], '0122000%04d' % i, al,
                   'Hypertension' if i in (4, 5) else 'Diabetes type 2' if i == 6 else '', ['A+', 'O+', 'B+', 'AB+', 'O-'][i % 5], now()))
    ex('INSERT INTO users(name,email,password_hash,role,patient_id,created_at,demo) VALUES(?,?,?,?,?,?,1)', ('Ali Hamed', 'patient@demo.test', pw, 'patient', P[1], now()))
    # appointments today / upcoming / past
    td, tdt = D(0)
    def appt(p, d, day, time, st, checkin=None, reason='Check-up'):
        dd = D(day)[0]
        return ex('INSERT INTO appointments(patient_id,doctor_id,dept_id,date,time,status,reason,checkin_at,created_by,created_at) VALUES(?,?,(SELECT dept_id FROM users WHERE id=?),?,?,?,?,?,?,?)',
                  (P[p], U[d], U[d], dd, time, st, reason, checkin, U['rec'], now()))
    a_today = [appt(2, 'd1', 0, '09:30', 'Checked In', now(), 'Chest pain'), appt(5, 'd1', 0, '10:00', 'Confirmed', None, 'Blood pressure follow-up'), appt(3, 'd3', 0, '10:30', 'Checked In', now(), 'Headache'),
               appt(7, 'd3', 0, '11:00', 'Pending', None, 'Cough'), appt(9, 'd2', 0, '11:30', 'Confirmed', None, 'Fever'), appt(1, 'd3', 1, '09:00', 'Confirmed', None, 'Follow-up')]
    # a completed visit yesterday with lab, radiology, prescription, invoice
    ap = appt(1, 'd3', -1, '10:00', 'Completed', None, 'Fever and cough')
    cid = ex('INSERT INTO consultations(appointment_id,patient_id,doctor_id,complaint,symptoms,diagnosis,treatment_plan,status,created_at,completed_at) VALUES(?,?,?,?,?,?,?,?,?,?)',
             (ap, P[1], U['d3'], 'Fever for 3 days', 'Fever, dry cough, tiredness', 'Acute bronchitis', 'Rest, fluids, paracetamol, review after one week', 'Completed', D(-1, '10:05')[1], D(-1, '10:30')[1]))
    ex('INSERT INTO vitals(patient_id,appointment_id,bp,heart_rate,temperature,spo2,recorded_by,created_at) VALUES(?,?,?,?,?,?,?,?)', (P[1], ap, '120/80', '88', '38.4', '97', U['d3'], D(-1, '10:05')[1]))
    ex("INSERT INTO charges(patient_id,description,qty,unit_price,amount,source,source_id,created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?)", (P[1], 'Consultation fee', 1, 200, 200, 'consultation', cid, U['d3'], D(-1)[1]))
    oid = ex("INSERT INTO orders(kind,patient_id,consultation_id,doctor_id,name,status,result,details,performed_by,approved_by,approved_at,price,created_at,updated_at,sample_at) VALUES('lab',?,?,?,?,'Approved',?,?,?,?,?,?,?,?,?)",
             (P[1], cid, U['d3'], 'CBC (complete blood count)', 'WBC 11.2 (slightly high), Hb 13.5, Platelets 250. Mild infection pattern.', 'Reference WBC 4-10', U['lab'], U['lab'], D(-1, '12:00')[1], 150, D(-1, '10:10')[1], D(-1, '12:00')[1], D(-1, '10:30')[1]))
    ex("INSERT INTO charges(patient_id,description,qty,unit_price,amount,source,source_id,created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?)", (P[1], 'CBC (complete blood count)', 1, 150, 150, 'order', oid, U['d3'], D(-1)[1]))
    ex("INSERT INTO orders(kind,patient_id,consultation_id,doctor_id,name,status,price,priority,created_at,updated_at) VALUES('radiology',?,?,?,?,'Pending',250,'Urgent',?,?)", (P[1], cid, U['d3'], 'Chest X-ray', D(-1, '10:12')[1], D(-1, '10:12')[1]))
    rid = ex("INSERT INTO prescriptions(patient_id,consultation_id,doctor_id,status,created_at,dispensed_by,dispensed_at) VALUES(?,?,?,?,?,?,?)", (P[1], cid, U['d3'], 'Dispensed', D(-1, '10:20')[1], U['ph'], D(-1, '11:00')[1]))
    ex('INSERT INTO rx_items(rx_id,medicine_id,dosage,frequency,duration,qty,dispensed) VALUES(?,?,?,?,?,?,?)', (rid, M['pc'], '500 mg', '3 times daily', '5 days', 15, 15))
    inv = ex("INSERT INTO invoices(number,patient_id,total,paid,status,created_by,created_at) VALUES(?,?,?,?,?,?,?)", ('INV-%s-00001' % td[:4], P[1], 380, 200, 'Partially Paid', U['acc'], D(-1, '12:30')[1]))
    ex('UPDATE charges SET invoice_id=? WHERE patient_id=?', (inv, P[1])); ex("INSERT INTO charges(patient_id,description,qty,unit_price,amount,source,created_by,created_at) VALUES(?,?,?,?,?,?,?,?)", (P[1], 'Medicine: Paracetamol 500 mg × 15', 15, 2, 30, 'rx', U['ph'], D(-1)[1]))
    ex("INSERT INTO payments(invoice_id,amount,method,kind,by_user,created_at) VALUES(?,?,?,?,?,?)", (inv, 200, 'Cash', 'payment', U['acc'], D(-1, '12:40')[1]))
    # a pending prescription and an admitted patient
    c2 = ex('INSERT INTO consultations(appointment_id,patient_id,doctor_id,diagnosis,treatment_plan,status,created_at,completed_at) VALUES(?,?,?,?,?,?,?,?)',
            (appt(6, 'd1', -2, '09:00', 'Completed', None, 'Diabetes review'), P[6], U['d1'], 'Type 2 diabetes, uncontrolled', 'Adjust metformin, diet plan', 'Completed', D(-2)[1], D(-2)[1]))
    r2 = ex("INSERT INTO prescriptions(patient_id,consultation_id,doctor_id,status,created_at) VALUES(?,?,?,?,?)", (P[6], c2, U['d1'], 'Pending', now()))
    ex('INSERT INTO rx_items(rx_id,medicine_id,dosage,frequency,duration,qty) VALUES(?,?,?,?,?,?)', (r2, M['me'], '850 mg', 'twice daily', '30 days', 60))
    ex("INSERT INTO admissions(patient_id,doctor_id,bed_id,status,reason,requested_at,admitted_at,requested_by) VALUES(?,?,?,?,?,?,?,?)", (P[5], U['d1'], B[0], 'Admitted', 'Chest pain, observation and cardiac monitoring', D(-1)[1], D(-1, '14:00')[1], U['d1']))
    ex("UPDATE beds SET status='Occupied' WHERE id=?", (B[0],))
    ex("INSERT INTO admissions(patient_id,doctor_id,status,reason,requested_at,requested_by) VALUES(?,?,?,?,?,?)", (P[10], U['d1'], 'Requested', 'Heart failure, needs admission', now(), U['d1']))
    ex("INSERT INTO vitals(patient_id,admission_id,bp,heart_rate,temperature,spo2,recorded_by,created_at) VALUES(?,(SELECT id FROM admissions WHERE patient_id=? LIMIT 1),?,?,?,?,?,?)", (P[5], P[5], '150/95', '92', '36.8', '95', U['nur'], now()))
    # attendance and leave
    for i, u in enumerate(('rec', 'nur', 'lab', 'rad', 'ph', 'acc', 'hr', 'st', 'admin')):
        for day in (0, -1, -2):
            d = D(day)[0]; late = 20 if (i + day) % 4 == 0 else 0
            ex('INSERT INTO attendance(user_id,date,check_in,check_out,hours,late_min) VALUES(?,?,?,?,?,?)', (U[u], d, '%s 08:%02d:00' % (d, late), None if day == 0 else '%s 16:05:00' % d, None if day == 0 else 8, late))
    ex("INSERT INTO leaves(user_id,kind,start_date,end_date,reason,status,created_at) VALUES(?,?,?,?,?,'Pending',?)", (U['nur'], 'Annual', D(7)[0], D(9)[0], 'Family event', now()))
    # inventory
    cats = {n: ex('INSERT INTO inv_categories(name,demo) VALUES(?,1)', (n,)) for n in ('Consumables', 'Equipment', 'Cleaning')}
    sup = ex('INSERT INTO suppliers(name,phone,email,demo) VALUES(?,?,?,1)', ('MediSupply Co. (demo)', '0100000000', 'sales@demo.test'))
    for name, cat, qty, reorder, unit in [('Disposable gloves (box)', 'Consumables', 120, 30, 'box'), ('Syringes 5 ml', 'Consumables', 400, 100, 'piece'), ('Surgical masks (box)', 'Consumables', 12, 25, 'box'),
                                          ('Wheelchair', 'Equipment', 6, 2, 'piece'), ('Hand sanitizer 1 L', 'Cleaning', 40, 10, 'bottle')]:
        i = ex('INSERT INTO inv_items(name,category_id,supplier_id,unit,reorder_level,demo) VALUES(?,?,?,?,?,1)', (name, cats[cat], sup, unit, reorder))
        ex('INSERT INTO inv_stock(item_id,location,qty) VALUES(?,?,?)', (i, 'Main Store', qty)); ex('INSERT INTO inv_moves(item_id,kind,qty,to_loc,note,by_user,created_at) VALUES(?,?,?,?,?,?,?)', (i, 'in', qty, 'Main Store', 'Opening stock (demo)', U['st'], now()))
    ex("INSERT INTO complaints(patient_id,message,created_at) VALUES(?,?,?)", (P[1], 'The waiting time at the clinic was long yesterday (demo message).', now()))
    ex("INSERT INTO notifications(user_id,message,link,created_at) VALUES(?,?,?,?)", (U['ph'], 'Low stock: Salbutamol inhaler (8 left)', '/pharmacy/medicines', now()))
    set_setting('demo_loaded', '1'); set_setting('hospital_name', 'Demo General Hospital')

def clear_demo_data():
    d = db(); d.execute('PRAGMA foreign_keys=OFF')
    for t in OPERATIONAL: d.execute('DELETE FROM ' + t)
    d.execute("DELETE FROM users WHERE role='patient'")
    d.execute('DELETE FROM user_perms WHERE user_id IN (SELECT id FROM users WHERE demo=1)')
    d.execute('DELETE FROM doctor_schedules WHERE user_id IN (SELECT id FROM users WHERE demo=1)')
    d.execute('DELETE FROM users WHERE demo=1')
    d.execute('UPDATE users SET dept_id=NULL WHERE dept_id IN (SELECT id FROM departments WHERE demo=1)')
    d.execute('UPDATE users SET shift_id=NULL WHERE shift_id IN (SELECT id FROM shifts WHERE demo=1)')
    d.execute('DELETE FROM batches WHERE medicine_id IN (SELECT id FROM medicines WHERE demo=1)')
    d.execute('DELETE FROM inv_stock WHERE item_id IN (SELECT id FROM inv_items WHERE demo=1)')
    for t in ('departments', 'shifts', 'services', 'medicines', 'buildings', 'floors', 'rooms', 'beds', 'inv_categories', 'suppliers', 'inv_items'):
        d.execute('DELETE FROM %s WHERE demo=1' % t)
    d.execute('DELETE FROM batches WHERE medicine_id NOT IN (SELECT id FROM medicines)'); d.execute('DELETE FROM beds WHERE room_id NOT IN (SELECT id FROM rooms)')
    set_setting('demo_loaded', '0'); set_setting('hospital_name', 'My Hospital')
    d.execute('PRAGMA foreign_keys=ON')
