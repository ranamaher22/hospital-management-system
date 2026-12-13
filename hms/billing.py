from flask import Blueprint, render_template, request, redirect, url_for, flash, g, abort
from markupsafe import Markup
from .core import (q, q1, ex, val, now, today, need, can, audit, notify, add_charge, F, form_data, check_required, render_form, listing, like, setting,
                   badge, link, btn, acts, role_is, money, csrf_field)

bp = Blueprint('bill', __name__)
METHODS = ['Cash', 'Card', 'Bank transfer', 'Insurance']

def tabs(active):
    items = [('bill.list_', 'Invoices'), ('bill.unbilled', 'Unbilled charges'), ('bill.outstanding', 'Outstanding balances'), ('bill.payments', 'Payment history')]
    return Markup('<div class="tabs">%s</div>' % ''.join('<a class="%s" href="%s">%s</a>' % ('on' if ep == active else '', url_for(ep), n) for ep, n in items))

def recompute(iid):
    inv = q1('SELECT * FROM invoices WHERE id=?', (iid,))
    paid = val("SELECT SUM(CASE kind WHEN 'refund' THEN -amount ELSE amount END) FROM payments WHERE invoice_id=?", (iid,))
    st = 'Paid' if paid >= inv['total'] - 0.005 and inv['total'] > 0 else 'Partially Paid' if paid > 0.005 else 'Unpaid'
    if inv['status'] == 'Cancelled': st = 'Cancelled'
    ex('UPDATE invoices SET paid=?, status=? WHERE id=?', (round(paid, 2), st, iid))

@bp.route('/billing')
@need('billing')
def list_():
    a = request.args; where, params = 'WHERE 1=1', []
    if a.get('q'): where += ' AND (i.number LIKE ? OR p.name LIKE ? OR p.code LIKE ?)'; params += [like(a['q'])] * 3
    if a.get('status'): where += ' AND i.status=?'; params.append(a['status'])
    if a.get('date'): where += ' AND date(i.created_at)=?'; params.append(a['date'])
    rows, pager = listing('i.*, p.name pname, p.code pcode', 'invoices i JOIN patients p ON p.id=i.patient_id', where, params, {'number': 'i.number', 'date': 'i.created_at', 'patient': 'p.name', 'total': 'i.total', 'status': 'i.status'}, 'i.id DESC')
    out = [[link(url_for('bill.view', iid=r['id']), r['number']), r['created_at'][:10], '%s · %s' % (r['pcode'], r['pname']), money(r['total']), money(r['paid']), money(r['total'] - r['paid']), badge(r['status']),
            link(url_for('bill.view', iid=r['id']), 'Open', 'btn sm')] for r in rows]
    return render_template('list.html', title='Billing & payments', rows=out, pager=pager, before=tabs('bill.list_'),
        cols=[('Invoice', 'number'), ('Date', 'date'), ('Patient', 'patient'), ('Total', 'total'), ('Paid', None), ('Balance', None), ('Status', 'status'), ('', None)],
        filter_fields=[F('q', 'Search', placeholder='Invoice or patient'), F('status', 'Status', 'select', options=[(s, s) for s in ('Unpaid', 'Partially Paid', 'Paid', 'Cancelled')]), F('date', 'Date', 'date')],
        actions=link(url_for('bill.charge_new'), '+ Add service charge', 'btn') if can('billing', 'w') else '')

@bp.route('/billing/unbilled')
@need('billing')
def unbilled():
    rows = q('SELECT p.id, p.code, p.name, COUNT(c.id) n, SUM(c.amount) total FROM charges c JOIN patients p ON p.id=c.patient_id WHERE c.invoice_id IS NULL GROUP BY p.id ORDER BY p.name')
    out = [[r['code'], r['name'], r['n'], money(r['total']), btn(url_for('bill.generate'), 'Generate invoice', fields={'patient_id': r['id']}, cls='btn sm primary') if can('billing', 'w') else ''] for r in rows]
    return render_template('list.html', title='Unbilled charges', rows=out, pager=None, before=tabs('bill.unbilled'), cols=[('Patient ID', None), ('Patient', None), ('Charges', None), ('Total', None), ('', None)],
                           empty='All charges are already invoiced.', subtitle='Charges are created automatically: consultations, tests, radiology, medicines and room stays. You can also add a manual service charge.')

