from flask import Blueprint, render_template, request, redirect, url_for, flash, g, abort
from .core import (q, q1, ex, val, now, today, need, audit, notify, F, form_data, check_required, render_form, badge, link, btn, acts, money, age_of, setting)
from .appointments import book, appt_fields

bp = Blueprint('portal', __name__, url_prefix='/portal')

def pid(): return g.user['patient_id']
def guard():
    if not pid(): abort(403)

@bp.route('')
@need('portal')
def home():
    guard()
    ap = q("SELECT a.*, u.name doctor FROM appointments a JOIN users u ON u.id=a.doctor_id WHERE a.patient_id=? AND a.date>=? AND a.status IN ('Pending','Confirmed','Checked In') ORDER BY a.date, a.time LIMIT 5", (pid(), today()))
    res = q("SELECT * FROM orders WHERE patient_id=? AND status='Approved' ORDER BY approved_at DESC LIMIT 4", (pid(),))
    owed = val("SELECT SUM(total-paid) FROM invoices WHERE patient_id=? AND status IN ('Unpaid','Partially Paid')", (pid(),))
    notes = q('SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 5', (g.user['id'],))
    p = q1('SELECT * FROM patients WHERE id=?', (pid(),))
    return render_template('portal_home.html', title='Welcome, %s' % p['name'].split()[0], ap=ap, res=res, owed=owed, notes=notes, p=p)

@bp.route('/appointments')
@need('portal')
def appointments():
    guard()
    rows = q('SELECT a.*, u.name doctor, d.name dept FROM appointments a JOIN users u ON u.id=a.doctor_id LEFT JOIN departments d ON d.id=a.dept_id WHERE a.patient_id=? ORDER BY a.date DESC, a.time DESC', (pid(),))
    return render_template('portal_appts.html', title='My appointments', rows=rows)

@bp.route('/appointments/new', methods=['GET', 'POST'])
@need('portal')
def book_appt():
    guard()
    fl = [f for f in appt_fields() if f['name'] != 'patient_id']; vals = {'date': today()}
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        if errs:
            for e in errs: flash(e, 'error')
        else:
            aid, err = book(pid(), int(vals['doctor_id']), vals['date'], vals['time'], vals['reason'], status='Pending')
            if err: flash(err, 'error')
            else:
                notify('Patient booked an appointment on %s at %s' % (vals['date'], vals['time']), '/appointments', role='reception'); audit('Portal: booked appointment', '#%s' % aid)
                flash('Appointment booked. Reception will confirm it.', 'success'); return redirect(url_for('portal.appointments'))
    return render_form('Book an appointment', fl, vals, 'Book appointment', url_for('portal.appointments'), portal=True)

@bp.route('/appointments/<int:aid>/cancel', methods=['POST'])
@need('portal')
def cancel_appt(aid):
    guard(); a = q1('SELECT * FROM appointments WHERE id=? AND patient_id=?', (aid, pid()))
    if a and a['status'] in ('Pending', 'Confirmed'):
        ex("UPDATE appointments SET status='Cancelled' WHERE id=?", (aid,)); notify('Patient cancelled the appointment on %s at %s' % (a['date'], a['time']), '/appointments', user_id=a['doctor_id']); audit('Portal: cancelled appointment', '#%s' % aid); flash('Appointment cancelled.', 'success')
    else: flash('This appointment cannot be cancelled.', 'error')
    return redirect(url_for('portal.appointments'))

@bp.route('/results')
@need('portal')
def results():
    guard()
    audit('Patient viewed approved results', 'patient_id=%s' % pid())
    rows = q("SELECT o.*, u.name doctor FROM orders o LEFT JOIN users u ON u.id=o.doctor_id WHERE o.patient_id=? AND o.status='Approved' ORDER BY o.approved_at DESC", (pid(),))
    return render_template('portal_results.html', title='Lab results & radiology reports', rows=rows)

@bp.route('/prescriptions')
@need('portal')
def prescriptions():
    guard(); audit('Patient viewed prescriptions', 'patient_id=%s' % pid())
    rx = q('SELECT r.*, u.name doctor FROM prescriptions r LEFT JOIN users u ON u.id=r.doctor_id WHERE r.patient_id=? ORDER BY r.id DESC', (pid(),))
    data = [(r, q('SELECT i.*, m.name FROM rx_items i JOIN medicines m ON m.id=i.medicine_id WHERE i.rx_id=?', (r['id'],))) for r in rx]
    return render_template('portal_rx.html', title='My prescriptions', data=data)

@bp.route('/invoices')
@need('portal')
def invoices():
    guard(); audit('Patient viewed invoices', 'patient_id=%s' % pid())
    inv = q('SELECT * FROM invoices WHERE patient_id=? ORDER BY id DESC', (pid(),))
    pays = q("SELECT y.*, i.number FROM payments y JOIN invoices i ON i.id=y.invoice_id WHERE i.patient_id=? ORDER BY y.id DESC", (pid(),))
    return render_template('portal_inv.html', title='Invoices & payments', inv=inv, pays=pays)

@bp.route('/invoices/<int:iid>/receipt')
@need('portal')
def receipt(iid):
    guard(); i = q1('SELECT i.*, p.name pname, p.code pcode FROM invoices i JOIN patients p ON p.id=i.patient_id WHERE i.id=? AND i.patient_id=?', (iid, pid()))
    if not i: abort(404)
    return render_template('receipt.html', title='Receipt', i=i, items=q('SELECT * FROM charges WHERE invoice_id=?', (iid,)), pays=q('SELECT * FROM payments WHERE invoice_id=?', (iid,)), portal=True)

@bp.route('/history')
@need('portal')
def history():
    guard()
    audit('Patient viewed medical history', 'patient_id=%s' % pid())
    visits = q("SELECT c.*, u.name doctor FROM consultations c JOIN users u ON u.id=c.doctor_id WHERE c.patient_id=? AND c.status='Completed' ORDER BY c.id DESC", (pid(),))
    adms = q("SELECT * FROM admissions WHERE patient_id=? AND status='Discharged' ORDER BY id DESC", (pid(),))
    return render_template('portal_history.html', title='My medical history', visits=visits, adms=adms, p=q1('SELECT * FROM patients WHERE id=?', (pid(),)))

@bp.route('/profile')
@need('portal')
def profile():
    guard(); audit('Patient viewed own profile', 'patient_id=%s' % pid()); p = q1('SELECT * FROM patients WHERE id=?', (pid(),))
    return render_template('portal_profile.html', title='My profile', p=p, age=age_of(p['dob']))

@bp.route('/complaint', methods=['GET', 'POST'])
@need('portal')
def complaint():
    guard()
    if request.method == 'POST':
        m = request.form.get('message', '').strip()
        if not m: flash('Write your message first.', 'error')
        else:
            ex('INSERT INTO complaints(patient_id,message,created_at) VALUES(?,?,?)', (pid(), m, now())); notify('New complaint / inquiry from a patient', '/complaints', role='hospadmin'); notify('New complaint / inquiry from a patient', '/complaints', role='reception')
            flash('Your message was sent. We will reply as soon as possible.', 'success'); return redirect(url_for('portal.complaint'))
    return render_template('portal_complaint.html', title='Complaints & inquiries', rows=q('SELECT * FROM complaints WHERE patient_id=? ORDER BY id DESC', (pid(),)))
