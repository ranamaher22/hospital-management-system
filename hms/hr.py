import datetime as dt
from flask import Blueprint, render_template, request, redirect, url_for, flash, g, abort
from werkzeug.security import generate_password_hash
from .core import (q, q1, ex, val, now, today, need, can, staff_only, audit, notify, F, form_data, check_required, render_form, listing, like, setting,
                   badge, link, btn, acts, valid_date, valid_time, role_is, temp_password)
from .schema import ROLES

bp = Blueprint('hr', __name__)
WD = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
EMP = [('Active', 'Active'), ('On Leave', 'On Leave'), ('Suspended', 'Suspended'), ('Resigned', 'Resigned')]

def dept_opts(): return [('', '—')] + [(d['id'], d['name']) for d in q('SELECT id,name FROM departments WHERE active=1 ORDER BY name')]
def shift_opts(): return [('', '—')] + [(s['id'], '%s (%s–%s)' % (s['name'], s['start_time'], s['end_time'])) for s in q('SELECT * FROM shifts ORDER BY start_time')]

def person_fields(kind, edit=False):
    f = [F('name', 'Full name', required=True), F('email', 'Email (used to log in)', 'email', required=True), F('phone', 'Phone'),
         F('dept_id', 'Department', 'select', options=dept_opts()), F('job_title', 'Job title')]
    if kind == 'doctor': f.append(F('specialty', 'Specialty', required=True))
    else:
        roles = [(r, n) for r, n in ROLES.items() if r not in ('patient', 'doctor') and (r != 'sysadmin' or role_is('sysadmin'))]
        f.append(F('role', 'Role (decides what the user can access)', 'select', required=True, options=roles))
    f += [F('shift_id', 'Shift', 'select', options=shift_opts()), F('emp_status', 'Employee status', 'select', options=EMP)]
    return f

def save_person(kind, vals, uid=None):
    if q1('SELECT 1 FROM users WHERE lower(email)=lower(?) AND id!=?', (vals['email'], uid or 0)): return None, 'This email is already used by another account.'
    role = 'doctor' if kind == 'doctor' else vals['role']
    if role == 'sysadmin' and not role_is('sysadmin'): return None, 'Only a system administrator can create another system administrator.'
    dept = int(vals['dept_id']) if vals.get('dept_id') else None; shift = int(vals['shift_id']) if vals.get('shift_id') else None
    if uid:
        ex('UPDATE users SET name=?,email=?,phone=?,dept_id=?,job_title=?,specialty=?,shift_id=?,emp_status=?,role=? WHERE id=?',
           (vals['name'], vals['email'].lower(), vals['phone'], dept, vals['job_title'], vals.get('specialty', ''), shift, vals['emp_status'], role, uid))
        return uid, ''
    pw = temp_password()
    uid = ex('INSERT INTO users(name,email,password_hash,role,dept_id,phone,job_title,specialty,emp_status,shift_id,must_change,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,1,?)',
             (vals['name'], vals['email'].lower(), generate_password_hash(pw), role, dept, vals['phone'], vals['job_title'], vals.get('specialty', ''), vals['emp_status'], shift, now()))
    flash('Account created. Email: %s · Temporary password (give it to the user once): %s' % (vals['email'].lower(), pw), 'success')
    return uid, ''

