import os
from flask import Blueprint, render_template, request, redirect, url_for, flash, g, abort, current_app
from werkzeug.security import generate_password_hash
from .core import (q, q1, ex, val, now, today, need, can, audit, notify, F, form_data, check_required, render_form, listing, like, setting, set_setting,
                   badge, link, btn, acts, valid_date, valid_time, role_is, temp_password, csrf_field, money)
from .schema import ROLES, MODULES, DEFAULT_PERMS, DEFAULT_SETTINGS

bp = Blueprint('admin', __name__)

# ---------------------------------------------------------------- departments & services
@bp.route('/departments')
@need('departments')
def departments():
    rows = q("SELECT d.*, (SELECT COUNT(*) FROM users u WHERE u.dept_id=d.id AND u.role='doctor') docs, (SELECT COUNT(*) FROM users u WHERE u.dept_id=d.id AND u.role NOT IN ('doctor','patient')) staff, "
             "(SELECT COUNT(*) FROM services s WHERE s.dept_id=d.id) svc FROM departments d ORDER BY d.name")
    w = can('departments', 'w')
    out = [[link(url_for('admin.department', did=r['id']), r['name']), r['description'] or '', r['docs'], r['staff'], r['svc'], badge('Active' if r['active'] else 'Inactive'),
            acts(link(url_for('admin.department', did=r['id']), 'Open', 'btn sm'), link(url_for('admin.department_edit', did=r['id']), 'Edit', 'btn sm') if w else '',
                 btn(url_for('admin.department_toggle', did=r['id']), 'Deactivate' if r['active'] else 'Activate', 'Change the status of this department?') if w else '')] for r in rows]
    return render_template('list.html', title='Departments', rows=out, pager=None, cols=[('Department', None), ('Description', None), ('Doctors', None), ('Staff', None), ('Services', None), ('Status', None), ('', None)],
        actions=acts(link(url_for('admin.services'), 'All services', 'btn'), link(url_for('admin.department_new'), '+ Add department', 'btn primary') if w else ''),
        subtitle='Departments are configurable. Add the departments your hospital really has.')

def dept_fields(): return [F('name', 'Department name', required=True), F('description', 'Description', 'textarea', wide=True, rows=2)]

@bp.route('/departments/new', methods=['GET', 'POST'])
@need('departments', 'w')
def department_new():
    fl = dept_fields(); vals = {}
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        if not errs and q1('SELECT 1 FROM departments WHERE lower(name)=lower(?)', (vals['name'],)): errs.append('A department with this name already exists.')
        if errs:
            for e in errs: flash(e, 'error')
        else:
            ex('INSERT INTO departments(name,description) VALUES(?,?)', (vals['name'], vals['description'])); audit('Added department', vals['name']); flash('Department added.', 'success'); return redirect(url_for('admin.departments'))
    return render_form('Add department', fl, vals, 'Add department', url_for('admin.departments'))

@bp.route('/departments/<int:did>/edit', methods=['GET', 'POST'])
@need('departments', 'w')
def department_edit(did):
    d = q1('SELECT * FROM departments WHERE id=?', (did,))
    if not d: abort(404)
    fl = dept_fields(); vals = dict(d)
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        if not errs and q1('SELECT 1 FROM departments WHERE lower(name)=lower(?) AND id!=?', (vals['name'], did)): errs.append('A department with this name already exists.')
        if errs:
            for e in errs: flash(e, 'error')
        else:
            ex('UPDATE departments SET name=?, description=? WHERE id=?', (vals['name'], vals['description'], did)); audit('Edited department', vals['name']); flash('Department updated.', 'success'); return redirect(url_for('admin.departments'))
    return render_form('Edit department', fl, vals, 'Save changes', url_for('admin.departments'))

@bp.route('/departments/<int:did>/toggle', methods=['POST'])
@need('departments', 'w')
def department_toggle(did):
    ex('UPDATE departments SET active=1-active WHERE id=?', (did,)); audit('Toggled department', str(did)); flash('Department status changed.', 'success'); return redirect(url_for('admin.departments'))

