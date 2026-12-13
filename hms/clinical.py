from flask import Blueprint, render_template, request, redirect, url_for, flash, g, abort
from .core import (q, q1, ex, val, now, today, need, can, audit, notify, add_charge, badge, link, btn, acts, setting, role_is, age_of, valid_date)
from .appointments import book, free_slots

bp = Blueprint('cons', __name__)

def load(cid):
    c = q1('SELECT * FROM consultations WHERE id=?', (cid,))
    if not c or c['doctor_id'] != g.user['id']: abort(403)
    return c

@bp.route('/consultations')
@need('consultations')
def today_():
    rows = q("SELECT a.*, p.name pname, p.code pcode, p.dob, p.allergies FROM appointments a JOIN patients p ON p.id=a.patient_id WHERE a.doctor_id=? AND a.date=? AND a.status NOT IN ('Cancelled','No Show') "
             "ORDER BY CASE a.status WHEN 'In Progress' THEN 0 WHEN 'Checked In' THEN 1 ELSE 2 END, a.checkin_at, a.time", (g.user['id'], today()))
    out = []
    for r in rows:
        label = 'Continue' if r['status'] == 'In Progress' else 'View' if r['status'] == 'Completed' else 'Start consultation'
        out.append([r['time'], '%s · %s' % (r['pcode'], r['pname']), age_of(r['dob']) or '—', (r['checkin_at'] or '')[11:16] or '—', r['reason'] or '', badge(r['status']),
                    link(url_for('cons.open_', aid=r['id']), label, 'btn sm primary' if r['status'] in ('Checked In', 'In Progress') else 'btn sm')])
    return render_template('list.html', title="Today's patients", rows=out, pager=None, cols=[('Time', None), ('Patient', None), ('Age', None), ('Arrived', None), ('Reason', None), ('Status', None), ('', None)],
                           empty='No appointments for you today.', subtitle='Patients appear here after reception checks them in. You can also open a confirmed appointment directly.')

@bp.route('/consultations/open/<int:aid>')
@need('consultations', 'w')
def open_(aid):
    a = q1('SELECT * FROM appointments WHERE id=?', (aid,))
    if not a or a['doctor_id'] != g.user['id']: abort(403)
    c = q1('SELECT * FROM consultations WHERE appointment_id=?', (aid,))
    if not c:
        if a['status'] not in ('Confirmed', 'Checked In', 'Pending'): flash('This appointment cannot be opened (status: %s).' % a['status'], 'error'); return redirect(url_for('cons.today_'))
        cid = ex('INSERT INTO consultations(appointment_id,patient_id,doctor_id,created_at) VALUES(?,?,?,?)', (aid, a['patient_id'], g.user['id'], now()))
        ex("UPDATE appointments SET status='In Progress' WHERE id=?", (aid,)); audit('Started consultation', '#%s' % cid)
        return redirect(url_for('cons.page', cid=cid))
    return redirect(url_for('cons.page', cid=c['id']))

@bp.route('/consultations/<int:cid>')
@need('consultations', 'w')
def page(cid):
    c = load(cid); p = q1('SELECT * FROM patients WHERE id=?', (c['patient_id'],))
    d = dict(title='Consultation · %s' % p['name'], c=c, p=p, age=age_of(p['dob']), done=c['status'] == 'Completed')
    d['vit'] = q1('SELECT * FROM vitals WHERE appointment_id=?', (c['appointment_id'],))
    d['prev'] = q("SELECT c.created_at, c.diagnosis, c.treatment_plan, u.name doctor FROM consultations c JOIN users u ON u.id=c.doctor_id WHERE c.patient_id=? AND c.id!=? AND c.status='Completed' AND c.doctor_id=? ORDER BY c.id DESC LIMIT 3", (p['id'], cid, g.user['id']))
    rx = q("SELECT * FROM prescriptions WHERE consultation_id=? ORDER BY id", (cid,))
    d['rx'] = [(r, q('SELECT i.*, m.name FROM rx_items i JOIN medicines m ON m.id=i.medicine_id WHERE i.rx_id=?', (r['id'],))) for r in rx]
    d['meds'] = q("SELECT m.*, COALESCE((SELECT SUM(qty) FROM batches b WHERE b.medicine_id=m.id AND b.expiry>=?),0) stock FROM medicines m WHERE m.active=1 ORDER BY m.name", (today(),))
    d['labs'] = q("SELECT * FROM orders WHERE consultation_id=? AND kind='lab' AND status!='Cancelled' ORDER BY id", (cid,))
    d['rads'] = q("SELECT * FROM orders WHERE consultation_id=? AND kind='radiology' AND status!='Cancelled' ORDER BY id", (cid,))
    d['lab_services'] = q("SELECT * FROM services WHERE kind='lab' AND active=1 ORDER BY name")
    d['rad_services'] = q("SELECT * FROM services WHERE kind='radiology' AND active=1 ORDER BY name")
    d['admission'] = q1("SELECT * FROM admissions WHERE patient_id=? AND doctor_id=? AND status IN ('Requested','Admitted','Discharge Planned') ORDER BY id DESC", (p['id'], g.user['id']))
    return render_template('consult.html', **d)

