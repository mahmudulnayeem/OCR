"""Local searchable-PDF maker. Run: python3 app.py  ->  http://127.0.0.1:8000"""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

MAX_BYTES = 2 * 1024**3
HERE = Path(__file__).parent
# .venv holds ocrmypdf plus the ocrmypdf-appleocr plugin (Apple Vision, runs on-device on the Neural Engine).
# Recreate: python3 -m venv .venv && .venv/bin/pip install ocrmypdf ocrmypdf-appleocr
VENV_OCRMYPDF = HERE / '.venv/bin/ocrmypdf'
OCRMYPDF = str(VENV_OCRMYPDF) if VENV_OCRMYPDF.exists() else 'ocrmypdf'
ENGINES = (['apple'] if VENV_OCRMYPDF.exists() else []) + ['tesseract']
DICTIONARY = Path('/usr/share/dict/words')
WORDS = {w.strip().lower() for w in DICTIONARY.open()} if DICTIONARY.exists() else set()
SUFFIXES = ('', 's', 'es', 'ed', 'd', 'ing', 'ly')  # the system word list has few inflected forms
# ./tessdata holds the slower, more accurate tessdata_best models; without it the Homebrew (fast) models are used.
# Add a language: drop <lang>.traineddata from github.com/tesseract-ocr/tessdata_best into ./tessdata and restart.
TESSDATA = HERE / 'tessdata'
ENV = {**os.environ, **({'TESSDATA_PREFIX': str(TESSDATA)} if TESSDATA.is_dir() else {})}
LANGS = subprocess.run(['tesseract', '--list-langs'], capture_output=True, text=True, env=ENV).stdout.split('\n')[1:]
LANGS = [lang for lang in LANGS if lang and lang not in ('osd', 'snum')]
# One PDF at a time; the rest wait in a queue. Each PDF already uses every CPU core for its pages.
# Tested 3 at once on this 8-core, 8 GB Mac: Apple's engine timed out and 3 of 5 PDFs failed.
PARALLEL_JOBS = 1
SLOTS = threading.BoundedSemaphore(PARALLEL_JOBS)
JOBS = {}  # ponytail: in memory, temp files live until the server stops; add expiry if this runs for days