@bp.route('/departments/<int:did>')
@need('departments')
def department(did):
    d = q1('SELECT * FROM departments WHERE id=?', (did,))
    if not d: abort(404)
    people = q('SELECT * FROM users WHERE dept_id=? AND role!=? ORDER BY role, name', (did, 'patient'))
    svc = q('SELECT * FROM services WHERE dept_id=? ORDER BY kind, name', (did,))
    return render_template('department.html', title=d['name'], d=d, people=people, svc=svc)

SVC_KINDS = [('consultation', 'Consultation'), ('lab', 'Laboratory test'), ('radiology', 'Radiology exam'), ('procedure', 'Other procedure / service')]

def svc_fields():
    return [F('kind', 'Type', 'select', required=True, options=SVC_KINDS), F('name', 'Service name', required=True), F('price', 'Price', 'number', required=True),
            F('dept_id', 'Department', 'select', options=[('', '—')] + [(d['id'], d['name']) for d in q('SELECT id,name FROM departments WHERE active=1 ORDER BY name')]),
            F('active', 'Active', 'checkbox')]

@bp.route('/services')
@need('departments')
def services():
    kind = request.args.get('kind', ''); term = request.args.get('q', '').strip(); where, params = 'WHERE 1=1', []
    if kind: where += ' AND s.kind=?'; params.append(kind)
    if term: where += ' AND s.name LIKE ?'; params.append(like(term))
    rows, pager = listing('s.*, d.name dept', 'services s LEFT JOIN departments d ON d.id=s.dept_id', where, params, {'name': 's.name', 'kind': 's.kind', 'price': 's.price'}, 's.kind, s.name')
    w = can('departments', 'w'); kn = dict(SVC_KINDS)
    out = [[r['name'], kn.get(r['kind'], r['kind']), r['dept'] or '—', money(r['price']), badge('Active' if r['active'] else 'Inactive'), link(url_for('admin.service_edit', sid=r['id']), 'Edit', 'btn sm') if w else ''] for r in rows]
    return render_template('list.html', title='Services & prices', rows=out, pager=pager, cols=[('Service', 'name'), ('Type', 'kind'), ('Department', None), ('Price', 'price'), ('Status', None), ('', None)],
        filter_fields=[F('q', 'Search'), F('kind', 'Type', 'select', options=SVC_KINDS)], actions=link(url_for('admin.service_new'), '+ Add service', 'btn primary') if w else '',
        subtitle='Lab tests and radiology exams listed here are what doctors can request. Prices are used to create patient charges automatically.')

@bp.route('/services/new', methods=['GET', 'POST'])
@need('departments', 'w')
def service_new():
    fl = svc_fields(); vals = {'active': '1', 'kind': request.args.get('kind', 'lab'), 'dept_id': request.args.get('dept_id', '')}
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        if errs:
            for e in errs: flash(e, 'error')
        else:
            ex('INSERT INTO services(kind,name,price,dept_id,active) VALUES(?,?,?,?,?)', (vals['kind'], vals['name'], float(vals['price']), vals['dept_id'] or None, int(vals['active'])))
            audit('Added service', vals['name']); flash('Service added.', 'success'); return redirect(url_for('admin.services'))
    return render_form('Add service', fl, vals, 'Add service', url_for('admin.services'))

@bp.route('/services/<int:sid>/edit', methods=['GET', 'POST'])
@need('departments', 'w')
def service_edit(sid):
    s = q1('SELECT * FROM services WHERE id=?', (sid,))
    if not s: abort(404)
    fl = svc_fields(); vals = dict(s); vals['active'] = '1' if s['active'] else '0'
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        if errs:
            for e in errs: flash(e, 'error')
        else:
            ex('UPDATE services SET kind=?,name=?,price=?,dept_id=?,active=? WHERE id=?', (vals['kind'], vals['name'], float(vals['price']), vals['dept_id'] or None, int(vals['active']), sid))
            audit('Edited service', vals['name']); flash('Service updated.', 'success'); return redirect(url_for('admin.services'))
    return render_form('Edit service', fl, vals, 'Save changes', url_for('admin.services'))

