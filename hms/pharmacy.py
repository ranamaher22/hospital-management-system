from flask import Blueprint, render_template, request, redirect, url_for, flash, g, abort
from .core import (q, q1, ex, val, now, today, need, can, audit, notify, add_charge, F, form_data, check_required, render_form, listing, like, setting,
                   badge, link, btn, acts, valid_date, role_is, money)
import datetime as dt

bp = Blueprint('pharm', __name__)

def stock_of(mid): return val('SELECT SUM(qty) FROM batches WHERE medicine_id=? AND expiry>=?', (mid, today()))

@bp.route('/pharmacy')
@need('pharmacy')
def rx_list():
    a = request.args; where, params = 'WHERE 1=1', []
    st = a.get('status', 'open')
    if st == 'open': where += " AND r.status IN ('Pending','Partially Dispensed')"
    elif st: where += ' AND r.status=?'; params.append(st)
    if a.get('q'): where += ' AND (p.name LIKE ? OR p.code LIKE ?)'; params += [like(a['q'])] * 2
    rows, pager = listing('r.*, p.name pname, p.code pcode, u.name dname, (SELECT COUNT(*) FROM rx_items i WHERE i.rx_id=r.id) n', 'prescriptions r JOIN patients p ON p.id=r.patient_id LEFT JOIN users u ON u.id=r.doctor_id',
                          where, params, {'date': 'r.created_at', 'patient': 'p.name', 'status': 'r.status'}, 'r.id DESC')
    out = [[r['created_at'][:16], '%s · %s' % (r['pcode'], r['pname']), r['dname'] or '—', r['n'], badge(r['status']), link(url_for('pharm.rx_view', rid=r['id']), 'Open', 'btn sm primary')] for r in rows]
    return render_template('list.html', title='Prescriptions', rows=out, pager=pager, cols=[('Date', 'date'), ('Patient', 'patient'), ('Doctor', None), ('Items', None), ('Status', 'status'), ('', None)],
        filter_fields=[F('q', 'Patient'), F('status', 'Status', 'select', options=[('open', 'Open (pending)'), ('Dispensed', 'Dispensed'), ('Partially Dispensed', 'Partially dispensed'), ('Unavailable', 'Unavailable')])],
        actions=link(url_for('pharm.medicines'), 'Medicines & stock', 'btn'))

@bp.route('/pharmacy/rx/<int:rid>')
@need('pharmacy')
def rx_view(rid):
    r = q1('SELECT r.*, p.name pname, p.code pcode, p.allergies, u.name dname FROM prescriptions r JOIN patients p ON p.id=r.patient_id LEFT JOIN users u ON u.id=r.doctor_id WHERE r.id=?', (rid,))
    if not r: abort(404)
    items = q('SELECT i.*, m.name, m.generic, m.price FROM rx_items i JOIN medicines m ON m.id=i.medicine_id WHERE i.rx_id=?', (rid,))
    items = [dict(i, stock=stock_of(i['medicine_id'])) for i in items]
    al = (r['allergies'] or '').lower(); warn = []
    if al and al != 'none':
        for i in items:
            if any(w and w in al for w in (i['name'].lower().split()[0], (i['generic'] or '').lower())): warn.append(i['name'])
    return render_template('rx.html', title='Prescription #%s' % rid, r=r, items=items, warn=warn)

