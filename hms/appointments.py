import calendar, datetime as dt, sqlite3
from flask import Blueprint, render_template, request, redirect, url_for, flash, g, abort, jsonify
from .core import (q, q1, ex, val, now, today, need, can, audit, notify, F, form_data, check_required, render_form, listing, like, setting,
                   badge, link, btn, acts, valid_date, valid_time, role_is, patient_label)

bp = Blueprint('appt', __name__)
STATUSES = ['Pending', 'Confirmed', 'Checked In', 'In Progress', 'Completed', 'Cancelled', 'No Show']
TRANS = {'Pending': ['Confirmed', 'Checked In', 'Cancelled', 'No Show'], 'Confirmed': ['Checked In', 'Cancelled', 'No Show'],
         'Checked In': ['Cancelled', 'No Show'], 'In Progress': [], 'Completed': [], 'Cancelled': [], 'No Show': []}
ACTIVE = "('Cancelled','No Show')"

def to_min(t): h, m = t.split(':'); return int(h) * 60 + int(m)
def to_hm(m): return '%02d:%02d' % (m // 60, m % 60)

def free_slots(doctor_id, date, exclude_id=0):
    """Free time slots for a doctor on a date, based on the doctor's schedule (or the hospital working hours) and existing bookings."""
    d = dt.date.fromisoformat(date)
    doc = q1("SELECT * FROM users WHERE id=? AND role='doctor' AND active=1", (doctor_id,))
    if not doc or doc['emp_status'] != 'Active': return []
    if val('SELECT COUNT(*) FROM doctor_schedules WHERE user_id=?', (doctor_id,)):
        wins = [(r['start_time'], r['end_time']) for r in q('SELECT * FROM doctor_schedules WHERE user_id=? AND weekday=?', (doctor_id, d.weekday()))]
    else:
        wins = [(setting('work_start'), setting('work_end'))]
    step = max(5, int(setting('slot_minutes') or 30))
    booked = {r['time'] for r in q('SELECT time FROM appointments WHERE doctor_id=? AND date=? AND status NOT IN ' + ACTIVE + ' AND id!=?', (doctor_id, date, exclude_id))}
    out = []
    for s, e in wins:
        t = to_min(s)
        while t + step <= to_min(e):
            hm = to_hm(t)
            if hm not in booked: out.append(hm)
            t += step
    if date == today():
        cur = dt.datetime.now().hour * 60 + dt.datetime.now().minute
        out = [t for t in out if to_min(t) > cur]
    return sorted(set(out))

def book(patient_id, doctor_id, date, time, reason='', status='Confirmed', exclude_id=0):
    """Create (or validate) an appointment. Returns (appointment_id, error)."""
    if not valid_date(date) or not valid_time(time): return None, 'Choose a valid date and time.'
    if date < today(): return None, 'The appointment date cannot be in the past.'
    if not q1('SELECT 1 FROM patients WHERE id=? AND status=?', (patient_id, 'Active')): return None, 'The patient was not found or is not active.'
    doc = q1("SELECT * FROM users WHERE id=? AND role='doctor' AND active=1", (doctor_id,))
    if not doc: return None, 'Choose a doctor.'
    if time not in free_slots(doctor_id, date, exclude_id):
        if q1('SELECT 1 FROM appointments WHERE doctor_id=? AND date=? AND time=? AND status NOT IN ' + ACTIVE + ' AND id!=?', (doctor_id, date, time, exclude_id)):
            return None, 'This doctor already has an appointment at that time. Please choose another time.'
        return None, 'The doctor is not available at that time (outside the working schedule).'
    if q1('SELECT 1 FROM appointments WHERE patient_id=? AND date=? AND time=? AND status NOT IN ' + ACTIVE + ' AND id!=?', (patient_id, date, time, exclude_id)):
        return None, 'The patient already has another appointment at that time.'
    try:
        if exclude_id:
            ex('UPDATE appointments SET doctor_id=?, dept_id=?, date=?, time=?, reason=?, reminded=0 WHERE id=?', (doctor_id, doc['dept_id'], date, time, reason, exclude_id))
            aid = exclude_id
        else:
            aid = ex('INSERT INTO appointments(patient_id,doctor_id,dept_id,date,time,status,reason,created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?)',
                     (patient_id, doctor_id, doc['dept_id'], date, time, status, reason, g.user['id'] if g.get('user') else None, now()))
    except sqlite3.IntegrityError:
        return None, 'This patient or doctor already has an appointment at that time. Please choose another slot.'
    msg = 'Appointment %s with %s on %s at %s' % ('rescheduled' if exclude_id else 'confirmed', doc['name'], date, time)
    notify(msg, '/portal/appointments', patient_id=patient_id)
    notify('New appointment: %s at %s' % (date, time), '/appointments', user_id=doctor_id)
    return aid, ''

@bp.route('/appointments/slots')
def slots():
    if not g.user: return jsonify([])
    did = g.user['id'] if role_is('doctor') else request.args.get('doctor_id', type=int); date = request.args.get('date', '')
    if not did or not valid_date(date) or date < today(): return jsonify([])
    return jsonify(free_slots(did, date, request.args.get('exclude', 0, type=int) or 0))

def appt_fields(edit=False):
    depts = [(d['id'], d['name']) for d in q('SELECT id,name FROM departments WHERE active=1 ORDER BY name')]
    docs = [(d['id'], d['name'] + (' — ' + d['specialty'] if d['specialty'] else ''), d['dept_id'] or '') for d in
            q("SELECT id,name,specialty,dept_id FROM users WHERE role='doctor' AND active=1 AND emp_status='Active'" + (' AND id=?' if role_is('doctor') else '') + ' ORDER BY name', (g.user['id'],) if role_is('doctor') else ())]
    f = []
    if not edit:
        patient_sql = "SELECT id,code,name FROM patients WHERE status='Active'"
        patient_args = []
        if role_is('doctor'):
            patient_sql += " AND (EXISTS (SELECT 1 FROM appointments a WHERE a.patient_id=patients.id AND a.doctor_id=? AND a.status NOT IN ('Cancelled','No Show')) OR EXISTS (SELECT 1 FROM consultations c WHERE c.patient_id=patients.id AND c.doctor_id=?) OR EXISTS (SELECT 1 FROM admissions ad WHERE ad.patient_id=patients.id AND ad.doctor_id=? AND ad.status!='Cancelled'))"
            patient_args = [g.user['id']] * 3
        patient_sql += ' ORDER BY name LIMIT 2000'
        pts = [(p['id'], '%s · %s' % (p['code'], p['name'])) for p in q(patient_sql, patient_args)]
        f.append(F('patient_id', 'Patient', 'select', required=True, options=[('', 'Select patient')] + pts, wide=True))
    f += [F('dept_id', 'Department', 'select', options=[('', 'All departments')] + depts), F('doctor_id', 'Doctor', 'select', required=True, options=[('', 'Select doctor')] + docs),
          F('date', 'Date', 'date', required=True, min_date=today()), F('time', 'Time (free slots appear after choosing doctor and date)', 'select', required=True, options=[('', 'Choose doctor and date first')]),
          F('reason', 'Reason for visit', 'textarea', wide=True, rows=2)]
    return f

@bp.route('/appointments')
@need('appointments')
def list_():
    a = request.args; where, params = 'WHERE 1=1', []
    if role_is('doctor'): where += ' AND a.doctor_id=?'; params.append(g.user['id'])
    if a.get('q'): where += ' AND (p.name LIKE ? OR p.code LIKE ? OR p.phone LIKE ?)'; params += [like(a['q'])] * 3
    if a.get('date'): where += ' AND a.date=?'; params.append(a['date'])
    if a.get('status'): where += ' AND a.status=?'; params.append(a['status'])
    if a.get('doctor_id') and not role_is('doctor'): where += ' AND a.doctor_id=?'; params.append(a['doctor_id'])
    rows, pager = listing('a.*, p.name pname, p.code pcode, u.name dname, d.name dept', 'appointments a JOIN patients p ON p.id=a.patient_id JOIN users u ON u.id=a.doctor_id LEFT JOIN departments d ON d.id=a.dept_id',
                          where, params, {'date': 'a.date', 'time': 'a.time', 'patient': 'p.name', 'doctor': 'u.name', 'status': 'a.status'}, 'a.date DESC, a.time DESC')
    w = can('appointments', 'w'); out = []
    for r in rows:
        ops = []
        if w:
            if 'Checked In' in TRANS[r['status']]: ops.append(btn(url_for('appt.status', aid=r['id']), 'Check in', fields={'to': 'Checked In'}, cls='btn sm primary'))
            if 'Confirmed' in TRANS[r['status']] and r['status'] == 'Pending': ops.append(btn(url_for('appt.status', aid=r['id']), 'Confirm', fields={'to': 'Confirmed'}))
            if r['status'] in ('Pending', 'Confirmed', 'Checked In'): ops.append(link(url_for('appt.edit', aid=r['id']), 'Reschedule', 'btn sm'))
            if 'No Show' in TRANS[r['status']]: ops.append(btn(url_for('appt.status', aid=r['id']), 'No show', 'Mark this appointment as No Show?', fields={'to': 'No Show'}))
            if 'Cancelled' in TRANS[r['status']]: ops.append(btn(url_for('appt.status', aid=r['id']), 'Cancel', 'Cancel this appointment?', cls='btn sm danger', fields={'to': 'Cancelled'}))
        out.append([r['date'], r['time'], link(url_for('pat.profile', pid=r['patient_id']), '%s · %s' % (r['pcode'], r['pname'])) if can('patients') else r['pname'],
                    r['dname'], r['dept'] or '—', badge(r['status']), acts(*ops)])
    docs = [(d['id'], d['name']) for d in q("SELECT id,name FROM users WHERE role='doctor' ORDER BY name")]
    ff = [F('q', 'Patient', placeholder='Name, ID or phone'), F('date', 'Date', 'date'), F('status', 'Status', 'select', options=[(s, s) for s in STATUSES])]
    if not role_is('doctor'): ff.append(F('doctor_id', 'Doctor', 'select', options=docs))
    return render_template('list.html', title='Appointments', rows=out, pager=pager, filter_fields=ff,
        cols=[('Date', 'date'), ('Time', 'time'), ('Patient', 'patient'), ('Doctor', 'doctor'), ('Department', None), ('Status', 'status'), ('', None)],
        actions=acts(link(url_for('appt.calendar'), 'Calendar', 'btn'), link(url_for('appt.waiting'), 'Waiting list', 'btn'),
                     link(url_for('appt.new'), '+ New appointment', 'btn primary') if w else ''))

@bp.route('/appointments/new', methods=['GET', 'POST'])
@need('appointments', 'w')
def new():
    fl = appt_fields(); vals = {'patient_id': request.args.get('patient_id', ''), 'date': today()}
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        if role_is('doctor'):
            vals['doctor_id'] = str(g.user['id'])
            if vals.get('patient_id') and not q1("SELECT 1 FROM patients p WHERE p.id=? AND (EXISTS (SELECT 1 FROM appointments a WHERE a.patient_id=p.id AND a.doctor_id=? AND a.status NOT IN ('Cancelled','No Show')) OR EXISTS (SELECT 1 FROM consultations c WHERE c.patient_id=p.id AND c.doctor_id=?) OR EXISTS (SELECT 1 FROM admissions ad WHERE ad.patient_id=p.id AND ad.doctor_id=? AND ad.status!='Cancelled'))", (vals['patient_id'], g.user['id'], g.user['id'], g.user['id'])):
                errs.append('You can only book appointments for patients assigned to you.')
        if errs:
            for e in errs: flash(e, 'error')
        else:
            aid, err = book(int(vals['patient_id']), int(vals['doctor_id']), vals['date'], vals['time'], vals['reason'])
            if err: flash(err, 'error')
            else:
                audit('Booked appointment', '#%s' % aid); flash('Appointment confirmed. The patient was notified.', 'success')
                return redirect(url_for('appt.list_'))
    return render_form('New appointment', fl, vals, 'Book appointment', url_for('appt.list_'))

@bp.route('/appointments/<int:aid>/edit', methods=['GET', 'POST'])
@need('appointments', 'w')
def edit(aid):
    a = q1('SELECT * FROM appointments WHERE id=?', (aid,))
    if not a or a['status'] not in ('Pending', 'Confirmed', 'Checked In'): abort(404)
    if role_is('doctor') and a['doctor_id'] != g.user['id']: abort(404)
    fl = appt_fields(True); vals = dict(a)
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        if errs:
            for e in errs: flash(e, 'error')
        else:
            target_doctor = g.user['id'] if role_is('doctor') else int(vals['doctor_id'])
            _, err = book(a['patient_id'], target_doctor, vals['date'], vals['time'], vals['reason'], exclude_id=aid)
            if err: flash(err, 'error')
            else: audit('Rescheduled appointment', '#%s' % aid); flash('Appointment updated.', 'success'); return redirect(url_for('appt.list_'))
    return render_form('Reschedule appointment', fl, vals, 'Save', url_for('appt.list_'), time_current=a['time'], time_exclude=aid)

@bp.route('/appointments/<int:aid>/status', methods=['POST'])
@need('appointments', 'w')
def status(aid):
    a = q1('SELECT * FROM appointments WHERE id=?', (aid,)); to = request.form.get('to', '')
    if not a or (role_is('doctor') and a['doctor_id'] != g.user['id']) or to not in TRANS.get(a['status'], []): flash('This status change is not allowed.', 'error'); return redirect(url_for('appt.list_'))
    if to == 'Checked In':
        if a['date'] != today(): flash('Patients can only be checked in on the appointment date.', 'error'); return redirect(url_for('appt.list_'))
        ex('UPDATE appointments SET status=?, checkin_at=? WHERE id=?', (to, now(), aid))
        p = q1('SELECT name FROM patients WHERE id=?', (a['patient_id'],))
        notify('%s has checked in and is waiting' % p['name'], '/consultations', user_id=a['doctor_id'])
    else:
        ex('UPDATE appointments SET status=? WHERE id=?', (to, aid))
        notify('Your appointment on %s at %s is now: %s' % (a['date'], a['time'], to), '/portal/appointments', patient_id=a['patient_id'])
    audit('Appointment status', '#%s → %s' % (aid, to)); flash('Appointment is now %s.' % to, 'success')
    return redirect(request.referrer or url_for('appt.list_'))

@bp.route('/appointments/waiting')
@need('appointments')
def waiting():
    where = "WHERE a.date=? AND a.status IN ('Checked In','In Progress')"; params = [today()]
    if role_is('doctor'): where += ' AND a.doctor_id=?'; params.append(g.user['id'])
    rows = q('SELECT a.*, p.name pname, p.code pcode, u.name dname FROM appointments a JOIN patients p ON p.id=a.patient_id JOIN users u ON u.id=a.doctor_id ' + where + ' ORDER BY a.status DESC, a.checkin_at', params)
    out = [[i + 1, r['pcode'] + ' · ' + r['pname'], r['dname'], r['time'], (r['checkin_at'] or '')[11:16], badge(r['status'])] for i, r in enumerate(rows)]
    return render_template('list.html', title='Waiting list (today)', rows=out, pager=None, cols=[('#', None), ('Patient', None), ('Doctor', None), ('Appointment', None), ('Checked in', None), ('Status', None)],
                           empty='Nobody is waiting now.', actions=link(url_for('appt.list_'), 'All appointments', 'btn'))

@bp.route('/appointments/calendar')
@need('appointments')
def calendar_():
    ym = request.args.get('month', today()[:7])
    try: y, m = int(ym[:4]), int(ym[5:7]); dt.date(y, m, 1)
    except (ValueError, IndexError): y, m = dt.date.today().year, dt.date.today().month
    where = ''; params = ['%04d-%02d' % (y, m)]
    if role_is('doctor'): where = ' AND doctor_id=?'; params.append(g.user['id'])
    counts = {r['date']: r['n'] for r in q("SELECT date, COUNT(*) n FROM appointments WHERE substr(date,1,7)=? AND status NOT IN " + ACTIVE + where + ' GROUP BY date', params)}
    weeks = calendar.Calendar(firstweekday=0).monthdatescalendar(y, m)
    prev = (dt.date(y, m, 1) - dt.timedelta(days=1)).strftime('%Y-%m'); nxt = (dt.date(y, m, 28) + dt.timedelta(days=5)).strftime('%Y-%m')
    return render_template('calendar.html', title='Appointment calendar', weeks=weeks, m=m, y=y, counts=counts, prev=prev, nxt=nxt, month_name=calendar.month_name[m])
bp.add_url_rule('/appointments/calendar', 'calendar', calendar_)