PAGE = """<!doctype html><meta charset=utf-8><title>Searchable PDF</title>
<style>
body{font:16px system-ui;max-width:72rem;margin:2rem auto;padding:0 1rem}
progress{width:100%;height:1.2rem}
#out{display:grid;grid-template-columns:3fr 2fr;gap:1rem}
@media(max-width:800px){#out{grid-template-columns:1fr}}
iframe,pre{width:100%;height:75vh;border:1px solid #999;margin:0;box-sizing:border-box}
pre{overflow:auto;white-space:pre-wrap;padding:.5rem}
td,th{padding:.15rem .8rem;text-align:right;border-bottom:1px solid #ddd}
#jobs{width:100%}#jobs td{text-align:left}#jobs progress{width:10rem}#jobs button{margin-left:.5rem}
.bad{background:#fdd}.ok{background:#ffe9b3}
</style>
<h1>Scanned PDF &rarr; searchable PDF</h1>
<p><label>PDFs <input type=file id=f accept=application/pdf multiple></label>
<label>Engine <select id=e>{{ENGINES}}</select></label>
<label>Language <select id=l>{{LANGS}}</select></label>
<button id=b>Convert</button>
<p id=s role=status></p>
<table id=jobs aria-label="Files"></table>
<div id=result hidden>
<h2 id=name></h2>
<h2>How well was it read?</h2>
<p id=summary></p>
<details><summary>Per page</summary><table id=t></table></details>
<p><small>This is the share of recognised words that are real English words. It is a rough guide, not a measured
accuracy: a perfect read of clean text scores about 90%, because names and rare words are not in the word list.
For a real number, pick a paragraph, compare it by eye against the recognised text below and count the wrong
words.</small></p>
<h2>Preview</h2>
<div id=out><iframe id=v title="Searchable PDF preview"></iframe><pre id=x aria-label="Recognised text"></pre></div>
</div>
<script>
const $ = id => document.getElementById(id)
const sleep = ms => new Promise(r => setTimeout(r, ms))
$('b').onclick = () => {
  $('s').textContent = $('f').files.length ? '' : 'Pick one or more PDFs first.'
  for (const file of $('f').files) convert(file)  // the server queues them
}
async function convert(file) {
  const tr = $('jobs').appendChild(row('td', [file.name, '', 'Uploading...', '']))
  const [, barCell, status, actions] = tr.children
  const bar = barCell.appendChild(document.createElement('progress'))
  try {
    const start = await fetch('/ocr?lang=' + $('l').value + '&engine=' + $('e').value, {method: 'POST', body: file})
    if (!start.ok) throw new Error(await start.text())
    const id = await start.text()
    let job
    for (;;) {
      job = await (await fetch('/status?id=' + id)).json()
      if (job.state !== 'running' && job.state !== 'queued') break
      if (job.total) { bar.max = job.total; bar.value = job.pages.length }
      status.textContent = job.state === 'queued' ? 'Waiting in queue' : !job.total ? 'Working...'
        : job.pages.length < job.total ? 'Read ' + job.pages.length + ' of ' + job.total + ' pages'
        : 'All pages read, building PDF...'
      await sleep(1000)
    }
    if (job.state === 'error') throw new Error(job.error)
    status.textContent = 'Done'
    const link = actions.appendChild(document.createElement('a'))
    link.href = '/result?id=' + id; link.textContent = 'Download'
    link.download = file.name.replace(/\.pdf$/i, '') + '_searchable.pdf'
    const view = actions.appendChild(document.createElement('button'))
    view.textContent = 'View'; view.onclick = () => show(id, job, file.name)
    if ($('result').hidden) show(id, job, file.name)
  } catch (e) { status.textContent = 'Failed: ' + e.message }
  bar.remove()
}
function show(id, job, name) {
  $('v').src = '/result?id=' + id
  $('name').textContent = name
  $('x').textContent = job.text
  const words = job.pages.reduce((n, p) => n + p.words, 0), real = job.pages.reduce((n, p) => n + (p.real || 0), 0)
  $('summary').textContent = !words ? 'No words were recognised. Check the language, or the scan may be too faint.'
    : job.pages[0].real === null ? words + ' words recognised. No quality estimate for this language.'
    : real + ' of ' + words + ' recognised words (' + Math.round(100 * real / words) + '%) are real English words.'
  $('t').replaceChildren(row('th', ['Page', 'Words', 'Real words']), ...job.pages.map(p => {
    const share = p.real === null || !p.words ? null : Math.round(100 * p.real / p.words)
    const tr = row('td', [p.page, p.words, share === null ? '-' : share + '%'])
    if (share !== null && share < 75) tr.className = share < 60 ? 'bad' : 'ok'
    return tr
  }))
  $('result').hidden = false
}
function row(tag, cells) {
  const tr = document.createElement('tr')
  for (const c of cells) tr.appendChild(document.createElement(tag)).textContent = c
  return tr
}
</script>"""


def ocr_command(src, dst, lang, sidecar, engine):
    # No --deskew: it re-encodes every page image (7x bigger file) and did not change the text on test pages.
    return [OCRMYPDF, '-l', lang,
            '-k',                 # keep per-page text files: they give progress and the quality estimate
            '--skip-text',        # leave pages that already have text alone
            '--rotate-pages',
            '--oversample', '300',  # upsample low-DPI scans before reading; the visible page is untouched
            # Always name the engine: once the Apple plugin is installed it takes over unless told otherwise.
            *(['--ocr-engine', 'appleocr'] if engine == 'apple'
              else [*(['--ocr-engine', 'tesseract'] if OCRMYPDF != 'ocrmypdf' else []), '--clean']),  # denoise Tesseract's copy
            '--optimize', '1', '--sidecar', str(sidecar), str(src), str(dst)]


def is_real_word(word):
    return any(word[:len(word) - len(s)] in WORDS for s in SUFFIXES if word.endswith(s) and len(word) > len(s))


def text_stats(text, lang):
    words = [w.lower() for w in re.findall(r'[A-Za-z]{2,}', text)] if lang == 'eng' else text.split()
    return {'words': len(words), 'real': sum(map(is_real_word, words)) if lang == 'eng' and WORDS else None}


def page_stats(work, lang):
    """One entry per page the engine has finished, read from ocrmypdf's kept temp files."""
    return [{'page': int(txt.name[:6]), **text_stats(txt.read_text(errors='ignore'), lang)}
            for txt in sorted(work.glob('ocrmypdf.io.*/[0-9]*_ocr_*.txt'))]