@bp.route('/pharmacy/rx/<int:rid>/dispense', methods=['POST'])
@need('pharmacy', 'w')
def dispense(rid):
    r = q1('SELECT * FROM prescriptions WHERE id=?', (rid,))
    if not r or r['status'] not in ('Pending', 'Partially Dispensed'): flash('This prescription cannot be dispensed.', 'error'); return redirect(url_for('pharm.rx_list'))
    given = 0
    for it in q('SELECT i.*, m.name, m.price, m.reorder_level FROM rx_items i JOIN medicines m ON m.id=i.medicine_id WHERE i.rx_id=?', (rid,)):
        need_qty = it['qty'] - it['dispensed']; taken = 0
        for b in q('SELECT * FROM batches WHERE medicine_id=? AND qty>0 AND expiry>=? ORDER BY expiry', (it['medicine_id'], today())):
            if need_qty <= 0: break
            t = min(need_qty, b['qty'])
            ex('UPDATE batches SET qty=qty-? WHERE id=?', (t, b['id'])); ex('INSERT INTO dispensing(rx_item_id,batch_id,qty,by_user,at) VALUES(?,?,?,?,?)', (it['id'], b['id'], t, g.user['id'], now()))
            need_qty -= t; taken += t
        if taken:
            ex('UPDATE rx_items SET dispensed=dispensed+? WHERE id=?', (taken, it['id'])); add_charge(r['patient_id'], 'Medicine: %s × %d' % (it['name'], taken), taken, it['price'], 'rx', it['id']); given += taken
            left = stock_of(it['medicine_id'])
            if left <= it['reorder_level']:
                for role in ('pharmacist', 'store'): notify('Low stock: %s (%d left)' % (it['name'], left), '/pharmacy/medicines', role=role)
    rem = val('SELECT SUM(qty-dispensed) FROM rx_items WHERE rx_id=?', (rid,))
    if not given: flash('Nothing could be dispensed: the medicines are out of stock or expired.', 'error'); return redirect(url_for('pharm.rx_view', rid=rid))
    ex('UPDATE prescriptions SET status=?, dispensed_by=?, dispensed_at=? WHERE id=?', ('Dispensed' if rem <= 0 else 'Partially Dispensed', g.user['id'], now(), rid))
    notify('Your prescription was %s' % ('dispensed' if rem <= 0 else 'partly dispensed (some items are out of stock)'), '/portal/prescriptions', patient_id=r['patient_id'])
    audit('Dispensed prescription', '#%s' % rid); flash('Medicines dispensed and stock updated.' if rem <= 0 else 'Partly dispensed. Some items are not available in stock.', 'success' if rem <= 0 else 'warning')
    return redirect(url_for('pharm.rx_view', rid=rid))

@bp.route('/pharmacy/rx/<int:rid>/unavailable', methods=['POST'])
@need('pharmacy', 'w')
def unavailable(rid):
    r = q1('SELECT * FROM prescriptions WHERE id=?', (rid,))
    if r and r['status'] == 'Pending':
        ex("UPDATE prescriptions SET status='Unavailable', note=? WHERE id=?", (request.form.get('note', '').strip(), rid))
        notify('Prescription #%s cannot be dispensed (medicine unavailable). Please review the treatment.' % rid, '/patients/%s/emr' % r['patient_id'], user_id=r['doctor_id']); audit('Prescription unavailable', '#%s' % rid); flash('Marked as unavailable. The doctor was informed.', 'success')
    return redirect(url_for('pharm.rx_list'))

# ---------------------------------------------------------------- medicines & stock
@bp.route('/pharmacy/medicines')
@need('pharmacy')
def medicines():
    a = request.args; where, params = 'WHERE 1=1', []
    if a.get('q'): where += ' AND (m.name LIKE ? OR m.generic LIKE ? OR m.category LIKE ?)'; params += [like(a['q'])] * 3
    soon = (dt.date.today() + dt.timedelta(days=90)).isoformat(); t = today()
    rows, pager = listing('m.*, COALESCE((SELECT SUM(qty) FROM batches b WHERE b.medicine_id=m.id AND b.expiry>=?),0) stock, '
                          '(SELECT MIN(expiry) FROM batches b WHERE b.medicine_id=m.id AND b.qty>0) nexp', 'medicines m', where, params,
                          {'name': 'm.name', 'stock': 'stock', 'price': 'm.price'}, 'm.name', sel=[today()])
    if a.get('filter') == 'low': rows = [r for r in rows if r['stock'] <= r['reorder_level']]
    if a.get('filter') == 'expiry': rows = [r for r in rows if r['nexp'] and r['nexp'] <= soon]
    w = can('pharmacy', 'w'); out = []
    for r in rows:
        flags = []
        if r['stock'] <= r['reorder_level']: flags.append(badge('Low'))
        if r['nexp'] and r['nexp'] < t: flags.append(badge('Expired'))
        elif r['nexp'] and r['nexp'] <= soon: flags.append(badge('Expiring'))
        out.append([link(url_for('pharm.medicine', mid=r['id']), r['name']), r['generic'] or '—', r['category'] or '—', r['stock'], r['reorder_level'], money(r['price']), r['nexp'] or '—', acts(*flags),
                    link(url_for('pharm.medicine', mid=r['id']), 'Batches', 'btn sm')])
    return render_template('list.html', title='Medicines & stock', rows=out, pager=pager, cols=[('Medicine', 'name'), ('Generic', None), ('Category', None), ('In stock', 'stock'), ('Reorder at', None), ('Price', 'price'), ('Nearest expiry', None), ('Alerts', None), ('', None)],
        filter_fields=[F('q', 'Search'), F('filter', 'Show', 'select', options=[('low', 'Low stock'), ('expiry', 'Expiring / expired')])],
        actions=acts(link(url_for('pharm.rx_list'), 'Prescriptions', 'btn'), link(url_for('pharm.medicine_new'), '+ Add medicine', 'btn primary') if w else ''),
        subtitle='Stock counts only batches that have not expired. Dispensing uses the batch that expires first.')

