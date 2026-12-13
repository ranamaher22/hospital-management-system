
def create_app(db_path=None, demo=True):
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    # Vercel allows writing only to /tmp
    if os.environ.get('VERCEL'):
        inst = '/tmp/hms-instance'
    else:
        inst = os.path.join(base, 'instance')

    os.makedirs(inst, exist_ok=True)
    app = Flask(__name__, instance_path=inst)

    app.config['DATABASE'] = db_path or os.environ.get('HMS_DATABASE') or os.path.join(inst, 'hospital.db')

    key_file = os.path.join(inst, 'secret.key')
    env_key = os.environ.get('HMS_SECRET_KEY', '').strip()

    if env_key:
        app.secret_key = env_key
    else:
        if not os.path.exists(key_file):
            with open(key_file, 'w', encoding='utf-8') as f:
                f.write(secrets.token_urlsafe(48))
        with open(key_file, encoding='utf-8') as f:
            app.secret_key = f.read().strip()

    secure_cookie = os.environ.get(
        'HMS_COOKIE_SECURE',
        '1' if os.environ.get('VERCEL') else '0'
    ).lower() in ('1', 'true', 'yes')

    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=secure_cookie,
        SESSION_COOKIE_SAMESITE='Lax',
        PERMANENT_SESSION_LIFETIME=dt.timedelta(hours=8),
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
        UPLOAD_DIR=os.path.join(inst, 'uploads')
    )

    os.makedirs(app.config['UPLOAD_DIR'], exist_ok=True)
    first = init_db(app)
