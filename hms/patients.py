from flask import Blueprint, render_template, request, redirect, url_for, flash, g, abort
from werkzeug.security import generate_password_hash
from .core import (q, q1, ex, val, now, today, need, can, audit, notify, F, form_data, check_required, render_form, listing, like,
                   badge, link, btn, acts, age_of, temp_password, valid_date, role_is, doctor_patient_filter, require_patient_access)

bp = Blueprint('pat', __name__)

def fields(edit=False):
    f = [F('name', 'Full name', required=True), F('dob', 'Date of birth', 'date'),
         F('gender', 'Gender', 'select', options=[('', '—'), ('Male', 'Male'), ('Female', 'Female')]),
         F('phone', 'Phone', required=True), F('email', 'Email', 'email'), F('national_id', 'National ID'),
         F('blood_type', 'Blood type', 'select', options=[('', '—')] + [(b, b) for b in ('A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-')]),
         F('address', 'Address', wide=True), F('emergency_name', 'Emergency contact name'), F('emergency_phone', 'Emergency contact phone'),
         F('allergies', 'Allergies', 'textarea', wide=True, rows=2, help='Write "None" if the patient has no known allergies.'),
         F('medical_history', 'Medical history', 'textarea', wide=True, rows=3)]
    if edit: f.append(F('status', 'Patient status', 'select', options=[('Active', 'Active'), ('Inactive', 'Inactive')]))
    return f

def find_duplicate(d, exclude=None):
    ex_id = exclude or 0
    if d.get('national_id'):
        r = q1('SELECT * FROM patients WHERE national_id=? AND id!=?', (d['national_id'], ex_id))
        if r: return r
    return q1('SELECT * FROM patients WHERE lower(name)=lower(?) AND phone=? AND id!=?', (d['name'], d['phone'], ex_id))

@bp.route('/patients')
@need('patients')
def list_():
    term = request.args.get('q', '').strip(); st = request.args.get('status', '')
    where, params = 'WHERE 1=1', []
    if term: where += ' AND (name LIKE ? OR code LIKE ? OR phone LIKE ? OR national_id LIKE ?)'; params += [like(term)] * 4
    if st: where += ' AND status=?'; params.append(st)
    scope, scope_params = doctor_patient_filter('patients')
    where += scope; params += scope_params
    rows, pager = listing('*', 'patients', where, params, {'code': 'code', 'name': 'name', 'age': 'dob', 'created': 'created_at'}, 'id DESC')
    out = [[link(url_for('pat.profile', pid=r['id']), r['code']), link(url_for('pat.profile', pid=r['id']), r['name']), age_of(r['dob']) or '—',
            r['gender'] or '—', r['phone'], badge(r['status']),
            acts(link(url_for('pat.profile', pid=r['id']), 'Open', 'btn sm'),
                 link(url_for('appt.new', patient_id=r['id']), 'Book', 'btn sm') if can('appointments', 'w') else '')] for r in rows]
    return render_template('list.html', title='Patients', cols=[('ID', 'code'), ('Name', 'name'), ('Age', 'age'), ('Gender', None), ('Phone', None), ('Status', None), ('', None)],
                           rows=out, pager=pager, filter_fields=[F('q', 'Search', placeholder='Name, ID, phone, national ID'),
                           F('status', 'Status', 'select', options=[('Active', 'Active'), ('Inactive', 'Inactive')])],
                           actions=link(url_for('pat.new'), '+ Register patient', 'btn primary') if can('patients', 'w') else '')

@bp.route('/patients/new', methods=['GET', 'POST'])
@need('patients', 'w')
def new():
    fl = fields(); vals = {}
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        if not errs and vals['dob'] and not valid_date(vals['dob']): errs.append('Date of birth is not valid.')
        if errs:
            for e in errs: flash(e, 'error')
        else:
            dup = find_duplicate(vals)
            if dup:
                flash('This patient already exists (%s). No duplicate record was created.' % dup['code'], 'warning')
                return redirect(url_for('pat.profile', pid=dup['id']))
            pid = ex('INSERT INTO patients(name,dob,gender,phone,email,national_id,blood_type,address,emergency_name,emergency_phone,allergies,medical_history,created_at) '
                     'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)', (vals['name'], vals['dob'], vals['gender'], vals['phone'], vals['email'], vals['national_id'], vals['blood_type'],
                     vals['address'], vals['emergency_name'], vals['emergency_phone'], vals['allergies'], vals['medical_history'], now()))
            ex('UPDATE patients SET code=? WHERE id=?', ('P%05d' % pid, pid))
            audit('Registered patient', 'P%05d %s' % (pid, vals['name']))
            flash('Patient registered with ID P%05d.' % pid, 'success')
            return redirect(url_for('pat.profile', pid=pid))
    return render_form('Register new patient', fl, vals, 'Register patient', url_for('pat.list_'),
                       note='The system checks existing records first (national ID, or the same name and phone) to prevent duplicates.')