@bp.route('/consultations/<int:cid>/save', methods=['POST'])
@need('consultations', 'w')
def save(cid):
    c = load(cid)
    if c['status'] == 'Completed': flash('This consultation is completed and locked.', 'error'); return redirect(url_for('cons.page', cid=cid))
    f = request.form
    ex('UPDATE consultations SET complaint=?, symptoms=?, diagnosis=?, treatment_plan=?, notes=? WHERE id=?',
       (f.get('complaint', '').strip(), f.get('symptoms', '').strip(), f.get('diagnosis', '').strip(), f.get('treatment_plan', '').strip(), f.get('notes', '').strip(), cid))
    keys = ('bp', 'heart_rate', 'temperature', 'spo2', 'resp_rate', 'weight')
    if any(f.get(k, '').strip() for k in keys):
        v = [f.get(k, '').strip() for k in keys]
        if q1('SELECT 1 FROM vitals WHERE appointment_id=?', (c['appointment_id'],)):
            ex('UPDATE vitals SET bp=?,heart_rate=?,temperature=?,spo2=?,resp_rate=?,weight=?,recorded_by=? WHERE appointment_id=?', v + [g.user['id'], c['appointment_id']])
        else:
            ex('INSERT INTO vitals(patient_id,appointment_id,bp,heart_rate,temperature,spo2,resp_rate,weight,recorded_by,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)', [c['patient_id'], c['appointment_id']] + v + [g.user['id'], now()])
    audit('Saved consultation', '#%s' % cid); flash('Consultation saved.', 'success'); return redirect(url_for('cons.page', cid=cid))

@bp.route('/consultations/<int:cid>/rx', methods=['POST'])
@need('consultations', 'w')
def add_rx(cid):
    c = load(cid)
    if c['status'] == 'Completed': abort(403)
    p = q1('SELECT * FROM patients WHERE id=?', (c['patient_id'],)); f = request.form
    ids = f.getlist('medicine_id'); added = 0
    for i, mid in enumerate(ids):
        if not mid: continue
        m = q1('SELECT * FROM medicines WHERE id=? AND active=1', (mid,))
        if not m: continue
        try: qty = max(1, int((f.getlist('qty')[i] or '1')))
        except ValueError: qty = 1
        al = (p['allergies'] or '').lower()
        if al and al != 'none' and any(w and w in al for w in (m['name'].lower().split()[0], (m['generic'] or '').lower())) and not f.get('override'):
            flash('ALLERGY WARNING: %s may conflict with the patient\'s allergies (%s). Tick "Override allergy warning" to prescribe anyway.' % (m['name'], p['allergies']), 'error'); continue
        rx = q1("SELECT * FROM prescriptions WHERE consultation_id=? AND status='Pending' ORDER BY id DESC", (cid,))
        rid = rx['id'] if rx else ex('INSERT INTO prescriptions(patient_id,consultation_id,doctor_id,created_at) VALUES(?,?,?,?)', (c['patient_id'], cid, g.user['id'], now()))
        ex('INSERT INTO rx_items(rx_id,medicine_id,dosage,frequency,duration,qty) VALUES(?,?,?,?,?,?)',
           (rid, mid, f.getlist('dosage')[i].strip(), f.getlist('frequency')[i].strip(), f.getlist('duration')[i].strip(), qty)); added += 1
    if added:
        notify('New prescription for %s' % p['name'], '/pharmacy', role='pharmacist'); audit('Added prescription items', 'consultation #%s' % cid); flash('%d medicine(s) added to the prescription and sent to the pharmacy.' % added, 'success')
    elif not get_flashed_has_error(): flash('Choose a medicine first.', 'error')
    return redirect(url_for('cons.page', cid=cid))

def get_flashed_has_error():
    from flask import get_flashed_messages
    from flask import session
    return any(cat == 'error' for cat, _ in session.get('_flashes', []))

@bp.route('/consultations/<int:cid>/rx/<int:iid>/delete', methods=['POST'])
@need('consultations', 'w')
def del_rx(cid, iid):
    load(cid)
    it = q1("SELECT i.* FROM rx_items i JOIN prescriptions r ON r.id=i.rx_id WHERE i.id=? AND r.consultation_id=? AND r.status='Pending' AND i.dispensed=0", (iid, cid))
    if it:
        ex('DELETE FROM rx_items WHERE id=?', (iid,))
        if not val('SELECT COUNT(*) FROM rx_items WHERE rx_id=?', (it['rx_id'],)): ex('DELETE FROM prescriptions WHERE id=?', (it['rx_id'],))
        flash('Medicine removed.', 'success')
    else: flash('This item was already processed by the pharmacy.', 'error')
    return redirect(url_for('cons.page', cid=cid))

