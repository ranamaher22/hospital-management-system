import math, datetime as dt
from flask import Blueprint, render_template, request, redirect, url_for, flash, g, abort
from .core import (q, q1, ex, val, now, today, need, can, audit, notify, add_charge, F, form_data, check_required, render_form, listing, like, setting,
                   badge, link, btn, acts, role_is, money, age_of, require_patient_access)

bp = Blueprint('adm', __name__)
BED_STATUS = ['Available', 'Occupied', 'Reserved', 'Cleaning', 'Maintenance']
ACTIVE = "('Requested','Admitted','Discharge Planned')"

def bed_label(b): return '%s / %s / Room %s / Bed %s' % (b['building'], b['floor'], b['room_no'], b['bed_no'])
BED_SQL = ("SELECT b.*, r.room_no, r.type, r.daily_rate, f.name floor, bl.name building FROM beds b JOIN rooms r ON r.id=b.room_id "
           "JOIN floors f ON f.id=r.floor_id JOIN buildings bl ON bl.id=f.building_id")

@bp.route('/admissions')
@need('admissions')
def list_():
    a = request.args; where, params = 'WHERE 1=1', []
    if a.get('status'): where += ' AND a.status=?'; params.append(a['status'])
    if a.get('q'): where += ' AND (p.name LIKE ? OR p.code LIKE ?)'; params += [like(a['q'])] * 2
    if role_is('doctor'): where += ' AND a.doctor_id=?'; params.append(g.user['id'])
    rows, pager = listing('a.*, p.name pname, p.code pcode, u.name dname, r.room_no, b.bed_no', 'admissions a JOIN patients p ON p.id=a.patient_id LEFT JOIN users u ON u.id=a.doctor_id LEFT JOIN beds b ON b.id=a.bed_id LEFT JOIN rooms r ON r.id=b.room_id',
                          where, params, {'date': 'a.requested_at', 'patient': 'p.name', 'status': 'a.status'}, "CASE a.status WHEN 'Requested' THEN 0 WHEN 'Admitted' THEN 1 WHEN 'Discharge Planned' THEN 2 ELSE 3 END, a.id DESC")
    out = [[(r['requested_at'] or '')[:16], '%s · %s' % (r['pcode'], r['pname']) + (' 🚑' if r['emergency'] else ''), r['dname'] or '—', ('%s-%s' % (r['room_no'], r['bed_no'])) if r['bed_no'] else '—', (r['admitted_at'] or '—')[:16], badge(r['status']),
            link(url_for('adm.view', aid=r['id']), 'Open', 'btn sm primary')] for r in rows]
    return render_template('list.html', title='Admissions & discharge', rows=out, pager=pager, cols=[('Requested', 'date'), ('Patient', 'patient'), ('Doctor', None), ('Bed', None), ('Admitted', None), ('Status', 'status'), ('', None)],
        filter_fields=[F('q', 'Patient'), F('status', 'Status', 'select', options=[(s, s) for s in ('Requested', 'Admitted', 'Discharge Planned', 'Discharged', 'Cancelled')])],
        actions=acts(link(url_for('adm.emergency'), '🚑 Emergency registration', 'btn danger') if can('admissions', 'w') else '', link(url_for('adm.new'), '+ Admit patient', 'btn primary') if can('admissions', 'w') else ''))