def med_fields(): return [F('name', 'Medicine name', required=True), F('generic', 'Generic name'), F('category', 'Category'), F('unit', 'Unit (tablet, bottle…)'),
                          F('price', 'Unit price', 'number', required=True), F('reorder_level', 'Reorder level (low-stock alert)', 'number', required=True), F('active', 'Active', 'checkbox')]

@bp.route('/pharmacy/medicines/new', methods=['GET', 'POST'])
@need('pharmacy', 'w')
def medicine_new():
    fl = med_fields(); vals = {'active': '1', 'reorder_level': '20', 'unit': 'tablet'}
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        if errs:
            for e in errs: flash(e, 'error')
        else:
            mid = ex('INSERT INTO medicines(name,generic,category,unit,price,reorder_level,active) VALUES(?,?,?,?,?,?,?)', (vals['name'], vals['generic'], vals['category'], vals['unit'], float(vals['price']), int(float(vals['reorder_level'])), int(vals['active'])))
            audit('Added medicine', vals['name']); flash('Medicine added. Now add its first batch.', 'success'); return redirect(url_for('pharm.medicine', mid=mid))
    return render_form('Add medicine', fl, vals, 'Add medicine', url_for('pharm.medicines'))

@bp.route('/pharmacy/medicines/<int:mid>/edit', methods=['GET', 'POST'])
@need('pharmacy', 'w')
def medicine_edit(mid):
    m = q1('SELECT * FROM medicines WHERE id=?', (mid,))
    if not m: abort(404)
    fl = med_fields(); vals = dict(m); vals['active'] = '1' if m['active'] else '0'
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        if errs:
            for e in errs: flash(e, 'error')
        else:
            ex('UPDATE medicines SET name=?,generic=?,category=?,unit=?,price=?,reorder_level=?,active=? WHERE id=?', (vals['name'], vals['generic'], vals['category'], vals['unit'], float(vals['price']), int(float(vals['reorder_level'])), int(vals['active']), mid))
            audit('Edited medicine', vals['name']); flash('Medicine updated.', 'success'); return redirect(url_for('pharm.medicine', mid=mid))
    return render_form('Edit medicine', fl, vals, 'Save changes', url_for('pharm.medicine', mid=mid))

@bp.route('/pharmacy/medicines/<int:mid>', methods=['GET', 'POST'])
@need('pharmacy')
def medicine(mid):
    m = q1('SELECT * FROM medicines WHERE id=?', (mid,))
    if not m: abort(404)
    if request.method == 'POST':
        if not can('pharmacy', 'w'): abort(403)
        f = request.form; err = ''
        try: qty = int(f.get('qty', '0')); cost = float(f.get('cost') or 0)
        except ValueError: qty, cost = 0, 0
        if qty <= 0: err = 'Quantity must be more than zero.'
        elif not f.get('batch_no', '').strip(): err = 'Enter the batch number.'
        elif not valid_date(f.get('expiry', '')): err = 'Enter a valid expiry date.'
        elif f['expiry'] < today(): err = 'This batch is already expired and cannot be added.'
        if err: flash(err, 'error')
        else:
            ex('INSERT INTO batches(medicine_id,batch_no,expiry,qty,cost,received_at) VALUES(?,?,?,?,?,?)', (mid, f['batch_no'].strip(), f['expiry'], qty, cost, now())); audit('Added batch', '%s × %d' % (m['name'], qty)); flash('Batch added to stock.', 'success')
        return redirect(url_for('pharm.medicine', mid=mid))
    batches = q('SELECT * FROM batches WHERE medicine_id=? ORDER BY expiry', (mid,))
    return render_template('medicine.html', title=m['name'], m=m, batches=batches, stock=stock_of(mid), w=can('pharmacy', 'w'))
