"""Start the Hospital Management System:  python run.py   (add --no-demo for a clean install without demo data)"""
import os, sys, threading, webbrowser
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hms import create_app

app = create_app(demo='--no-demo' not in sys.argv)

if __name__ == '__main__':
    host = os.environ.get('HMS_HOST', '127.0.0.1'); port = int(os.environ.get('HMS_PORT', '5000'))
    url = 'http://localhost:%d' % port
    print('\n  Hospital Management System is running at %s\n  Press Ctrl+C to stop.\n' % url)
    threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    try:
        from waitress import serve
        serve(app, host=host, port=port, threads=8)
    except ImportError:
        app.run(host=host, port=port, debug=False)