# ---------------------------------------------------------------- doctors
@bp.route('/doctors')
@need('doctors')
def doctors():
    term = request.args.get('q', '').strip(); where, params = "WHERE u.role='doctor'", []
    if term: where += ' AND (u.name LIKE ? OR u.specialty LIKE ?)'; params += [like(term)] * 2
    if request.args.get('dept_id'): where += ' AND u.dept_id=?'; params.append(request.args['dept_id'])
    rows, pager = listing('u.*, d.name dept, (SELECT COUNT(*) FROM appointments a WHERE a.doctor_id=u.id AND a.date=?) today_n', 'users u LEFT JOIN departments d ON d.id=u.dept_id',
                          where, params, {'name': 'u.name', 'dept': 'd.name', 'specialty': 'u.specialty'}, 'u.name', sel=[today()])
    out = [[link(url_for('hr.doctor', uid=r['id']), r['name']), r['dept'] or '—', r['specialty'] or '—', r['phone'] or '—', r['today_n'],
            badge(r['emp_status'] if r['active'] else 'Inactive'), acts(link(url_for('hr.doctor', uid=r['id']), 'Profile', 'btn sm'),
            link(url_for('hr.doctor_edit', uid=r['id']), 'Edit', 'btn sm') if can('doctors', 'w') else '',
            btn(url_for('hr.doctor_reset_password', uid=r['id']), 'Reset login password', 'Generate a new temporary password?') if can('doctors', 'w') else '')] for r in rows]
    return render_template('list.html', title='Doctors', rows=out, pager=pager, filter_fields=[F('q', 'Search', placeholder='Name or specialty'), F('dept_id', 'Department', 'select', options=dept_opts()[1:])],
        cols=[('Name', 'name'), ('Department', 'dept'), ('Specialty', 'specialty'), ('Phone', None), ("Today's appointments", None), ('Status', None), ('', None)],
        actions=link(url_for('hr.doctor_new'), '+ Add doctor', 'btn primary') if can('doctors', 'w') else '')

@bp.route('/doctors/new', methods=['GET', 'POST'])
@need('doctors', 'w')
def doctor_new():
    fl = person_fields('doctor'); vals = {'emp_status': 'Active'}
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        if errs:
            for e in errs: flash(e, 'error')
        else:
            uid, err = save_person('doctor', vals)
            if err: flash(err, 'error')
            else: audit('Added doctor', vals['name']); return redirect(url_for('hr.doctor', uid=uid))
    return render_form('Add doctor', fl, vals, 'Add doctor', url_for('hr.doctors'), note='A login account is created for the doctor. Working days and hours are set on the doctor profile.')

@bp.route('/doctors/<int:uid>')
@need('doctors')
def doctor(uid):
    d = q1("SELECT u.*, dp.name dept FROM users u LEFT JOIN departments dp ON dp.id=u.dept_id WHERE u.id=? AND u.role='doctor'", (uid,))
    if not d: abort(404)
    sched = q('SELECT * FROM doctor_schedules WHERE user_id=? ORDER BY weekday, start_time', (uid,))
    appts = q("SELECT a.*, p.name pname, p.code pcode FROM appointments a JOIN patients p ON p.id=a.patient_id WHERE a.doctor_id=? AND a.date>=? AND a.status NOT IN ('Cancelled','No Show') ORDER BY a.date, a.time LIMIT 25", (uid, today()))
    return render_template('doctor.html', title=d['name'], d=d, sched=sched, appts=appts, WD=WD)

@bp.route('/doctors/<int:uid>/edit', methods=['GET', 'POST'])
@need('doctors', 'w')
def doctor_edit(uid):
    d = q1("SELECT * FROM users WHERE id=? AND role='doctor'", (uid,))
    if not d: abort(404)
    fl = person_fields('doctor', True); vals = dict(d)
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        if errs:
            for e in errs: flash(e, 'error')
        else:
            _, err = save_person('doctor', vals, uid)
            if err: flash(err, 'error')
            else: audit('Edited doctor', d['name']); flash('Doctor updated.', 'success'); return redirect(url_for('hr.doctor', uid=uid))
    return render_form('Edit doctor', fl, vals, 'Save changes', url_for('hr.doctor', uid=uid))

@bp.route('/doctors/<int:uid>/reset-password', methods=['POST'])
@need('doctors', 'w')
def doctor_reset_password(uid):
    d = q1("SELECT id,name,email FROM users WHERE id=? AND role='doctor'", (uid,))
    if not d: abort(404)
    pw = temp_password()
    ex('UPDATE users SET password_hash=?, must_change=1, failed=0, locked_until=NULL WHERE id=?',
       (generate_password_hash(pw), uid))
    audit('Reset doctor login password', d['name'])
    flash('New temporary password for %s (%s): %s — give it to the doctor once.' % (d['name'], d['email'], pw), 'success')
    return redirect(url_for('hr.doctor', uid=uid))