@bp.route('/admissions/new', methods=['GET', 'POST'])
@need('admissions', 'w')
def new():
    patient_sql = "SELECT id,code,name FROM patients WHERE status='Active'"
    patient_args = []
    if role_is('doctor'):
        patient_sql += " AND (EXISTS (SELECT 1 FROM appointments a WHERE a.patient_id=patients.id AND a.doctor_id=? AND a.status NOT IN ('Cancelled','No Show')) OR EXISTS (SELECT 1 FROM consultations c WHERE c.patient_id=patients.id AND c.doctor_id=?) OR EXISTS (SELECT 1 FROM admissions ad WHERE ad.patient_id=patients.id AND ad.doctor_id=? AND ad.status!='Cancelled'))"
        patient_args = [g.user['id']] * 3
    patient_sql += ' ORDER BY name LIMIT 2000'
    pts = [(p['id'], '%s · %s' % (p['code'], p['name'])) for p in q(patient_sql, patient_args)]
    docs = [(d['id'], d['name']) for d in q("SELECT id,name FROM users WHERE role='doctor' AND active=1" + (' AND id=?' if role_is('doctor') else '') + ' ORDER BY name', (g.user['id'],) if role_is('doctor') else ())]
    fl = [F('patient_id', 'Patient', 'select', required=True, options=[('', 'Select patient')] + pts, wide=True), F('doctor_id', 'Responsible doctor', 'select', options=[('', '—')] + docs), F('reason', 'Reason for admission', 'textarea', required=True, wide=True)]
    vals = {'patient_id': request.args.get('patient_id', ''), 'doctor_id': g.user['id'] if g.user['role'] == 'doctor' else ''}
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        if role_is('doctor'):
            vals['doctor_id'] = str(g.user['id'])
            if vals.get('patient_id') and not q1("SELECT 1 FROM patients p WHERE p.id=? AND (EXISTS (SELECT 1 FROM appointments a WHERE a.patient_id=p.id AND a.doctor_id=? AND a.status NOT IN ('Cancelled','No Show')) OR EXISTS (SELECT 1 FROM consultations c WHERE c.patient_id=p.id AND c.doctor_id=?) OR EXISTS (SELECT 1 FROM admissions ad WHERE ad.patient_id=p.id AND ad.doctor_id=? AND ad.status!='Cancelled'))", (vals['patient_id'], g.user['id'], g.user['id'], g.user['id'])):
                errs.append('You can only request admission for a patient assigned to you.')
        if not errs and q1('SELECT 1 FROM admissions WHERE patient_id=? AND status IN ' + ACTIVE, (vals['patient_id'],)): errs.append('This patient already has an active admission or admission request.')
        if errs:
            for e in errs: flash(e, 'error')
        else:
            aid = ex('INSERT INTO admissions(patient_id,doctor_id,status,reason,requested_at,requested_by) VALUES(?,?,?,?,?,?)', (vals['patient_id'], vals['doctor_id'] or None, 'Requested', vals['reason'], now(), g.user['id']))
            audit('Admission request', '#%s' % aid); flash('Admission request created. Assign a bed to admit the patient.', 'success'); return redirect(url_for('adm.view', aid=aid))
    return render_form('Admission request', fl, vals, 'Create request', url_for('adm.list_'))

@bp.route('/admissions/emergency', methods=['GET', 'POST'])
def emergency():
    if not g.user: return redirect(url_for('auth.login'))
    if not (can('admissions', 'w') or can('patients', 'w')): abort(403)
    fl = [F('name', 'Patient name (leave empty if unknown)'), F('gender', 'Gender', 'select', options=[('', 'Unknown'), ('Male', 'Male'), ('Female', 'Female')]), F('age', 'Approximate age', 'number'),
          F('phone', 'Phone / relative phone'), F('reason', 'Emergency complaint', 'textarea', wide=True, required=True)]
    vals = {}
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        if errs:
            for e in errs: flash(e, 'error')
        else:
            dob = ''
            if vals['age'].isdigit(): dob = '%d-01-01' % (dt.date.today().year - int(vals['age']))
            pid = ex('INSERT INTO patients(name,dob,gender,phone,medical_history,created_at) VALUES(?,?,?,?,?,?)', (vals['name'] or 'Unknown patient (emergency)', dob, vals['gender'], vals['phone'] or '-', 'Registered through emergency. Complete the details later.', now()))
            ex('UPDATE patients SET code=? WHERE id=?', ('P%05d' % pid, pid))
            emergency_doctor = g.user['id'] if role_is('doctor') else None
            aid = ex('INSERT INTO admissions(patient_id,doctor_id,status,reason,requested_at,requested_by,emergency) VALUES(?,?,?,?,?,?,1)', (pid, emergency_doctor, 'Requested', vals['reason'], now(), g.user['id']))
            for r in ('doctor', 'nurse', 'hospadmin'): notify('EMERGENCY patient registered: %s' % (vals['name'] or 'Unknown'), url_for('adm.view', aid=aid), role=r)
            audit('Emergency registration', 'P%05d' % pid); flash('Emergency patient registered (P%05d). Medical care can start now; complete the patient details later.' % pid, 'success')
            return redirect(url_for('adm.view', aid=aid) if can('admissions') else url_for('pat.profile', pid=pid))
    return render_form('Emergency registration', fl, vals, 'Register emergency patient', url_for('adm.list_'),
                       note='Fast registration for urgent cases. Only the minimum is needed so treatment is never delayed. Complete the full patient record afterwards.')