# ---------------------------------------------------------------- users & permissions
def can_manage(target):
    return role_is('sysadmin') or target['role'] != 'sysadmin'

@bp.route('/users')
@need('users')
def users():
    term = request.args.get('q', '').strip(); where, params = 'WHERE 1=1', []
    if term: where += ' AND (u.name LIKE ? OR u.email LIKE ?)'; params += [like(term)] * 2
    if request.args.get('role'): where += ' AND u.role=?'; params.append(request.args['role'])
    rows, pager = listing('u.*, d.name dept', 'users u LEFT JOIN departments d ON d.id=u.dept_id', where, params, {'name': 'u.name', 'role': 'u.role', 'login': 'u.last_login'}, 'u.role, u.name')
    w = can('users', 'w'); out = []
    for r in rows:
        ops = []
        if w and can_manage(r):
            ops.append(link(url_for('admin.user_perms', uid=r['id']), 'Permissions', 'btn sm'))
            ops.append(btn(url_for('admin.user_reset', uid=r['id']), 'Reset password', 'Create a new temporary password for %s?' % r['name']))
            if r['id'] != g.user['id']: ops.append(btn(url_for('admin.user_toggle', uid=r['id']), 'Deactivate' if r['active'] else 'Activate', 'Change the status of this account?', 'btn sm ' + ('danger' if r['active'] else '')))
        out.append([r['name'], r['email'], ROLES[r['role']] + (' (custom access)' if val('SELECT COUNT(*) FROM user_perms WHERE user_id=?', (r['id'],)) else ''), badge('Active' if r['active'] else 'Inactive'), (r['last_login'] or 'never')[:16], acts(*ops)])
    return render_template('list.html', title='Users & Permissions', rows=out, pager=pager,
        cols=[('Name', 'name'), ('Email', None), ('Role', 'role'), ('Status', None), ('Last login', 'login'), ('', None)],
        filter_fields=[F('q', 'Search'), F('role', 'Role', 'select', options=list(ROLES.items()))],
        actions=acts(link(url_for('admin.audit_log'), 'Activity log', 'btn'), link(url_for('admin.role_perms'), 'Role permissions', 'btn') if role_is('sysadmin') else '',
                     link(url_for('hr.staff_new'), '+ Add staff account', 'btn primary') if can('staff', 'w') else '', link(url_for('hr.doctor_new'), '+ Add doctor account', 'btn') if can('doctors', 'w') else ''),
        subtitle='Patient portal accounts are created from the patient profile. Access is controlled by Role-Based Access Control (RBAC): each role has default permissions that you can customize per user.')

@bp.route('/users/<int:uid>/toggle', methods=['POST'])
@need('users', 'w')
def user_toggle(uid):
    u = q1('SELECT * FROM users WHERE id=?', (uid,))
    if not u or uid == g.user['id'] or not can_manage(u): abort(403)
    ex('UPDATE users SET active=1-active WHERE id=?', (uid,)); audit('Toggled account', u['email']); flash('Account status changed.', 'success'); return redirect(url_for('admin.users'))

@bp.route('/users/<int:uid>/reset', methods=['POST'])
@need('users', 'w')
def user_reset(uid):
    u = q1('SELECT * FROM users WHERE id=?', (uid,))
    if not u or not can_manage(u): abort(403)
    pw = temp_password(); ex('UPDATE users SET password_hash=?, must_change=1, failed=0, locked_until=NULL WHERE id=?', (generate_password_hash(pw), uid))
    audit('Reset password', u['email']); flash('New temporary password for %s: %s (the user must change it at the next login).' % (u['name'], pw), 'success'); return redirect(url_for('admin.users'))