@bp.route('/doctors/<int:uid>/schedule', methods=['POST'])
@need('doctors', 'w')
def schedule_add(uid):
    wd, s, e = request.form.get('weekday', type=int), request.form.get('start', ''), request.form.get('end', '')
    if wd is None or not 0 <= wd <= 6 or not valid_time(s) or not valid_time(e) or s >= e: flash('Choose a weekday and a valid start and end time.', 'error')
    else:
        ex('INSERT INTO doctor_schedules(user_id,weekday,start_time,end_time) VALUES(?,?,?,?)', (uid, wd, s, e)); audit('Doctor schedule added', 'doctor %s' % uid); flash('Working time added.', 'success')
    return redirect(url_for('hr.doctor', uid=uid))

@bp.route('/doctors/<int:uid>/schedule/<int:sid>/delete', methods=['POST'])
@need('doctors', 'w')
def schedule_del(uid, sid):
    ex('DELETE FROM doctor_schedules WHERE id=? AND user_id=?', (sid, uid)); flash('Working time removed.', 'success'); return redirect(url_for('hr.doctor', uid=uid))

@bp.route('/doctors/<int:uid>/availability', methods=['POST'])
@need('doctors', 'w')
def availability(uid):
    st = request.form.get('status', '')
    if st in ('Active', 'On Leave', 'Suspended'):
        ex("UPDATE users SET emp_status=? WHERE id=? AND role='doctor'", (st, uid)); audit('Doctor availability', '%s → %s' % (uid, st)); flash('Availability updated. Doctors who are not Active cannot receive new appointments.', 'success')
    return redirect(url_for('hr.doctor', uid=uid))

# ---------------------------------------------------------------- staff
@bp.route('/staff')
@need('staff')
def staff():
    term = request.args.get('q', '').strip(); where, params = "WHERE u.role NOT IN ('patient','doctor')", []
    if term: where += ' AND (u.name LIKE ? OR u.job_title LIKE ? OR u.email LIKE ?)'; params += [like(term)] * 3
    if request.args.get('role'): where += ' AND u.role=?'; params.append(request.args['role'])
    rows, pager = listing('u.*, d.name dept, s.name shift', 'users u LEFT JOIN departments d ON d.id=u.dept_id LEFT JOIN shifts s ON s.id=u.shift_id', where, params,
                          {'name': 'u.name', 'role': 'u.role', 'dept': 'd.name'}, 'u.name')
    w = can('staff', 'w')
    out = [[r['name'], ROLES[r['role']], r['dept'] or '—', r['job_title'] or '—', r['shift'] or '—', r['phone'] or '—', badge(r['emp_status'] if r['active'] else 'Inactive'),
            acts(link(url_for('hr.staff_edit', uid=r['id']), 'Edit', 'btn sm') if w else '',
                 btn(url_for('hr.staff_reset_password', uid=r['id']), 'Reset password', 'Generate a new temporary password?') if w else '')] for r in rows]
    return render_template('list.html', title='Staff', rows=out, pager=pager, filter_fields=[F('q', 'Search'), F('role', 'Role', 'select', options=[(r, n) for r, n in ROLES.items() if r not in ('patient', 'doctor')])],
        cols=[('Name', 'name'), ('Role', 'role'), ('Department', 'dept'), ('Job title', None), ('Shift', None), ('Phone', None), ('Status', None), ('', None)],
        actions=link(url_for('hr.staff_new'), '+ Add staff member', 'btn primary') if w else '')

