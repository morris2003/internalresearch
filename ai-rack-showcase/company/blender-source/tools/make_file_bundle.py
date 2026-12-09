#!/usr/bin/env python3
"""make_file_bundle.py: the file:// bundles of the research pages' real-time hero (format rt-file-bundle/1, see
company/shared/rt/FORMAT.md, "file:// bundles").

Opened from disk (file://), browsers block fetch() and module imports of local files but still run classic
<script src>. A bundle is a classic script that holds every file of one rt/ folder (gzip, base64, with size and
SHA-256). The page patch (apply_rt.py) loads ../shared/rt/file-bundle.js and rt/file-bundle.js only when the page is
opened from disk and answers the player's requests from them; over http(s) the bundles are never read.

Usage (Python 3 standard library only; run in company/, or give paths):
    python3 -I make_file_bundle.py <page> [<page> ...]   write <page>/rt/file-bundle.js (an identical bundle is not
                                                          rewritten)
    python3 -I make_file_bundle.py shared                 the shared player's bundle (shared/rt/file-bundle.js)
    python3 -I make_file_bundle.py --all                  every folder of company/ that has an rt/ folder
    python3 -I make_file_bundle.py <page> --check         changes nothing; "up to date", or every file added, removed or
                                                          changed since the bundle was made, and a bundle that is cut
                                                          short or damaged; exits 1 on any problem
<page> is a page folder (gmt, company/gmt, an absolute path; a name that is not a folder here is looked up in
company/) or its rt/ folder.

Bundled: every file of the rt/ folder, sub-folders included (rt/lm/*.webp), except documentation (*.md, *.txt,
README*, LICENSE*), hidden files and folders (.*), OS clutter (Thumbs.db, desktop.ini) and the bundle itself.
Output is deterministic (gzip level 9 with a fixed header: mtime 0, no name; sorted keys; no timestamps or machine
paths), so the same files always give the same bundle, from Blender's Python (rt_export.refresh_file_bundle) or any
other. The bundle is written to a hidden temporary file (.file-bundle.js.tmp) and renamed over the old one, so an
interrupted run leaves the old bundle.

Used by: rt_export.py (refresh_file_bundle: main([page folder]) at the end of every export) and apply_rt.py --check
(bundle_check: check(page folder)).
"""
import base64
import hashlib
import json
import os
import re
import struct
import sys
import zlib

FORMAT = 'rt-file-bundle/1'
BUNDLE = 'file-bundle.js'
TMP = '.file-bundle.js.tmp'
# company/ (this file is company/blender-source/tools/make_file_bundle.py)
COMPANY = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# content types the page's fetch shim answers with (a fixed table: mimetypes reads the Windows registry)
TYPES = {'.glb': 'model/gltf-binary', '.bin': 'application/octet-stream', '.json': 'application/json',
         '.js': 'text/javascript', '.mjs': 'text/javascript', '.webp': 'image/webp', '.png': 'image/png',
         '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.ktx2': 'image/ktx2', '.hdr': 'image/vnd.radiance',
         '.exr': 'image/x-exr', '.wasm': 'application/wasm', '.csv': 'text/csv'}
JUNK = {'thumbs.db', 'desktop.ini'}
HEAD_RX = re.compile(r'^/\* .*? ' + re.escape(FORMAT) + r' (\{.*\}) \*/$')
OPEN = '(document.currentScript, {'
REGISTER = ('(function (s, files) { (window.RT_FILE_BUNDLES = window.RT_FILE_BUNDLES || []).push('
            '{ base: s ? s.src : "", files }); })')


def is_doc(name):
    low = name.lower()
    return low.endswith(('.md', '.txt')) or low.startswith(('readme', 'license', 'licence'))


def skipped(name):
    return name.startswith('.') or name.lower() in JUNK or name == '__pycache__'


def rt_dir(arg):
    """the rt/ folder for a command-line argument: a page folder or an rt/ folder, here or in company/"""
    for base in ('', COMPANY):
        p = os.path.abspath(os.path.join(base, arg))
        if os.path.isdir(os.path.join(p, 'rt')):
            return os.path.join(p, 'rt')
        if os.path.basename(os.path.normpath(p)) == 'rt' and os.path.isdir(p):
            return os.path.normpath(p)
    return None


def label(rt):
    """<page>/rt: names the folder in messages and in the bundle's header (no machine path in the bundle)"""
    return os.path.basename(os.path.dirname(os.path.normpath(rt))) + '/rt'


def collect(rt):
    """[(path relative to rt/, POSIX), bytes)] of every bundled file, sorted by path"""
    out = []
    for root, dirs, names in os.walk(rt):
        dirs[:] = sorted(d for d in dirs if not skipped(d))
        for n in names:
            if skipped(n) or is_doc(n) or (root == rt and n in (BUNDLE, TMP)):
                continue
            full = os.path.join(root, n)
            if not os.path.isfile(full):
                continue
            rel = os.path.relpath(full, rt).replace(os.sep, '/')
            with open(full, 'rb') as fh:
                out.append((rel, fh.read()))
    out.sort(key=lambda x: x[0])
    return out


def gzip9(data):
    """gzip, level 9, the same bytes on every machine: fixed header (no name, mtime 0, XFL 2, OS 255), raw deflate,
    CRC-32 and size (gzip.compress writes the OS byte of the platform in some Python versions)"""
    c = zlib.compressobj(9, zlib.DEFLATED, -15, 8)
    body = c.compress(data) + c.flush()
    return (b'\x1f\x8b\x08\x00\x00\x00\x00\x00\x02\xff' + body +
            struct.pack('<II', zlib.crc32(data) & 0xffffffff, len(data) & 0xffffffff))