@bp.route('/users/<int:uid>/perms', methods=['GET', 'POST'])
@need('users', 'w')
def user_perms(uid):
    u = q1('SELECT * FROM users WHERE id=?', (uid,))
    if not u or not can_manage(u): abort(403)
    mods = [m for m in MODULES if (m == 'portal') == (u['role'] == 'patient')]
    if request.method == 'POST':
        ex('DELETE FROM user_perms WHERE user_id=?', (uid,))
        for m in mods:
            lv = request.form.get('m_' + m, 'default')
            if lv in ('none', 'r', 'w'): ex('INSERT INTO user_perms(user_id,module,level) VALUES(?,?,?)', (uid, m, '' if lv == 'none' else lv))
        audit('Changed permissions', u['email']); flash('Permissions saved.', 'success'); return redirect(url_for('admin.users'))
    base = {r['module']: r['level'] for r in q('SELECT * FROM role_perms WHERE role=?', (u['role'],))}
    over = {r['module']: (r['level'] or 'none') for r in q('SELECT * FROM user_perms WHERE user_id=?', (uid,))}
    return render_template('perms.html', title='Permissions: ' + u['name'], u=u, mods=mods, base=base, over=over, MODS=MODULES)

@bp.route('/users/roles', methods=['GET', 'POST'])
@need('users', 'w')
def role_perms():
    if not role_is('sysadmin'): abort(403)
    role = request.values.get('role', 'reception')
    if role not in ROLES or role == 'sysadmin': role = 'reception'
    mods = [m for m in MODULES if (m == 'portal') == (role == 'patient')]
    if request.method == 'POST' and request.form.get('save'):
        ex('DELETE FROM role_perms WHERE role=?', (role,))
        for m in mods:
            lv = request.form.get('m_' + m, 'none')
            if lv in ('r', 'w'): ex('INSERT INTO role_perms(role,module,level) VALUES(?,?,?)', (role, m, lv))
        audit('Changed role permissions', role); flash('Role permissions saved. They apply to every user with this role (except custom overrides).', 'success')
        return redirect(url_for('admin.role_perms', role=role))
    cur = {r['module']: r['level'] for r in q('SELECT * FROM role_perms WHERE role=?', (role,))}
    return render_template('roles.html', title='Role permissions', role=role, mods=mods, cur=cur, MODS=MODULES, roles=[(r, n) for r, n in ROLES.items() if r != 'sysadmin'])

@bp.route('/users/log')
@need('users')
def audit_log():
    a = request.args; where, params = 'WHERE 1=1', []
    if a.get('q'): where += ' AND (action LIKE ? OR details LIKE ? OR user_name LIKE ?)'; params += [like(a['q'])] * 3
    if a.get('date'): where += ' AND date(created_at)=?'; params.append(a['date'])
    rows, pager = listing('*', 'audit_logs', where, params, {'time': 'id', 'user': 'user_name'}, 'id DESC', per=25)
    out = [[r['created_at'], r['user_name'], r['action'], r['details'] or '', r['ip'] or ''] for r in rows]
    return render_template('list.html', title='User activity log', rows=out, pager=pager, cols=[('Time', 'time'), ('User', 'user'), ('Action', None), ('Details', None), ('IP', None)],
                           filter_fields=[F('q', 'Search'), F('date', 'Date', 'date')], actions=link(url_for('admin.users'), 'Back to users', 'btn'))

# ---------------------------------------------------------------- hospital settings
SETTING_FIELDS = [('hospital_name', 'Hospital name'), ('address', 'Address'), ('phone', 'Phone'), ('email', 'Email'), ('country', 'Country'), ('city', 'City'), ('currency', 'Currency'),
                  ('timezone', 'Time zone'), ('work_start', 'Working hours: start'), ('work_end', 'Working hours: end'), ('slot_minutes', 'Appointment slot length (minutes)'),
                  ('late_grace_min', 'Late arrival grace period (minutes)'), ('weekend_days', 'Weekend days (0=Mon … 6=Sun, comma separated)'), ('consult_fee', 'Default consultation fee')]

def sniff(data):
    if data[:8] == b'\x89PNG\r\n\x1a\n': return 'image/png'
    if data[:3] == b'\xff\xd8\xff': return 'image/jpeg'
    return None

