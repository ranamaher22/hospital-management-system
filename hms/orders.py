import datetime as dt
from flask import Blueprint, render_template, request, redirect, url_for, flash, g, abort
from .core import (q, q1, ex, val, now, today, need, can, audit, notify, F, listing, like, badge, link, btn, acts, role_is, valid_date)

bp = Blueprint('orders', __name__)
FLOW = {'lab': ['Pending', 'Sample Collected', 'In Progress', 'Completed', 'Approved'], 'radiology': ['Pending', 'Scheduled', 'In Progress', 'Completed', 'Approved']}
TITLE = {'lab': 'Laboratory', 'radiology': 'Radiology'}

def is_tech(kind): return role_is(kind) and can(kind, 'w')

def can_see_result(o):
    if role_is(o['kind']): return True            # the technician who works on it
    return o['status'] == 'Approved' and role_is('doctor')

def order_list(kind):
    a = request.args; where, params = 'WHERE o.kind=?', [kind]
    if role_is('doctor'): where += ' AND o.doctor_id=?'; params.append(g.user['id'])
    if a.get('q'): where += ' AND (p.name LIKE ? OR p.code LIKE ? OR o.name LIKE ?)'; params += [like(a['q'])] * 3
    if a.get('status'): where += ' AND o.status=?'; params.append(a['status'])
    if a.get('date'): where += ' AND date(o.created_at)=?'; params.append(a['date'])
    rows, pager = listing('o.*, p.name pname, p.code pcode, u.name dname', 'orders o JOIN patients p ON p.id=o.patient_id LEFT JOIN users u ON u.id=o.doctor_id', where, params,
                          {'date': 'o.created_at', 'patient': 'p.name', 'test': 'o.name', 'status': 'o.status', 'priority': 'o.priority'}, "o.status='Approved', CASE o.priority WHEN 'STAT' THEN 0 WHEN 'Urgent' THEN 1 ELSE 2 END, o.id DESC")
    out = [[r['created_at'][:16], '%s · %s' % (r['pcode'], r['pname']), r['name'], r['dname'] or '—', badge(r['priority']) if r['priority'] != 'Routine' else 'Routine', badge(r['status']),
            link(url_for('orders.view', oid=r['id']), 'Open', 'btn sm primary' if is_tech(kind) and r['status'] != 'Approved' else 'btn sm')] for r in rows]
    return render_template('list.html', title='%s requests' % TITLE[kind], rows=out, pager=pager,
        cols=[('Requested', 'date'), ('Patient', 'patient'), ('Test' if kind == 'lab' else 'Examination', 'test'), ('Doctor', None), ('Priority', 'priority'), ('Status', 'status'), ('', None)],
        filter_fields=[F('q', 'Search', placeholder='Patient or test'), F('status', 'Status', 'select', options=[(s, s) for s in FLOW[kind]] + [('Cancelled', 'Cancelled')]), F('date', 'Date', 'date')],
        subtitle='Open a request to update its status, record results and approve them. To see the test history of a patient, search by name and set the status to Approved.')

@bp.route('/lab')
@need('lab')
def lab(): return order_list('lab')

@bp.route('/radiology')
@need('radiology')
def radiology(): return order_list('radiology')

def load(oid):
    o = q1('SELECT o.*, p.name pname, p.code pcode, p.dob, p.gender, p.allergies, u.name dname FROM orders o JOIN patients p ON p.id=o.patient_id LEFT JOIN users u ON u.id=o.doctor_id WHERE o.id=?', (oid,))
    if not o or not can(o['kind']): abort(403)
    if role_is('doctor') and o['doctor_id'] != g.user['id']: abort(403)
    return o

@bp.route('/order/<int:oid>')
def view(oid):
    if not g.user: return redirect(url_for('auth.login'))
    o = load(oid)
    audit('Viewed %s order' % TITLE[o['kind']], '#%s patient=%s' % (oid, o['patient_id']))
    return render_template('order.html', title='%s request #%s' % (TITLE[o['kind']], oid), o=o, flow=FLOW[o['kind']], tech=is_tech(o['kind']), see=can_see_result(o),
                           back=url_for('orders.' + o['kind']), now_local=dt.datetime.now().strftime('%Y-%m-%dT%H:%M'))

@bp.route('/order/<int:oid>/<action>', methods=['POST'])
def act(oid, action):
    if not g.user: return redirect(url_for('auth.login'))
    o = load(oid); k = o['kind']
    if not is_tech(k): abort(403)
    st = o['status']; f = request.form; err = ''
    if action == 'collect' and k == 'lab' and st == 'Pending': ex("UPDATE orders SET status='Sample Collected', sample_at=?, performed_by=?, updated_at=? WHERE id=?", (now(), g.user['id'], now(), oid))
    elif action == 'schedule' and k == 'radiology' and st == 'Pending':
        when = f.get('when', '').replace('T', ' ')
        if len(when) < 16: err = 'Choose the examination date and time.'
        else: ex("UPDATE orders SET status='Scheduled', scheduled_at=?, updated_at=? WHERE id=?", (when, now(), oid))
    elif action == 'start' and st in ('Sample Collected', 'Scheduled'): ex("UPDATE orders SET status='In Progress', performed_by=?, updated_at=? WHERE id=?", (g.user['id'], now(), oid))
    elif action == 'result' and st == 'In Progress':
        res = f.get('result', '').strip()
        if not res: err = 'Enter the result or report.'
        else: ex("UPDATE orders SET status='Completed', result=?, details=?, performed_by=?, updated_at=? WHERE id=?", (res, f.get('details', '').strip(), g.user['id'], now(), oid))
    elif action == 'approve' and st == 'Completed':
        ex("UPDATE orders SET status='Approved', approved_by=?, approved_at=?, updated_at=? WHERE id=?", (g.user['id'], now(), now(), oid))
        label = 'Laboratory result' if k == 'lab' else 'Radiology report'
        notify('%s approved: %s for %s' % (label, o['name'], o['pname']), url_for('orders.view', oid=oid), user_id=o['doctor_id'])
        notify('Your %s "%s" is ready' % (label.lower(), o['name']), '/portal/results', patient_id=o['patient_id'])
    elif action == 'reopen' and st == 'Completed': ex("UPDATE orders SET status='In Progress', updated_at=? WHERE id=?", (now(), oid))
    else: err = 'This action is not allowed for the current status.'
    if err: flash(err, 'error')
    else: audit('%s: %s' % (TITLE[k], action), '#%s %s' % (oid, o['name'])); flash('Request updated.', 'success')
    return redirect(url_for('orders.view', oid=oid))