@bp.route('/billing/outstanding')
@need('billing')
def outstanding():
    rows = q("SELECT i.*, p.name pname, p.code pcode, p.phone FROM invoices i JOIN patients p ON p.id=i.patient_id WHERE i.status IN ('Unpaid','Partially Paid') ORDER BY i.created_at")
    out = [[link(url_for('bill.view', iid=r['id']), r['number']), r['created_at'][:10], '%s · %s' % (r['pcode'], r['pname']), r['phone'] or '—', money(r['total']), money(r['paid']), '<b>%s</b>' % money(r['total'] - r['paid'])] for r in rows]
    out = [[c if not isinstance(c, str) or not c.startswith('<b>') else Markup(c) for c in r] for r in out]
    total = sum(r['total'] - r['paid'] for r in rows)
    return render_template('list.html', title='Outstanding balances', rows=out, pager=None, before=tabs('bill.outstanding'), cols=[('Invoice', None), ('Date', None), ('Patient', None), ('Phone', None), ('Total', None), ('Paid', None), ('Balance', None)],
                           subtitle='Total outstanding: %s %s' % (money(total), setting('currency')), empty='No outstanding balances.')

@bp.route('/billing/payments')
@need('billing')
def payments():
    a = request.args; where, params = 'WHERE 1=1', []
    if a.get('date'): where += ' AND date(y.created_at)=?'; params.append(a['date'])
    if a.get('q'): where += ' AND (p.name LIKE ? OR i.number LIKE ?)'; params += [like(a['q'])] * 2
    rows, pager = listing('y.*, i.number, p.name pname, u.name uname', 'payments y JOIN invoices i ON i.id=y.invoice_id JOIN patients p ON p.id=i.patient_id LEFT JOIN users u ON u.id=y.by_user', where, params, {'date': 'y.id', 'amount': 'y.amount'}, 'y.id DESC')
    out = [[r['created_at'][:16], link(url_for('bill.view', iid=r['invoice_id']), r['number']), r['pname'], badge('Paid') if r['kind'] == 'payment' else badge('Cancelled'), r['method'] or '', ('-' if r['kind'] == 'refund' else '') + money(r['amount']), r['uname'] or '', link(url_for('bill.receipt', iid=r['invoice_id'], pid=r['id']), 'Receipt', 'btn sm')] for r in rows]
    return render_template('list.html', title='Payment history', rows=out, pager=pager, before=tabs('bill.payments'), cols=[('Date', 'date'), ('Invoice', None), ('Patient', None), ('Type', None), ('Method', None), ('Amount', 'amount'), ('Received by', None), ('', None)],
                           filter_fields=[F('q', 'Search'), F('date', 'Date', 'date')])

@bp.route('/billing/charge/new', methods=['GET', 'POST'])
@need('billing', 'w')
def charge_new():
    pts = [(p['id'], '%s · %s' % (p['code'], p['name'])) for p in q("SELECT id,code,name FROM patients ORDER BY name LIMIT 2000")]
    fl = [F('patient_id', 'Patient', 'select', required=True, options=[('', 'Select patient')] + pts, wide=True), F('description', 'Service description', required=True, wide=True), F('qty', 'Quantity', 'number', required=True), F('price', 'Unit price', 'number', required=True)]
    vals = {'qty': '1'}
    if request.method == 'POST':
        vals = form_data(fl); errs = check_required(fl, vals)
        try:
            qty, price = float(vals['qty']), float(vals['price'])
            if qty <= 0 or price < 0: errs.append('Quantity must be more than zero and price cannot be negative.')
        except ValueError: errs.append('Quantity and price must be numbers.')
        if errs:
            for e in errs: flash(e, 'error')
        else:
            add_charge(int(vals['patient_id']), vals['description'], qty, price, 'manual'); audit('Added service charge', vals['description']); flash('Charge added. It will appear on the next invoice.', 'success'); return redirect(url_for('bill.unbilled'))
    return render_form('Add service charge', fl, vals, 'Add charge', url_for('bill.list_'))

@bp.route('/billing/generate', methods=['POST'])
@need('billing', 'w')
def generate():
    pid = request.form.get('patient_id', type=int)
    ch = q('SELECT * FROM charges WHERE patient_id=? AND invoice_id IS NULL', (pid,))
    if not ch: flash('This patient has no unbilled charges.', 'error'); return redirect(url_for('bill.unbilled'))
    total = round(sum(c['amount'] for c in ch), 2)
    iid = ex('INSERT INTO invoices(number,patient_id,total,paid,status,created_by,created_at) VALUES(?,?,?,?,?,?,?)', ('TMP%s' % now(), pid, total, 0, 'Unpaid', g.user['id'], now()))
    ex('UPDATE invoices SET number=? WHERE id=?', ('INV-%s-%05d' % (today()[:4], iid), iid)); ex('UPDATE charges SET invoice_id=? WHERE patient_id=? AND invoice_id IS NULL', (iid, pid))
    notify('A new invoice was issued (%s %s)' % (money(total), setting('currency')), '/portal/invoices', patient_id=pid); audit('Generated invoice', '#%s' % iid); flash('Invoice generated.', 'success')
    return redirect(url_for('bill.view', iid=iid))