def ctype(path):
    return TYPES.get(os.path.splitext(path)[1].lower(), 'application/octet-stream')


def manifest_of(files):
    return {p: {'sha256': hashlib.sha256(b).hexdigest(), 'size': len(b)} for p, b in files}


def dumps(o):
    return json.dumps(o, sort_keys=True, separators=(',', ':'), ensure_ascii=True)


def render(rt, files):
    """the bundle's text (ASCII) for these files"""
    man = manifest_of(files)
    head = '/* file:// bundle of %s (make_file_bundle.py; read only when a page is opened from disk) %s %s */' % (
        label(rt), FORMAT, dumps(man).replace('*/', '*\\/'))
    rows = []
    for p, b in files:
        ent = {'data': base64.b64encode(gzip9(b)).decode('ascii'), 'sha256': man[p]['sha256'], 'size': len(b),
               'type': ctype(p)}
        rows.append(dumps(p) + ': ' + dumps(ent))
    return '\n'.join([head, REGISTER, OPEN] + [r + ',' for r in rows[:-1]] + rows[-1:] + ['});', ''])


def build(rt):
    """write rt/file-bundle.js; returns one line for the log"""
    files = collect(rt)
    text = render(rt, files).encode('ascii')
    path = os.path.join(rt, BUNDLE)
    raw = sum(len(b) for _, b in files)
    what = '%s/%s: %d files, %.2f MB -> %.2f MB' % (label(rt), BUNDLE, len(files), raw / 1e6, len(text) / 1e6)
    try:
        with open(path, 'rb') as fh:
            if fh.read() == text:
                return what + ' (unchanged)'
    except OSError:
        pass
    tmp = os.path.join(rt, TMP)
    try:
        with open(tmp, 'wb') as fh:
            fh.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return what + ' (written)'


def _decoded(text):
    """the bundle's files {path: entry} parsed back from its text, or None (cut short or damaged)"""
    i = text.find('\n' + OPEN)
    j = text.rfind('});')
    if i < 0 or j < i:
        return None
    try:
        return json.loads(text[i + 1 + len(OPEN) - 1:j + 1])
    except ValueError:
        return None


def check(d):
    """problems of the bundle of folder d (a page folder, shared/, or an rt/ folder): [] = up to date"""
    rt = rt_dir(d)
    if not rt:
        return ['no rt/ folder at %s' % d]
    path = os.path.join(rt, BUNDLE)
    if not os.path.isfile(path):
        return ['missing: %s (run make_file_bundle.py)' % BUNDLE]
    with open(path, 'rb') as fh:
        raw = fh.read()
    try:
        text = raw.decode('ascii')
    except UnicodeDecodeError:
        return ['damaged: %s is not ASCII text' % BUNDLE]
    m = HEAD_RX.match(text.split('\n', 1)[0])
    try:
        man = json.loads(m.group(1)) if m else None
    except ValueError:
        man = None
    if not isinstance(man, dict):
        return ['damaged: %s has no readable %s header (cut short or damaged)' % (BUNDLE, FORMAT)]
    files = collect(rt)
    now = manifest_of(files)
    probs = ['changed: ' + p for p in sorted(now) if p in man and man[p] != now[p]]
    probs += ['added: ' + p for p in sorted(now) if p not in man]
    probs += ['removed: ' + p for p in sorted(man) if p not in now]
    if probs:
        return probs
    if render(rt, files).encode('ascii') == raw:
        return []
    # not byte-identical to a fresh build: either cut short / damaged, or written by a Python whose zlib deflates the
    # same files to other bytes; decode every copy to tell them apart
    ents = _decoded(text)
    if not isinstance(ents, dict) or sorted(ents) != sorted(now):
        return ['damaged: %s differs from a fresh build and does not parse (cut short or damaged)' % BUNDLE]
    data = dict(files)
    for p in sorted(ents):
        e = ents[p]
        try:
            b = zlib.decompress(base64.b64decode(e['data'], validate=True), 31)
        except (KeyError, TypeError, ValueError, zlib.error) as x:
            probs.append('damaged: %s does not decode (%s)' % (p, x))
            continue
        if b != data[p] or e.get('size') != len(b) or e.get('sha256') != now[p]['sha256'] or e.get('type') != ctype(p):
            probs.append('damaged: %s does not decode to the file' % p)
    return probs


def targets(args):
    if '--all' in args:
        return [os.path.join(COMPANY, n, 'rt') for n in sorted(os.listdir(COMPANY))
                if os.path.isdir(os.path.join(COMPANY, n, 'rt'))]
    return [a for a in args if not a.startswith('--')]


def main(argv):
    args = list(argv)
    names = targets(args)
    if not names or any(a not in ('--check', '--all') for a in args if a.startswith('--')):
        print(__doc__)
        return 2
    bad = 0
    for a in names:
        rt = rt_dir(a)
        if not rt:
            print('make_file_bundle: no rt/ folder for %s (here or in %s)' % (a, COMPANY))
            bad += 1
            continue
        if '--check' not in args:
            print('make_file_bundle: ' + build(rt))
            continue
        probs = check(rt)
        if not probs:
            size = os.path.getsize(os.path.join(rt, BUNDLE))
            print('%s/%s: up to date (%d files, %.2f MB)' % (label(rt), BUNDLE, len(collect(rt)), size / 1e6))
        else:
            bad += 1
            print('%s/%s: NOT up to date' % (label(rt), BUNDLE))
            for p in probs:
                print('  ' + p)
            print('  -> python3 -I blender-source/tools/make_file_bundle.py %s' % os.path.basename(os.path.dirname(rt)))
    return 1 if bad else 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except OSError as e:
        print('make_file_bundle: %s' % e)
        sys.exit(1)