@bp.route('/patients/<int:pid>')
@need('patients')
def profile(pid):
    p = q1('SELECT * FROM patients WHERE id=?', (pid,))
    if not p: abort(404)
    require_patient_access(pid)
    audit('Viewed patient profile', p['code'])
    if role_is('doctor'):
        appts = q('SELECT a.*, u.name doctor FROM appointments a JOIN users u ON u.id=a.doctor_id WHERE a.patient_id=? AND a.doctor_id=? ORDER BY a.date DESC, a.time DESC LIMIT 15', (pid, g.user['id']))
        acct = None
    else:
        appts = q('SELECT a.*, u.name doctor FROM appointments a JOIN users u ON u.id=a.doctor_id WHERE a.patient_id=? ORDER BY a.date DESC, a.time DESC LIMIT 15', (pid,))
        acct = q1('SELECT * FROM users WHERE patient_id=?', (pid,))
    return render_template('patient.html', title=p['name'], p=p, appts=appts, acct=acct, age=age_of(p['dob']), tab='profile')

@bp.route('/patients/<int:pid>/edit', methods=['GET', 'POST'])
@need('patients', 'w')
def edit(pid):
    p = q1('SELECT * FROM patients WHERE id=?', (pid,))
    if not p: abort(404)
    require_patient_access(pid)
    fl = fields(True); vals = dict(p)
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        if not errs and vals['dob'] and not valid_date(vals['dob']): errs.append('Date of birth is not valid.')
        if not errs and find_duplicate(vals, pid): errs.append('Another patient already has the same national ID, or the same name and phone.')
        if errs:
            for e in errs: flash(e, 'error')
        else:
            ex('UPDATE patients SET name=?,dob=?,gender=?,phone=?,email=?,national_id=?,blood_type=?,address=?,emergency_name=?,emergency_phone=?,allergies=?,medical_history=?,status=? WHERE id=?',
               (vals['name'], vals['dob'], vals['gender'], vals['phone'], vals['email'], vals['national_id'], vals['blood_type'], vals['address'],
                vals['emergency_name'], vals['emergency_phone'], vals['allergies'], vals['medical_history'], vals['status'], pid))
            audit('Edited patient', p['code'])
            flash('Patient updated.', 'success'); return redirect(url_for('pat.profile', pid=pid))
    return render_form('Edit patient %s' % p['code'], fl, vals, 'Save changes', url_for('pat.profile', pid=pid))

@bp.route('/patients/<int:pid>/portal', methods=['POST'])
@need('patients', 'w')
def portal_account(pid):
    p = q1('SELECT * FROM patients WHERE id=?', (pid,))
    if not p: abort(404)
    require_patient_access(pid)
    email = request.form.get('email', '').strip().lower() or (p['email'] or '').lower()
    if not email or '@' not in email: flash('Enter a valid email for the portal account.', 'error'); return redirect(url_for('pat.profile', pid=pid))
    if q1('SELECT 1 FROM users WHERE patient_id=?', (pid,)) or q1('SELECT 1 FROM users WHERE lower(email)=?', (email,)):
        flash('A portal account already exists for this patient or this email is already used.', 'error'); return redirect(url_for('pat.profile', pid=pid))
    pw = temp_password()
    ex("INSERT INTO users(name,email,password_hash,role,patient_id,must_change,created_at) VALUES(?,?,?,?,?,1,?)",
       (p['name'], email, generate_password_hash(pw), 'patient', pid, now()))
    audit('Created portal account', p['code'])
    flash('Portal account created. Email: %s · Temporary password (show it to the patient once): %s' % (email, pw), 'success')
    return redirect(url_for('pat.profile', pid=pid))