@bp.route('/staff/new', methods=['GET', 'POST'])
@need('staff', 'w')
def staff_new():
    fl = person_fields('staff'); vals = {'emp_status': 'Active'}
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        if errs:
            for e in errs: flash(e, 'error')
        else:
            uid, err = save_person('staff', vals)
            if err: flash(err, 'error')
            else: audit('Added staff member', vals['name']); return redirect(url_for('hr.staff'))
    return render_form('Add staff member', fl, vals, 'Add staff member', url_for('hr.staff'), note='A login account is created. The role decides which pages the person can open.')

@bp.route('/staff/<int:uid>/reset-password', methods=['POST'])
@need('staff', 'w')
def staff_reset_password(uid):
    u = q1("SELECT id,name,email FROM users WHERE id=? AND role NOT IN ('patient','doctor')", (uid,))
    if not u: abort(404)
    pw = temp_password()
    ex('UPDATE users SET password_hash=?, must_change=1, failed=0, locked_until=NULL WHERE id=?',
       (generate_password_hash(pw), uid))
    audit('Reset staff login password', u['name'])
    flash('New temporary password for %s (%s): %s — give it to the staff member once.' % (u['name'], u['email'], pw), 'success')
    return redirect(url_for('hr.staff'))


@bp.route('/staff/<int:uid>/edit', methods=['GET', 'POST'])
@need('staff', 'w')
def staff_edit(uid):
    u = q1("SELECT * FROM users WHERE id=? AND role NOT IN ('patient','doctor')", (uid,))
    if not u: abort(404)
    fl = person_fields('staff', True); vals = dict(u)
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        if errs:
            for e in errs: flash(e, 'error')
        else:
            _, err = save_person('staff', vals, uid)
            if err: flash(err, 'error')
            else: audit('Edited staff member', u['name']); flash('Staff member updated.', 'success'); return redirect(url_for('hr.staff'))
    return render_form('Edit staff member', fl, vals, 'Save changes', url_for('hr.staff'))

# ---------------------------------------------------------------- attendance (self service)
def shift_of(user_id):
    return q1('SELECT s.* FROM shifts s JOIN users u ON u.shift_id=s.id WHERE u.id=?', (user_id,))

@bp.route('/my/attendance')
@staff_only
def my_attendance():
    t = q1('SELECT * FROM attendance WHERE user_id=? AND date=?', (g.user['id'], today()))
    hist = q('SELECT * FROM attendance WHERE user_id=? ORDER BY date DESC LIMIT 31', (g.user['id'],))
    leaves = q('SELECT * FROM leaves WHERE user_id=? ORDER BY id DESC LIMIT 20', (g.user['id'],))
    return render_template('my_attendance.html', title='My attendance & leave', t=t, hist=hist, leaves=leaves, shift=shift_of(g.user['id']))