@bp.route('/consultations/<int:cid>/order', methods=['POST'])
@need('consultations', 'w')
def add_order(cid):
    c = load(cid); kind = request.form.get('kind')
    if kind not in ('lab', 'radiology') or c['status'] == 'Completed': abort(403)
    n = 0; pr = request.form.get('priority', 'Routine'); pr = pr if pr in ('Routine', 'Urgent', 'STAT') else 'Routine'
    for sid in request.form.getlist('service_id'):
        s = q1('SELECT * FROM services WHERE id=? AND kind=? AND active=1', (sid, kind))
        if not s or q1("SELECT 1 FROM orders WHERE consultation_id=? AND name=? AND status!='Cancelled'", (cid, s['name'])): continue
        oid = ex('INSERT INTO orders(kind,patient_id,consultation_id,doctor_id,name,priority,price,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)',
                 (kind, c['patient_id'], cid, g.user['id'], s['name'], pr, s['price'], now(), now()))
        add_charge(c['patient_id'], s['name'], 1, s['price'], 'order', oid); n += 1
    if n:
        p = q1('SELECT name FROM patients WHERE id=?', (c['patient_id'],))
        notify('New %s request: %d test(s) for %s' % (kind, n, p['name']), '/lab' if kind == 'lab' else '/radiology', role='lab' if kind == 'lab' else 'radiology')
        audit('Requested %s' % kind, 'consultation #%s' % cid); flash('%d request(s) sent.' % n, 'success')
    else: flash('Select at least one new test or exam.', 'error')
    return redirect(url_for('cons.page', cid=cid))

@bp.route('/consultations/<int:cid>/order/<int:oid>/cancel', methods=['POST'])
@need('consultations', 'w')
def cancel_order(cid, oid):
    load(cid); o = q1("SELECT * FROM orders WHERE id=? AND consultation_id=? AND status='Pending'", (oid, cid))
    if o:
        ex("UPDATE orders SET status='Cancelled' WHERE id=?", (oid,)); ex("DELETE FROM charges WHERE source='order' AND source_id=? AND invoice_id IS NULL", (oid,)); flash('Request cancelled.', 'success')
    else: flash('Only pending requests can be cancelled.', 'error')
    return redirect(url_for('cons.page', cid=cid))

@bp.route('/consultations/<int:cid>/admit', methods=['POST'])
@need('consultations', 'w')
def admit(cid):
    c = load(cid); reason = request.form.get('reason', '').strip()
    if not reason: flash('Write the reason for admission.', 'error')
    elif q1("SELECT 1 FROM admissions WHERE patient_id=? AND status IN ('Requested','Admitted','Discharge Planned')", (c['patient_id'],)): flash('This patient already has an active admission request or admission.', 'error')
    else:
        ex('INSERT INTO admissions(patient_id,doctor_id,status,reason,requested_at,requested_by) VALUES(?,?,?,?,?,?)', (c['patient_id'], g.user['id'], 'Requested', reason, now(), g.user['id']))
        p = q1('SELECT name FROM patients WHERE id=?', (c['patient_id'],))
        for r in ('hospadmin', 'nurse'): notify('Admission requested for %s' % p['name'], '/admissions', role=r)
        audit('Requested admission', 'patient %s' % c['patient_id']); flash('Admission request sent.', 'success')
    return redirect(url_for('cons.page', cid=cid))

@bp.route('/consultations/<int:cid>/followup', methods=['POST'])
@need('consultations', 'w')
def followup(cid):
    c = load(cid); d, t = request.form.get('date', ''), request.form.get('time', '')
    aid, err = book(c['patient_id'], g.user['id'], d, t, 'Follow-up visit')
    if err: flash(err, 'error')
    else: ex('UPDATE consultations SET followup_date=? WHERE id=?', (d, cid)); audit('Scheduled follow-up', '%s %s' % (d, t)); flash('Follow-up appointment booked for %s at %s.' % (d, t), 'success')
    return redirect(url_for('cons.page', cid=cid))

@bp.route('/consultations/<int:cid>/complete', methods=['POST'])
@need('consultations', 'w')
def complete(cid):
    c = load(cid)
    if c['status'] == 'Completed': return redirect(url_for('cons.page', cid=cid))
    if not (c['diagnosis'] or '').strip(): flash('Enter and save the diagnosis before completing the consultation.', 'error'); return redirect(url_for('cons.page', cid=cid))
    a = q1('SELECT * FROM appointments WHERE id=?', (c['appointment_id'],))
    ex("UPDATE consultations SET status='Completed', completed_at=? WHERE id=?", (now(), cid)); ex("UPDATE appointments SET status='Completed' WHERE id=?", (c['appointment_id'],))
    if not q1("SELECT 1 FROM charges WHERE source='consultation' AND source_id=?", (cid,)):
        s = q1("SELECT price FROM services WHERE kind='consultation' AND active=1 AND dept_id=? ORDER BY id LIMIT 1", (a['dept_id'],)) or q1("SELECT price FROM services WHERE kind='consultation' AND active=1 AND dept_id IS NULL ORDER BY id LIMIT 1")
        add_charge(c['patient_id'], 'Consultation fee', 1, s['price'] if s else float(setting('consult_fee') or 0), 'consultation', cid)
    notify('Your visit was completed. You can see your medical history in the portal.', '/portal/history', patient_id=c['patient_id'])
    audit('Completed consultation', '#%s' % cid); flash('Consultation completed.', 'success'); return redirect(url_for('cons.today_'))
