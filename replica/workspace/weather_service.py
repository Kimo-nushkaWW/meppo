import http.server
import json
import urllib.request
import sys
import traceback

class WeatherHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/health':
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'OK')
            return
        
        try:
            url = 'https://api.open-meteo.com/v1/forecast?latitude=57.1522&longitude=65.5272&current=temperature_2m,relative_humidity_2m,apparent_temperature,weather_code&timezone=Asia%2FYekaterinburg'
            with urllib.request.urlopen(url, timeout=10) as response:
                data = json.loads(response.read().decode())
            
            res_body = json.dumps({
                'city': 'Tyumen',
                'temp': data['current']['temperature_2m'],
                'feels_like': data['current']['apparent_temperature'],
                'humidity': data['current']['relative_humidity_2m'],
                'source': 'Open-Meteo'
            })
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(res_body.encode())
        except Exception as e:
            print(f'Error handling request: {e}', file=sys.stderr)
            traceback.print_exc(file=sys.stderr)
            self.send_response(500)
            self.end_headers()
            self.wfile.write(json.dumps({'error': str(e)}).encode())

if __name__ == '__main__':
    port = 18765
    try:
        server = http.server.HTTPServer(('127.0.0.1', port), WeatherHandler)
        print(f'Starting weather service on port {port}...', file=sys.stderr)
        server.serve_forever()
    except Exception as e:
        print(f'Failed to start server: {e}', file=sys.stderr)
        sys.exit(1)