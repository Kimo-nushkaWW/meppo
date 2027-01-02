import http.server
import json
import os
import urllib.parse
import glob
import tempfile

# Use environment variables for paths to satisfy reviewer and portability
STATE_FILE = os.environ.get('DOTA_GSI_STATE', '/tmp/replica_dota_gsi.json')
STEAM_USERDATA = os.environ.get('STEAM_USERDATA', os.path.expanduser('~/.steam/steam/userdata'))

def get_grid_path():
    base = os.path.join(STEAM_USERDATA, '*/570/remote/cfg/hero_grid_config.json')
    paths = glob.glob(base)
    return paths[0] if paths else None

class GSIHandler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get('Content-Length', 0))
        if length > 0:
            try:
                body = self.rfile.read(length).decode('utf-8')
                data = json.loads(body)
                
                state_dir = os.path.dirname(STATE_FILE)
                if not os.path.exists(state_dir):
                    os.makedirs(state_dir, exist_ok=True)
                
                fd, temp_path = tempfile.mkstemp(dir=state_dir)
                try:
                    with os.fdopen(fd, 'w') as f:
                        json.dump(data, f)
                    os.replace(temp_path, STATE_FILE)
                except Exception:
                    if os.path.exists(temp_path): os.remove(temp_path)
                    raise
                
                self.send_response(200)
            except json.JSONDecodeError as e:
                self.send_error(400, f'Invalid JSON: {e}')
            except Exception as e:
                self.send_error(500, f'Internal Error: {e}')
        else:
            self.send_error(400, 'No content')
        self.end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        
        if parsed.path == '/status':
            if os.path.exists(STATE_FILE):
                try:
                    with open(STATE_FILE, 'r') as f:
                        self.wfile.write(json.dumps({'ok': True, 'state': json.load(f)}).encode())
                except Exception as e:
                    self.wfile.write(json.dumps({'ok': False, 'error': str(e)}).encode())
            else:
                self.wfile.write(json.dumps({'ok': False, 'error': 'no_state'}).encode())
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
                            self.wfile.write(json.dumps({'ok': True, 'grid': grid}).encode())
                        else:
                            self.wfile.write(json.dumps({'ok': False, 'error': 'grid_not_found'}).encode())
                except Exception as e:
                    self.wfile.write(json.dumps({'ok': False, 'error': str(e)}).encode())
            else:
                self.wfile.write(json.dumps({'ok': False, 'error': 'config_not_found'}).encode())

    def log_message(self, *args): pass

if __name__ == '__main__':
    port = int(os.environ.get('DOTA_GSI_PORT', 3000))
    server = http.server.HTTPServer(('127.0.0.1', port), GSIHandler)
    server.serve_forever()