@bp.route('/admissions/<int:aid>')
@need('admissions')
def view(aid):
    a = q1('SELECT a.*, p.name pname, p.code pcode, p.allergies, p.dob, u.name dname FROM admissions a JOIN patients p ON p.id=a.patient_id LEFT JOIN users u ON u.id=a.doctor_id WHERE a.id=?', (aid,))
    if not a: abort(404)
    if role_is('doctor') and a['doctor_id'] != g.user['id']: abort(404)
    bed = q1(BED_SQL + ' WHERE b.id=?', (a['bed_id'],)) if a['bed_id'] else None
    free = [(b['id'], bed_label(b)) for b in q(BED_SQL + " WHERE b.status='Available' ORDER BY bl.name, f.name, r.room_no, b.bed_no")] if a['status'] == 'Requested' else []
    vit = q('SELECT v.*, u.name by_name FROM vitals v LEFT JOIN users u ON u.id=v.recorded_by WHERE v.admission_id=? ORDER BY v.id DESC LIMIT 15', (aid,))
    notes = q('SELECT n.*, u.name author FROM notes n LEFT JOIN users u ON u.id=n.author_id WHERE n.admission_id=? ORDER BY n.id DESC LIMIT 30', (aid,))
    days = max(1, math.ceil((dt.datetime.now() - dt.datetime.strptime(a['admitted_at'], '%Y-%m-%d %H:%M:%S')).total_seconds() / 86400)) if a['admitted_at'] and not a['discharged_at'] else None
    unbilled = val('SELECT SUM(amount) FROM charges WHERE patient_id=? AND invoice_id IS NULL', (a['patient_id'],))
    owed = val("SELECT SUM(total-paid) FROM invoices WHERE patient_id=? AND status IN ('Unpaid','Partially Paid')", (a['patient_id'],))
    return render_template('admission.html', title='Admission · %s' % a['pname'], a=a, bed=bed, bed_label=bed_label, free=free, vit=vit, notes=notes, days=days, unbilled=unbilled, owed=owed,
                           clinical=role_is('doctor', 'nurse'), doctor=role_is('doctor'), w=can('admissions', 'w'))

def get_adm(aid):
    a = q1('SELECT * FROM admissions WHERE id=?', (aid,))
    if not a: abort(404)
    if role_is('doctor') and a['doctor_id'] != g.user['id']: abort(404)
    return a

@bp.route('/admissions/<int:aid>/assign', methods=['POST'])
@need('admissions', 'w')
def assign(aid):
    a = get_adm(aid); bid = request.form.get('bed_id', type=int)
    b = q1("SELECT * FROM beds WHERE id=? AND status='Available'", (bid,))
    if a['status'] != 'Requested' or not b: flash('Choose an available bed for a pending admission request.', 'error')
    else:
        ex("UPDATE beds SET status='Occupied' WHERE id=?", (bid,)); ex("UPDATE admissions SET status='Admitted', bed_id=?, admitted_at=? WHERE id=?", (bid, now(), aid))
        notify('You have been admitted to the hospital', '/portal', patient_id=a['patient_id']); audit('Admitted patient', 'admission #%s bed %s' % (aid, bid)); flash('Patient admitted and bed assigned.', 'success')
    return redirect(url_for('adm.view', aid=aid))

@bp.route('/admissions/<int:aid>/cancel', methods=['POST'])
@need('admissions', 'w')
def cancel(aid):
    a = get_adm(aid)
    if a['status'] == 'Requested': ex("UPDATE admissions SET status='Cancelled' WHERE id=?", (aid,)); audit('Cancelled admission request', '#%s' % aid); flash('Admission request cancelled.', 'success')
    return redirect(url_for('adm.list_'))