def get_inv(iid):
    i = q1('SELECT i.*, p.name pname, p.code pcode, p.phone FROM invoices i JOIN patients p ON p.id=i.patient_id WHERE i.id=?', (iid,))
    if not i: abort(404)
    return i

@bp.route('/billing/<int:iid>')
@need('billing')
def view(iid):
    i = get_inv(iid)
    return render_template('invoice.html', title='Invoice ' + i['number'], i=i, items=q('SELECT * FROM charges WHERE invoice_id=? ORDER BY id', (iid,)), pays=q('SELECT y.*, u.name uname FROM payments y LEFT JOIN users u ON u.id=y.by_user WHERE invoice_id=? ORDER BY y.id', (iid,)),
                           methods=METHODS, w=can('billing', 'w'))

@bp.route('/billing/<int:iid>/pay', methods=['POST'])
@need('billing', 'w')
def pay(iid):
    i = get_inv(iid)
    try: amt = round(float(request.form.get('amount', '0')), 2)
    except ValueError: amt = 0
    bal = round(i['total'] - i['paid'], 2); m = request.form.get('method', 'Cash')
    if i['status'] == 'Cancelled': flash('This invoice is cancelled.', 'error')
    elif amt <= 0 or amt > bal + 0.005 or m not in METHODS: flash('Enter an amount between 0.01 and the balance (%s) and choose a method.' % money(bal), 'error')
    else:
        ex('INSERT INTO payments(invoice_id,amount,method,kind,by_user,created_at) VALUES(?,?,?,?,?,?)', (iid, amt, m, 'payment', g.user['id'], now())); recompute(iid)
        notify('Payment of %s %s received for invoice %s' % (money(amt), setting('currency'), i['number']), '/portal/invoices', patient_id=i['patient_id']); audit('Payment', '%s %s' % (i['number'], amt)); flash('Payment recorded.', 'success')
    return redirect(url_for('bill.view', iid=iid))

@bp.route('/billing/<int:iid>/refund', methods=['POST'])
@need('billing', 'w')
def refund(iid):
    i = get_inv(iid)
    try: amt = round(float(request.form.get('amount', '0')), 2)
    except ValueError: amt = 0
    if i['status'] == 'Cancelled' or amt <= 0 or amt > i['paid'] + 0.005 or not request.form.get('note', '').strip(): flash('Enter a refund amount up to the paid amount and a reason.', 'error')
    else:
        ex('INSERT INTO payments(invoice_id,amount,method,kind,note,by_user,created_at) VALUES(?,?,?,?,?,?,?)', (iid, amt, request.form.get('method', 'Cash'), 'refund', request.form['note'].strip(), g.user['id'], now())); recompute(iid)
        notify('A refund of %s %s was issued for invoice %s' % (money(amt), setting('currency'), i['number']), '/portal/invoices', patient_id=i['patient_id']); audit('Refund', '%s %s' % (i['number'], amt)); flash('Refund recorded.', 'success')
    return redirect(url_for('bill.view', iid=iid))

@bp.route('/billing/<int:iid>/cancel', methods=['POST'])
@need('billing', 'w')
def cancel(iid):
    i = get_inv(iid)
    if i['paid'] > 0 or i['status'] == 'Cancelled' or val('SELECT COUNT(*) FROM payments WHERE invoice_id=?', (iid,)): flash('Only invoices with no payments can be cancelled. Refund the payments first.', 'error')
    else:
        ex("UPDATE invoices SET status='Cancelled' WHERE id=?", (iid,)); ex('UPDATE charges SET invoice_id=NULL WHERE invoice_id=?', (iid,)); audit('Cancelled invoice', i['number']); flash('Invoice cancelled. Its charges can be invoiced again.', 'success')
    return redirect(url_for('bill.view', iid=iid))

@bp.route('/billing/<int:iid>/receipt')
@need('billing')
def receipt(iid):
    i = get_inv(iid); pid = request.args.get('pid', type=int)
    pays = q('SELECT * FROM payments WHERE invoice_id=? AND (? IS NULL OR id=?) ORDER BY id', (iid, pid, pid))
    return render_template('receipt.html', title='Receipt', i=i, items=q('SELECT * FROM charges WHERE invoice_id=? ORDER BY id', (iid,)), pays=pays, portal=False)
