import json, os, re, webbrowser, shutil
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler
import yt_cut as bot

root = Path(__file__).resolve().parent
folder = root / 'clips'
origin = 'http://127.0.0.1:8765'

def download(d):
    vid, name, start, end, quality, browser = d
    if not re.fullmatch(r'[\w-]{11}', vid, re.ASCII) or not re.fullmatch(r'[\w -]{1,100}', name):
        raise ValueError('نام یا شناسه نامعتبر است')
    if not 0 <= start < end <= 604800 or browser not in ('','chrome','firefox','edge','brave') or quality not in ('720','1080','2160','mp3','wav'):
        raise ValueError('تنظیمات نامعتبر است')
    folder.mkdir(exist_ok=True)
    bot.COOKIES_BROWSER = browser or None
    src = bot.download_clip('https://youtu.be/'+vid,start,end,quality)
    if not src:
        raise ValueError('فایل پیدا نشد')
    ext = Path(src).suffix[1:]
    target = folder / (bot.unique_name(folder,name,ext)+'.'+ext)
    shutil.move(src,target)
    return target.name

class Handler(BaseHTTPRequestHandler):
    def reply(self, body, mime='application/json'):
        self.send_response(200)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('X-Frame-Options','DENY')
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        if self.path != '/' or self.headers.get('Host') != origin[7:]:
            return self.send_error(404)
        self.reply((root/'index.html').read_text(encoding='utf8'),'text/html')

    def do_POST(self):
        if self.headers.get('Origin') != origin or self.headers.get('Host') != origin[7:] or self.path != '/clip':
            return self.send_error(403)
        try:
            n = int(self.headers['Content-Length'])
            if not 0 < n < 4096:
                raise ValueError()
            result = dict(file=download(json.loads(self.rfile.read(n))))
        except Exception as e:
            result = dict(error=bot.clean(e)[:350] or 'خطای دانلود')
        self.reply(json.dumps(result))

if __name__ == '__main__':
    server = HTTPServer(('127.0.0.1',8765),Handler)
    print(origin)
    webbrowser.open(origin)
    server.serve_forever()