# ---------------------------------------------------------------- electronic medical record
@bp.route('/patients/<int:pid>/emr')
@need('emr')
def emr(pid):
    p = q1('SELECT * FROM patients WHERE id=?', (pid,))
    if not p: abort(404)
    require_patient_access(pid)
    audit('Viewed medical record', p['code'])
    d = dict(p=p, age=age_of(p['dob']), tab='emr', title='Medical record · ' + p['name'])
    if role_is('doctor'):
        did = g.user['id']
        d['visits'] = q('SELECT c.*, u.name doctor FROM consultations c JOIN users u ON u.id=c.doctor_id WHERE c.patient_id=? AND c.doctor_id=? ORDER BY c.id DESC', (pid, did))
        d['vitals'] = q('SELECT v.*, u.name by_name FROM vitals v LEFT JOIN users u ON u.id=v.recorded_by WHERE v.patient_id=? AND v.recorded_by=? ORDER BY v.id DESC LIMIT 20', (pid, did))
        d['notes'] = q('SELECT n.*, u.name author FROM notes n LEFT JOIN users u ON u.id=n.author_id WHERE n.patient_id=? AND n.author_id=? ORDER BY n.id DESC LIMIT 30', (pid, did))
        rx = q('SELECT r.*, u.name doctor FROM prescriptions r LEFT JOIN users u ON u.id=r.doctor_id WHERE r.patient_id=? AND r.doctor_id=? ORDER BY r.id DESC', (pid, did))
    else:
        d['visits'] = q('SELECT c.*, u.name doctor FROM consultations c JOIN users u ON u.id=c.doctor_id WHERE c.patient_id=? ORDER BY c.id DESC', (pid,))
        d['vitals'] = q('SELECT v.*, u.name by_name FROM vitals v LEFT JOIN users u ON u.id=v.recorded_by WHERE v.patient_id=? ORDER BY v.id DESC LIMIT 20', (pid,))
        d['notes'] = q('SELECT n.*, u.name author FROM notes n LEFT JOIN users u ON u.id=n.author_id WHERE n.patient_id=? ORDER BY n.id DESC LIMIT 30', (pid,))
        rx = q('SELECT r.*, u.name doctor FROM prescriptions r LEFT JOIN users u ON u.id=r.doctor_id WHERE r.patient_id=? ORDER BY r.id DESC', (pid,))
    d['rx'] = [(r, q('SELECT i.*, m.name FROM rx_items i JOIN medicines m ON m.id=i.medicine_id WHERE i.rx_id=?', (r['id'],))) for r in rx]
    if role_is('doctor'):
        did = g.user['id']
        d['labs'] = q("SELECT * FROM orders WHERE patient_id=? AND kind='lab' AND doctor_id=? ORDER BY id DESC", (pid, did))
        d['rads'] = q("SELECT * FROM orders WHERE patient_id=? AND kind='radiology' AND doctor_id=? ORDER BY id DESC", (pid, did))
        d['adms'] = q('SELECT a.*, b.bed_no, r.room_no FROM admissions a LEFT JOIN beds b ON b.id=a.bed_id LEFT JOIN rooms r ON r.id=b.room_id WHERE a.patient_id=? AND a.doctor_id=? ORDER BY a.id DESC', (pid, did))
    else:
        d['labs'] = q("SELECT * FROM orders WHERE patient_id=? AND kind='lab' ORDER BY id DESC", (pid,))
        d['rads'] = q("SELECT * FROM orders WHERE patient_id=? AND kind='radiology' ORDER BY id DESC", (pid,))
        d['adms'] = q('SELECT a.*, b.bed_no, r.room_no FROM admissions a LEFT JOIN beds b ON b.id=a.bed_id LEFT JOIN rooms r ON r.id=b.room_id WHERE a.patient_id=? ORDER BY a.id DESC', (pid,))
    d['clinical'] = role_is('doctor', 'nurse') and can('emr', 'w')
    return render_template('emr.html', **d)

@bp.route('/patients/<int:pid>/vitals', methods=['POST'])
@need('emr', 'w')
def add_vitals(pid):
    if not role_is('doctor', 'nurse'): abort(403)
    require_patient_access(pid)
    f = request.form
    if not any(f.get(k, '').strip() for k in ('bp', 'heart_rate', 'temperature', 'spo2', 'resp_rate', 'weight')):
        flash('Enter at least one measurement.', 'error'); return redirect(url_for('pat.emr', pid=pid))
    ex('INSERT INTO vitals(patient_id,bp,heart_rate,temperature,spo2,resp_rate,weight,note,recorded_by,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)',
       (pid, f.get('bp', '').strip(), f.get('heart_rate', '').strip(), f.get('temperature', '').strip(), f.get('spo2', '').strip(),
        f.get('resp_rate', '').strip(), f.get('weight', '').strip(), f.get('note', '').strip(), g.user['id'], now()))
    audit('Recorded vitals', 'patient %s' % pid); flash('Vital signs saved.', 'success')
    return redirect(url_for('pat.emr', pid=pid))

@bp.route('/patients/<int:pid>/note', methods=['POST'])
@need('emr', 'w')
def add_note(pid):
    if not role_is('doctor', 'nurse'): abort(403)
    require_patient_access(pid)
    text = request.form.get('text', '').strip()
    if not text: flash('Write the note first.', 'error'); return redirect(url_for('pat.emr', pid=pid))
    ex('INSERT INTO notes(patient_id,kind,text,author_id,created_at) VALUES(?,?,?,?,?)', (pid, 'Medical' if g.user['role'] == 'doctor' else 'Nursing', text, g.user['id'], now()))
    audit('Added %s note' % ('medical' if g.user['role'] == 'doctor' else 'nursing'), 'patient %s' % pid); flash('Note saved.', 'success')
    return redirect(url_for('pat.emr', pid=pid))

@bp.route('/patients/<int:pid>/clinical', methods=['POST'])
@need('emr', 'w')
def update_clinical(pid):
    if not role_is('doctor'): abort(403)
    require_patient_access(pid)
    ex('UPDATE patients SET allergies=?, medical_history=? WHERE id=?', (request.form.get('allergies', '').strip(), request.form.get('medical_history', '').strip(), pid))
    audit('Updated allergies / medical history', 'patient %s' % pid); flash('Medical record updated.', 'success')
    return redirect(url_for('pat.emr', pid=pid))
