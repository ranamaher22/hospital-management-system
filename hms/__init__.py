    @app.route('/notifications/read', methods=['POST'])
    def notifications_read():
        if not g.user:
            abort(403)

        ex(
            'UPDATE notifications SET read=1 WHERE user_id=?',
            (g.user['id'],)
        )

        return redirect(request.referrer or url_for('notifications'))

    @app.route('/notifications/go/<int:nid>')
    def notification_go(nid):
        if not g.user:
            abort(403)

        n = q1(
            'SELECT * FROM notifications WHERE id=? AND user_id=?',
            (nid, g.user['id'])
        )

        if not n:
            abort(404)

        ex(
            'UPDATE notifications SET read=1 WHERE id=?',
            (nid,)
        )

        return redirect(n['link'] or url_for('notifications'))

    return app


def send_reminders():
    """Create appointment reminders for the next 24 hours (once per appointment)."""
    t = dt.date.today()
    tomorrow = (t + dt.timedelta(days=1)).isoformat()

    rows = q(
        "SELECT a.*, u.name doc FROM appointments a JOIN users u ON u.id=a.doctor_id "
        "WHERE a.reminded=0 AND a.status IN ('Pending','Confirmed') AND a.date BETWEEN ? AND ?",
        (t.isoformat(), tomorrow)
    )

    for a in rows:
        notify(
            'Reminder: appointment with %s on %s at %s' % (
                a['doc'], a['date'], a['time']
            ),
            url_for('portal.appointments'),
            patient_id=a['patient_id']
        )

        ex(
            'UPDATE appointments SET reminded=1 WHERE id=?',
            (a['id'],)
        )
