import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from ..model.errors import InputError
from .routes import PREFIX, get, post

MAX_BODY = 16 * 1024 * 1024


class Handler(BaseHTTPRequestHandler):
    server_version = 'Stacktide'
    protocol_version = 'HTTP/1.0'

    def setup(self):
        self.request.settimeout(15)
        super().setup()

    def respond(self, code, value, content_type='application/json; charset=utf-8'):
        data = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ('/', PREFIX.rstrip('/')):
            self.send_response(303)
            self.send_header('Location', PREFIX)
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        try:
            response = get(path)
        except InputError as error:
            self.respond(404, {'error': str(error)})
        except KeyError:
            self.respond(404, {'error': '地址不存在'})
        else:
            if isinstance(response, tuple):
                self.respond(200, *response)
            else:
                self.respond(200, response)

    def do_POST(self):
        if self.headers.get_content_type() != 'application/json':
            self.respond(415, {'error': '请提交 JSON 文档'})
            return
        try:
            length = int(self.headers.get('Content-Length', ''))
        except ValueError:
            self.respond(411, {'error': '请求需要内容长度'})
            return
        if not 0 < length <= MAX_BODY:
            self.respond(413, {'error': '请求内容需要介于 1 字节与 16 MiB 之间'})
            return
        try:
            body = self.rfile.read(length)
            if len(body) < length:
                raise InputError('请求', '内容提前结束')
            result = post(urlsplit(self.path).path, body)
        except TimeoutError:
            self.respond(408, {'error': '等待输入超时'})
        except InputError as error:
            self.respond(422, {'error': str(error)})
        except KeyError:
            self.respond(404, {'error': '地址不存在'})
        else:
            self.respond(200, result)


def create_server(host, port):
    return ThreadingHTTPServer((host, port), Handler)