@bp.route('/admissions/<int:aid>/vitals', methods=['POST'])
@need('admissions', 'w')
def vitals(aid):
    a = get_adm(aid)
    if not role_is('doctor', 'nurse') or a['status'] not in ('Admitted', 'Discharge Planned'): abort(403)
    f = request.form; keys = ('bp', 'heart_rate', 'temperature', 'spo2', 'resp_rate', 'weight')
    if not any(f.get(k, '').strip() for k in keys): flash('Enter at least one measurement.', 'error')
    else:
        ex('INSERT INTO vitals(patient_id,admission_id,bp,heart_rate,temperature,spo2,resp_rate,weight,note,recorded_by,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
           [a['patient_id'], aid] + [f.get(k, '').strip() for k in keys] + [f.get('note', '').strip(), g.user['id'], now()]); audit('Inpatient vitals', 'admission #%s' % aid); flash('Vital signs saved.', 'success')
    return redirect(url_for('adm.view', aid=aid))

@bp.route('/admissions/<int:aid>/note', methods=['POST'])
@need('admissions', 'w')
def note(aid):
    a = get_adm(aid); t = request.form.get('text', '').strip()
    if not role_is('doctor', 'nurse') or a['status'] not in ('Admitted', 'Discharge Planned'): abort(403)
    if t: ex('INSERT INTO notes(patient_id,admission_id,kind,text,author_id,created_at) VALUES(?,?,?,?,?,?)', (a['patient_id'], aid, 'Progress' if g.user['role'] == 'doctor' else 'Nursing', t, g.user['id'], now())); flash('Note saved.', 'success')
    return redirect(url_for('adm.view', aid=aid))

@bp.route('/admissions/<int:aid>/decide', methods=['POST'])
@need('admissions', 'w')
def decide(aid):
    a = get_adm(aid)
    if not role_is('doctor'): abort(403)
    s = request.form.get('summary', '').strip()
    if a['status'] not in ('Admitted', 'Discharge Planned'): flash('Only admitted patients can be discharged.', 'error')
    elif not s: flash('Write the discharge summary.', 'error')
    else:
        ex("UPDATE admissions SET status='Discharge Planned', decision_at=COALESCE(decision_at,?), summary=? WHERE id=?", (now(), s, aid))
        notify('Discharge decision recorded. Please complete the discharge.', url_for('adm.view', aid=aid), role='nurse'); notify('Discharge decision recorded.', url_for('adm.view', aid=aid), role='hospadmin')
        audit('Discharge decision', 'admission #%s' % aid); flash('Discharge decision and summary saved.', 'success')
    return redirect(url_for('adm.view', aid=aid))

@bp.route('/admissions/<int:aid>/discharge', methods=['POST'])
@need('admissions', 'w')
def discharge(aid):
    a = get_adm(aid)
    if a['status'] != 'Discharge Planned' or not (a['summary'] or '').strip(): flash('A discharge decision with a summary is required first.', 'error'); return redirect(url_for('adm.view', aid=aid))
    unbilled = val('SELECT SUM(amount) FROM charges WHERE patient_id=? AND invoice_id IS NULL', (a['patient_id'],))
    owed = val("SELECT SUM(total-paid) FROM invoices WHERE patient_id=? AND status IN ('Unpaid','Partially Paid')", (a['patient_id'],))
    if (unbilled or owed) and not request.form.get('override'):
        flash('The patient still has unsettled charges (%s). Settle the bill first, or tick "Discharge with outstanding balance" to continue.' % money((unbilled or 0) + (owed or 0)), 'error'); return redirect(url_for('adm.view', aid=aid))
    bed = q1('SELECT b.*, r.daily_rate, r.room_no FROM beds b JOIN rooms r ON r.id=b.room_id WHERE b.id=?', (a['bed_id'],))
    days = max(1, math.ceil((dt.datetime.now() - dt.datetime.strptime(a['admitted_at'], '%Y-%m-%d %H:%M:%S')).total_seconds() / 86400))
    if bed and bed['daily_rate']: add_charge(a['patient_id'], 'Room %s stay (%d day%s)' % (bed['room_no'], days, '' if days == 1 else 's'), days, bed['daily_rate'], 'admission', aid)
    if bed: ex("UPDATE beds SET status='Cleaning' WHERE id=?", (bed['id'],))
    ex("UPDATE admissions SET status='Discharged', discharged_at=? WHERE id=?", (now(), aid))
    notify('You have been discharged. Your discharge summary is in your medical history.', '/portal/history', patient_id=a['patient_id']); notify('Room charges were added to the final bill.', '/billing', role='accountant')
    audit('Completed discharge', 'admission #%s' % aid); flash('Discharge completed. The bed is marked "Cleaning". Room charges were added to the bill.', 'success')
    return redirect(url_for('adm.list_'))

