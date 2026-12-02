from pathlib import Path

WEB_ROOT = Path(__file__).resolve().parent
ASSETS = {
    f'{kind}/{item.name}': (item, content_type)
    for kind, suffix, content_type in [('static', '.css', 'text/css'), ('static', '.js', 'text/javascript'),
                                        ('templates', '.html', 'text/html')]
    for item in (WEB_ROOT / kind).glob(f'*{suffix}')
}


def asset(path):
    item, kind = ASSETS[path]
    return item.read_bytes(), f'{kind}; charset=utf-8'
