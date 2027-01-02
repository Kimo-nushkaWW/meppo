import http.server
import json
import os
import urllib.parse
import glob
import tempfile

STATE_FILE = os.environ.get('DOTA_GSI_STATE', '/tmp/replica_dota_gsi.json')


def get_grid_path():
    configured_root = os.path.expanduser(os.environ.get('STEAM_USERDATA', '').strip())
    home = os.path.expanduser('~')
    roots = [configured_root] if configured_root else [
        os.path.join(home, '.local/share/Steam/userdata'),
        os.path.join(home, '.steam/steam/userdata'),
        os.path.join(home, '.var/app/com.valvesoftware.Steam/.local/share/Steam/userdata'),
    ]
    paths = []
    for root in roots:
        if not root:
            continue
        paths.extend(glob.glob(os.path.join(root, '*', '570', 'remote', 'cfg', 'hero_grid_config.json')))

    if paths:
        preferred_account = os.environ.get('DOTA_STEAM_ACCOUNT', '').strip()
        if preferred_account:
            preferred = [path for path in paths if os.sep + preferred_account + os.sep in path]
            if preferred:
                return sorted(preferred)[0]
        return sorted(set(paths))[0]
    return None


class GSIHandler(http.server.BaseHTTPRequestHandler):
    def _json_response(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get('Content-Length', 0))
        if length <= 0:
            self._json_response({'ok': False, 'error': 'no_content'}, 400)
            return
        try:
            data = json.loads(self.rfile.read(length).decode('utf-8'))
            state_dir = os.path.dirname(STATE_FILE) or '.'
            os.makedirs(state_dir, exist_ok=True)
            fd, temp_path = tempfile.mkstemp(dir=state_dir)
            try:
                with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                    json.dump(data, stream, ensure_ascii=False)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temp_path, STATE_FILE)
            finally:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
            self._json_response({'ok': True})
        except json.JSONDecodeError as error:
            self._json_response({'ok': False, 'error': f'Invalid JSON: {error}'}, 400)
        except Exception as error:
            self._json_response({'ok': False, 'error': str(error)}, 500)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        
        if parsed.path == '/status':
            if os.path.exists(STATE_FILE):
                try:
                    with open(STATE_FILE, 'r') as f:
                        self._json_response({'ok': True, 'state': json.load(f)})
                except Exception as e:
                    self._json_response({'ok': False, 'error': str(e)}, 500)
            else:
                self._json_response({'ok': False, 'error': 'no_state'}, 404)
        elif parsed.path == '/grid':
            params = urllib.parse.parse_qs(parsed.query)
            name = params.get('name', ['PIZDAC'])[0]
            grid_path = get_grid_path()
            if grid_path and os.path.exists(grid_path):
                try:
                    with open(grid_path, 'r') as f:
                        data = json.load(f)
                        grid = next((c for c in data.get('configs', []) if c.get('config_name') == name), None)
                        if grid:
                            self._json_response({'ok': True, 'grid': grid})
                        else:
                            self._json_response({'ok': False, 'error': 'grid_not_found'}, 404)
                except Exception as e:
                    self._json_response({'ok': False, 'error': str(e)}, 500)
            else:
                self._json_response({'ok': False, 'error': 'config_not_found'}, 404)
        else:
            self._json_response({'ok': False, 'error': 'not_found'}, 404)

    def log_message(self, *args): pass

if __name__ == '__main__':
    port = int(os.environ.get('DOTA_GSI_PORT', 3000))
    server = http.server.HTTPServer(('127.0.0.1', port), GSIHandler)
    server.serve_forever()