@bp.route('/my/attendance/in', methods=['POST'])
@staff_only
def check_in():
    if q1('SELECT 1 FROM attendance WHERE user_id=? AND date=?', (g.user['id'], today())): flash('You already checked in today.', 'error'); return redirect(url_for('hr.my_attendance'))
    late = 0; s = shift_of(g.user['id']); n = dt.datetime.now()
    if s:
        start = dt.datetime.combine(n.date(), dt.datetime.strptime(s['start_time'], '%H:%M').time()) + dt.timedelta(minutes=int(setting('late_grace_min') or 0))
        if n > start: late = int((n - dt.datetime.combine(n.date(), dt.datetime.strptime(s['start_time'], '%H:%M').time())).total_seconds() // 60)
    ex('INSERT INTO attendance(user_id,date,check_in,late_min) VALUES(?,?,?,?)', (g.user['id'], today(), now(), late))
    flash('Checked in at %s%s.' % (n.strftime('%H:%M'), ' (late by %d min)' % late if late else ''), 'success'); return redirect(url_for('hr.my_attendance'))

@bp.route('/my/attendance/out', methods=['POST'])
@staff_only
def check_out():
    a = q1('SELECT * FROM attendance WHERE user_id=? AND date=?', (g.user['id'], today()))
    if not a or a['check_out']: flash('You are not checked in, or you already checked out.', 'error'); return redirect(url_for('hr.my_attendance'))
    n = dt.datetime.now(); hours = round((n - dt.datetime.strptime(a['check_in'], '%Y-%m-%d %H:%M:%S')).total_seconds() / 3600, 2)
    ex('UPDATE attendance SET check_out=?, hours=? WHERE id=?', (now(), hours, a['id'])); flash('Checked out. Hours worked today: %s' % hours, 'success')
    return redirect(url_for('hr.my_attendance'))

@bp.route('/my/leave', methods=['POST'])
@staff_only
def leave_request():
    f = request.form; s, e = f.get('start_date', ''), f.get('end_date', '')
    if not valid_date(s) or not valid_date(e) or e < s: flash('Choose valid leave dates (the end date cannot be before the start date).', 'error')
    else:
        ex('INSERT INTO leaves(user_id,kind,start_date,end_date,reason,created_at) VALUES(?,?,?,?,?,?)', (g.user['id'], f.get('kind', 'Annual'), s, e, f.get('reason', '').strip(), now()))
        notify('Leave request from %s (%s to %s)' % (g.user['name'], s, e), '/attendance/leaves', role='hr'); flash('Leave request sent for approval.', 'success')
    return redirect(url_for('hr.my_attendance'))

# ---------------------------------------------------------------- attendance (HR management)
def on_leave(uid, d): return bool(q1("SELECT 1 FROM leaves WHERE user_id=? AND status='Approved' AND ? BETWEEN start_date AND end_date", (uid, d)))

@bp.route('/attendance')
@need('attendance')
def attendance():
    d = request.args.get('date', today())
    if not valid_date(d): d = today()
    weekend = d and dt.date.fromisoformat(d).weekday() in {int(x) for x in setting('weekend_days').split(',') if x.strip().isdigit()}
    users = q("SELECT u.*, s.name shift FROM users u LEFT JOIN shifts s ON s.id=u.shift_id WHERE u.role!='patient' AND u.active=1 AND u.emp_status='Active' ORDER BY u.name")
    recs = {r['user_id']: r for r in q('SELECT * FROM attendance WHERE date=?', (d,))}
    out = []
    for u in users:
        r = recs.get(u['id'])
        st = ('Late' if r['late_min'] else 'Present') if r else ('On Leave' if on_leave(u['id'], d) else ('Weekend' if weekend else 'Absent'))
        out.append([u['name'], ROLES[u['role']], u['shift'] or '—', (r['check_in'] or '')[11:16] if r else '—', (r['check_out'] or '')[11:16] if r and r['check_out'] else '—',
                    r['hours'] if r and r['hours'] else '—', r['late_min'] if r and r['late_min'] else '—', badge(st) if st != 'Weekend' else 'Weekend'])
    return render_template('list.html', title='Attendance', rows=out, pager=None, cols=[('Employee', None), ('Role', None), ('Shift', None), ('Check-in', None), ('Check-out', None), ('Hours', None), ('Late (min)', None), ('Status', None)],
        filter_fields=[F('date', 'Date', 'date')], subtitle='Attendance for %s. Check-in and check-out times are recorded automatically by the system.' % d,
        actions=acts(link(url_for('hr.leaves'), 'Leave requests', 'btn'), link(url_for('hr.shifts'), 'Shifts', 'btn'), link(url_for('rep.show', key='attendance'), 'Attendance report', 'btn')))

@bp.route('/attendance/shifts', methods=['GET', 'POST'])
@need('attendance')
def shifts():
    if request.method == 'POST':
        if not can('attendance', 'w'): abort(403)
        n, s, e = request.form.get('name', '').strip(), request.form.get('start', ''), request.form.get('end', '')
        if not n or not valid_time(s) or not valid_time(e): flash('Enter a shift name and valid times.', 'error')
        else: ex('INSERT INTO shifts(name,start_time,end_time) VALUES(?,?,?)', (n, s, e)); audit('Added shift', n); flash('Shift added.', 'success')
        return redirect(url_for('hr.shifts'))
    rows = q('SELECT s.*, (SELECT COUNT(*) FROM users u WHERE u.shift_id=s.id) n FROM shifts s ORDER BY start_time')
    out = [[r['name'], r['start_time'], r['end_time'], r['n'], btn(url_for('hr.shift_del', sid=r['id']), 'Delete', 'Delete this shift? Staff on it will have no shift.', 'btn sm danger') if can('attendance', 'w') else ''] for r in rows]
    form = ''
    if can('attendance', 'w'):
        from markupsafe import Markup
        from .core import csrf_field
        form = Markup('<div class="card"><h3>Add shift</h3><form method="post" class="filters">%s<div class="field"><label>Name</label><input name="name" required></div><div class="field"><label>Start</label><input type="time" name="start" required></div><div class="field"><label>End</label><input type="time" name="end" required></div><button class="btn primary">Add shift</button></form></div>' % csrf_field())
    return render_template('list.html', title='Shifts', rows=out, pager=None, cols=[('Shift', None), ('Start', None), ('End', None), ('Employees', None), ('', None)], before=form, actions=link(url_for('hr.attendance'), 'Back to attendance', 'btn'))

@bp.route('/attendance/shifts/<int:sid>/delete', methods=['POST'])
@need('attendance', 'w')
def shift_del(sid):
    ex('UPDATE users SET shift_id=NULL WHERE shift_id=?', (sid,)); ex('DELETE FROM shifts WHERE id=?', (sid,)); flash('Shift deleted.', 'success'); return redirect(url_for('hr.shifts'))

@bp.route('/attendance/leaves')
@need('attendance')
def leaves():
    st = request.args.get('status', '')
    rows, pager = listing('l.*, u.name uname', 'leaves l JOIN users u ON u.id=l.user_id', 'WHERE 1=1' + (' AND l.status=?' if st else ''), [st] if st else [], {'start': 'l.start_date', 'name': 'u.name'}, 'l.id DESC')
    w = can('attendance', 'w')
    out = [[r['uname'], r['kind'], r['start_date'], r['end_date'], r['reason'] or '', badge(r['status']),
            acts(btn(url_for('hr.leave_decide', lid=r['id']), 'Approve', fields={'to': 'Approved'}, cls='btn sm primary'), btn(url_for('hr.leave_decide', lid=r['id']), 'Reject', 'Reject this leave request?', 'btn sm danger', {'to': 'Rejected'})) if w and r['status'] == 'Pending' else ''] for r in rows]
    return render_template('list.html', title='Leave requests', rows=out, pager=pager, cols=[('Employee', 'name'), ('Type', None), ('From', 'start'), ('To', None), ('Reason', None), ('Status', None), ('', None)],
        filter_fields=[F('status', 'Status', 'select', options=[('Pending', 'Pending'), ('Approved', 'Approved'), ('Rejected', 'Rejected')])], actions=link(url_for('hr.attendance'), 'Back to attendance', 'btn'))

@bp.route('/attendance/leaves/<int:lid>', methods=['POST'])
@need('attendance', 'w')
def leave_decide(lid):
    l = q1('SELECT * FROM leaves WHERE id=?', (lid,)); to = request.form.get('to')
    if l and l['status'] == 'Pending' and to in ('Approved', 'Rejected'):
        ex('UPDATE leaves SET status=?, decided_by=?, decided_at=? WHERE id=?', (to, g.user['id'], now(), lid))
        notify('Your leave request (%s to %s) was %s' % (l['start_date'], l['end_date'], to.lower()), '/my/attendance', user_id=l['user_id']); audit('Leave ' + to.lower(), '#%s' % lid); flash('Leave request %s.' % to.lower(), 'success')
    return redirect(url_for('hr.leaves'))