@bp.route('/settings', methods=['GET', 'POST'])
@need('settings')
def settings():
    if request.method == 'POST':
        if not can('settings', 'w'): abort(403)
        v = {k: request.form.get(k, '').strip() for k, _ in SETTING_FIELDS}
        err = ''
        if not v['hospital_name']: err = 'Hospital name is required.'
        elif not valid_time(v['work_start']) or not valid_time(v['work_end']) or v['work_start'] >= v['work_end']: err = 'Working hours are not valid.'
        elif not v['slot_minutes'].isdigit() or not 5 <= int(v['slot_minutes']) <= 240: err = 'Slot length must be between 5 and 240 minutes.'
        elif not v['late_grace_min'].isdigit(): err = 'Grace period must be a number.'
        else:
            try: float(v['consult_fee'] or 0)
            except ValueError: err = 'Consultation fee must be a number.'
        if err: flash(err, 'error')
        else:
            for k, x in v.items(): set_setting(k, x)
            f = request.files.get('logo')
            if f and f.filename:
                data = f.read(1024 * 1024 + 1)
                if len(data) > 1024 * 1024 or not sniff(data): flash('The logo must be a PNG or JPG image under 1 MB.', 'error'); return redirect(url_for('admin.settings'))
                with open(os.path.join(current_app.config['UPLOAD_DIR'], 'logo'), 'wb') as out: out.write(data)
            audit('Changed hospital settings'); flash('Settings saved.', 'success'); return redirect(url_for('admin.settings'))
    vals = {k: setting(k) for k, _ in SETTING_FIELDS}
    demo = setting('demo_loaded') == '1'
    return render_template('settings.html', title='Hospital settings', fields=SETTING_FIELDS, vals=vals, demo=demo, w=can('settings', 'w'))

@bp.route('/settings/clear-demo', methods=['POST'])
@need('settings', 'w')
def clear_demo():
    if not role_is('sysadmin'): abort(403)
    if request.form.get('confirm', '').strip().upper() != 'CLEAR': flash('Type CLEAR to confirm.', 'error'); return redirect(url_for('admin.settings'))
    from .seed import clear_demo_data
    clear_demo_data(); audit('Cleared demo data'); flash('All demo data and operational records were removed. The hospital can now enter its real data.', 'success')
    return redirect(url_for('admin.settings'))

# ---------------------------------------------------------------- complaints
@bp.route('/complaints')
@need('complaints')
def complaints():
    st = request.args.get('status', '')
    rows, pager = listing('c.*, p.name pname, p.code pcode', 'complaints c LEFT JOIN patients p ON p.id=c.patient_id', 'WHERE 1=1' + (' AND c.status=?' if st else ''), [st] if st else [], {'date': 'c.id'}, 'c.id DESC')
    w = can('complaints', 'w')
    from markupsafe import Markup, escape
    out = []
    for r in rows:
        resp = Markup('<form method="post" action="%s" class="filters">%s<div class="field"><input name="response" placeholder="Write a response" required></div><button class="btn sm primary">Reply</button></form>' %
                      (url_for('admin.complaint_reply', cid=r['id']), csrf_field())) if w and r['status'] != 'Handled' else escape(r['response'] or '')
        out.append([r['created_at'][:16], '%s · %s' % (r['pcode'], r['pname']) if r['pname'] else '—', r['message'], badge(r['status']), resp])
    return render_template('list.html', title='Patient complaints & inquiries', rows=out, pager=pager, cols=[('Date', 'date'), ('Patient', None), ('Message', None), ('Status', None), ('Response', None)],
                           filter_fields=[F('status', 'Status', 'select', options=[('New', 'New'), ('Handled', 'Handled')])])

@bp.route('/complaints/<int:cid>', methods=['POST'])
@need('complaints', 'w')
def complaint_reply(cid):
    c = q1('SELECT * FROM complaints WHERE id=?', (cid,)); r = request.form.get('response', '').strip()
    if c and r:
        ex("UPDATE complaints SET status='Handled', response=?, handled_by=? WHERE id=?", (r, g.user['id'], cid))
        notify('The hospital replied to your message: ' + r[:120], '/portal/complaint', patient_id=c['patient_id']); audit('Handled complaint', '#%s' % cid); flash('Response sent to the patient.', 'success')
    return redirect(url_for('admin.complaints'))
