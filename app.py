"""Локальный сервер. Запуск из папки проекта — python app.py."""
import argparse
import json
import webbrowser
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit
from pathlib import Path
from analysis import tables, books, analyse
from gigachat import generate, check_connection, GigaError

WEB = Path(__file__).resolve().parent/'web'
TYPES = {'.html':'text/html; charset=utf-8','.css':'text/css','.js':'text/javascript',
         '.svg':'image/svg+xml','.woff2':'font/woff2'}
FILES = {'/'+p.relative_to(WEB).as_posix():p for p in WEB.rglob('*') if p.suffix in TYPES}
FILES['/'] = WEB/'index.html'

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def send(self,data,kind='application/json',status=200):
        if not isinstance(data,bytes):
            data = json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type',kind)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def valid(self):
        host = self.headers.get('Host','')
        port = self.server.server_port
        return (host in (f'127.0.0.1:{port}',f'localhost:{port}')
                and self.headers.get('Origin','http://'+host)=='http://'+host
                and self.headers.get('Sec-Fetch-Site')!='cross-site')

    def do_GET(self):
        if not self.valid():
            return self.send({},status=403)
        path = urlsplit(self.path).path
        if path in FILES:
            p = FILES[path]
            return self.send(p.read_bytes(),TYPES[p.suffix])
        if path=='/api/books':
            return self.send(books)
        if path.startswith('/api/data/') and path[10:] in tables:
            return self.send(tables[path[10:]])
        self.send({},status=404)

    def do_POST(self):
        if not self.valid() or self.path not in ('/api/ask','/api/gigachat/check') or self.headers.get_content_type()!='application/json':
            return self.send({},status=403)
        try:
            n = int(self.headers.get('Content-Length','0'))
            if not 0<n<=32768:
                raise ValueError
            body = json.loads(self.rfile.read(n))
            q = body.get('question','').strip()
            model = body.get('model','')
            previous = body.get('previous','')
            key = body.get('key','')
            if self.path=='/api/ask' and not 0<len(q)<=1000:
                raise ValueError
            if not all(isinstance(v,str) for v in (previous,key,model)) or len(model)>160 or len(key)>8192:
                raise ValueError
        except (ValueError,TypeError,KeyError,AttributeError):
            return self.send({'error':'Проверьте вопрос и длину сообщения.'},status=400)
        if self.path=='/api/gigachat/check':
            try:
                return self.send({'models':check_connection(key)})
            except GigaError as e:
                return self.send({'error':str(e)})
        answer = analyse(q,previous[:1200])
        if key and (answer['books'] or any(s['ids'] for s in answer['sources'])):
            try:
                answer['ai'],answer['model'] = generate(key,q,answer,model)
            except GigaError as e:
                answer['warning'] = 'GigaChat не ответил. '+str(e)
            except Exception:
                answer['warning'] = 'Не удалось обработать ответ GigaChat. Проверьте подключение в настройках.'
        self.send(answer)

if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--no-browser',action='store_true')
    parser.add_argument('--port',type=int,default=8765)
    args = parser.parse_args()
    try:
        server = ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    except PermissionError:
        raise SystemExit('Операционная система запретила запуск локального сервера.')
    except OSError:
        raise SystemExit(f'Порт {args.port} занят. Если программа уже открыта, вернитесь к ней в браузере. Для другого порта используйте --port 8766.')
    url = f'http://127.0.0.1:{server.server_port}/'
    print('Аналитик 1С  '+url+'   Для остановки нажмите Ctrl+C.',flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