def run_job(job):
    with SLOTS:
        job['state'] = 'running'
        convert(job)


def convert(job):
    work = job['work']
    count = subprocess.run(['qpdf', '--show-npages', str(work / 'in.pdf')], capture_output=True, text=True)
    job['total'] = int(count.stdout) if count.stdout.strip().isdigit() else 0  # 0 = unknown, bar stays indeterminate
    run = subprocess.run(ocr_command(work / 'in.pdf', work / 'out.pdf', job['lang'], work / 'text.txt', job['engine']),
                         capture_output=True, text=True, env={**ENV, 'TMPDIR': str(work)})
    if run.returncode or not (work / 'out.pdf').exists():
        job['error'] = run.stderr[-2000:] or 'OCR failed.'
        job['state'] = 'error'
    else:
        job['state'] = 'done'


def status(job):
    body = {'state': job['state'], 'total': job['total'], 'pages': page_stats(job['work'], job['lang']),
            'error': job.get('error')}
    if job['state'] == 'done':
        body['text'] = (job['work'] / 'text.txt').read_text(errors='replace').replace('\f', '\n\n----------\n\n')
    return body


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body, ctype='text/plain; charset=utf-8'):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # status polling would flood the terminal
        pass

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == '/':
            options = lambda values: ''.join(f'<option>{value}</option>' for value in values)
            page = PAGE.replace('{{LANGS}}', options(LANGS)).replace('{{ENGINES}}', options(ENGINES))
            return self.reply(200, page.encode(), 'text/html; charset=utf-8')
        job = JOBS.get(parse_qs(url.query).get('id', [''])[0])
        if not job:
            return self.reply(404, b'Unknown job.')
        if url.path == '/status':
            return self.reply(200, json.dumps(status(job)).encode(), 'application/json')
        if url.path == '/result' and job['state'] == 'done':
            return self.reply(200, (job['work'] / 'out.pdf').read_bytes(), 'application/pdf')
        self.reply(404, b'Not found.')

    def do_POST(self):
        query = parse_qs(urlparse(self.path).query)
        lang, engine = query.get('lang', ['eng'])[0], query.get('engine', [ENGINES[0]])[0]
        size = int(self.headers.get('Content-Length') or 0)
        if lang not in LANGS or engine not in ENGINES or not 0 < size <= MAX_BYTES:
            return self.reply(400, b'Bad language, engine or file size.')
        holder = tempfile.TemporaryDirectory()  # removed when the server exits
        job = {'state': 'queued', 'total': 0, 'holder': holder, 'work': Path(holder.name), 'lang': lang, 'engine': engine}
        with open(job['work'] / 'in.pdf', 'wb') as out:
            remaining = size
            while remaining:
                chunk = self.rfile.read(min(remaining, 1 << 20))
                if not chunk:
                    return holder.cleanup()
                out.write(chunk)
                remaining -= len(chunk)
        job_id = uuid.uuid4().hex
        JOBS[job_id] = job
        threading.Thread(target=run_job, args=(job,), daemon=True).start()
        self.reply(200, job_id.encode())


def demo():
    assert 'appleocr' in ocr_command('a', 'b', 'eng', 'c', 'apple')
    assert 'appleocr' not in ocr_command('a', 'b', 'eng', 'c', 'tesseract')
    if WORDS:
        assert text_stats('The sailors passed Gazctte', 'eng') == {'words': 4, 'real': 3}
    assert text_stats('one two', 'ben') == {'words': 2, 'real': None}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp, 'ocrmypdf.io.x')
        folder.mkdir()
        (folder / '000002_ocr_tess.txt').write_text('one two')
        (folder / '000001_ocr_hocr.txt').write_text('')
        (folder / 'sidecar.txt').write_text('ignored')
        assert page_stats(Path(tmp), 'ben') == [{'page': 1, 'words': 0, 'real': None},
                                                {'page': 2, 'words': 2, 'real': None}]
    print('ok')


if __name__ == '__main__':
    if sys.argv[1:] == ['demo']:
        demo()
    else:
        print('Open http://127.0.0.1:8000')
        ThreadingHTTPServer(('127.0.0.1', 8000), Handler).serve_forever()