# ---------------------------------------------------------------- rooms & beds
@bp.route('/beds')
@need('beds')
def beds():
    rows = q(BED_SQL + ' ORDER BY bl.name, f.name, r.room_no, b.bed_no')
    adm = {r['bed_id']: r for r in q("SELECT a.bed_id, a.id, p.name FROM admissions a JOIN patients p ON p.id=a.patient_id WHERE a.status IN ('Admitted','Discharge Planned')")}
    tree = {}
    for b in rows: tree.setdefault(b['building'], {}).setdefault(b['floor'], {}).setdefault((b['room_no'], b['type'], b['daily_rate']), []).append(b)
    counts = {s: sum(1 for b in rows if b['status'] == s) for s in BED_STATUS}
    return render_template('beds.html', title='Rooms & beds', tree=tree, counts=counts, adm=adm, statuses=BED_STATUS, w=can('beds', 'w'),
                           buildings=q('SELECT * FROM buildings ORDER BY name'), floors=q('SELECT f.*, b.name bname FROM floors f JOIN buildings b ON b.id=f.building_id ORDER BY b.name, f.name'),
                           rooms=q('SELECT r.*, f.name fname, b.name bname FROM rooms r JOIN floors f ON f.id=r.floor_id JOIN buildings b ON b.id=f.building_id ORDER BY b.name, f.name, r.room_no'))

@bp.route('/beds/add/<what>', methods=['POST'])
@need('beds', 'w')
def add(what):
    f = request.form; n = f.get('name', '').strip()
    if what == 'building' and n: ex('INSERT INTO buildings(name) VALUES(?)', (n,))
    elif what == 'floor' and n and q1('SELECT 1 FROM buildings WHERE id=?', (f.get('parent'),)): ex('INSERT INTO floors(building_id,name) VALUES(?,?)', (f['parent'], n))
    elif what == 'room' and n and q1('SELECT 1 FROM floors WHERE id=?', (f.get('parent'),)):
        try: rate = float(f.get('rate') or 0)
        except ValueError: rate = 0
        ex('INSERT INTO rooms(floor_id,room_no,type,daily_rate) VALUES(?,?,?,?)', (f['parent'], n, f.get('type', 'General'), rate))
    elif what == 'bed' and n and q1('SELECT 1 FROM rooms WHERE id=?', (f.get('parent'),)): ex('INSERT INTO beds(room_id,bed_no) VALUES(?,?)', (f['parent'], n))
    else: flash('Fill in the name and choose where to add it.', 'error'); return redirect(url_for('adm.beds'))
    audit('Added %s' % what, n); flash('%s added.' % what.capitalize(), 'success'); return redirect(url_for('adm.beds'))

@bp.route('/beds/<int:bid>/status', methods=['POST'])
@need('beds', 'w')
def bed_status(bid):
    st = request.form.get('status')
    if st not in BED_STATUS: abort(400)
    if q1("SELECT 1 FROM admissions WHERE bed_id=? AND status IN ('Admitted','Discharge Planned')", (bid,)): flash('This bed has an admitted patient. Discharge the patient first.', 'error')
    elif st == 'Occupied': flash('A bed becomes Occupied only when a patient is admitted to it.', 'error')
    else: ex('UPDATE beds SET status=? WHERE id=?', (st, bid)); audit('Bed status', '#%s → %s' % (bid, st)); flash('Bed status updated.', 'success')
    return redirect(url_for('adm.beds'))
