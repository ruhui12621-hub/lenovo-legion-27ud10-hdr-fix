"""Check repository-relative inline Markdown links without network access.

Use the Git index for exact path spelling (including on Windows) and working
files for content. Stage new pages first. Handles the ATX headings and simple
inline destinations used in this repository, including GitHub line links.
"""
import posixpath
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]


def scan(text):
    anchors, links = set(), []
    fence = None
    for number, line in enumerate(text.splitlines(), 1):
        if fence:
            if re.fullmatch(r' {0,3}' + fence + r'\s*', line):
                fence = None
            continue
        opening = re.match(r' {0,3}(`{3,}|~{3,})', line)
        if opening:
            mark = opening[1]
            fence = mark[0] + '{' + str(len(mark)) + ',}'
            continue
        heading = re.match(r'^#{1,6}\s+(.+)', line)
        if heading:
            title = re.sub(r'\[([^]]+)\]\([^)]+\)', r'\1', heading[1]).strip()
            slug = re.sub(r'[^\w -]', '', title.lower()).replace(' ', '-')
            anchor = slug
            index = 0
            while anchor in anchors:
                index += 1
                anchor = f'{slug}-{index}'
            anchors.add(anchor)
        for href in re.findall(r'\]\(([^\s)]+)\)', line):
            url = urlsplit(href)
            if not url.scheme and not url.netloc:
                links.append((number, href, unquote(url.path), unquote(url.fragment)))
    return anchors, links


def main():
    output = subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT)
    files = {p for p in output.decode().split('\0') if p and (ROOT / p).is_file()}
    dirs = {parent.as_posix() for p in files for parent in Path(p).parents}
    pages = {p: scan((ROOT / p).read_text(encoding='utf-8-sig'))
             for p in sorted(files) if p.endswith('.md')}
    count = errors = 0
    for page, (_, links) in pages.items():
        for number, href, path, fragment in links:
            count += 1
            target = posixpath.normpath(posixpath.join(posixpath.dirname(page), path)) if path else page
            if target in dirs and fragment:
                target = posixpath.normpath(posixpath.join(target, 'README.md'))
            if target not in files and target not in dirs:
                problem = 'missing path or incorrect case'
            elif fragment and target in pages and fragment not in pages[target][0]:
                problem = 'missing heading'
            elif fragment and target in files and (span := re.fullmatch(r'L(\d+)(?:-L(\d+))?', fragment)):
                size = len((ROOT / target).read_bytes().splitlines())
                if 1 <= int(span[1]) <= int(span[2] or span[1]) <= size:
                    continue
                problem = 'line outside file'
            else:
                continue
            print(f'{page}:{number} {problem} — {href}', file=sys.stderr)
            errors += 1
    print(f'{len(pages)} Markdown files, {count} local links, {errors} errors')
    return int(errors > 0)


if __name__ == '__main__':
    raise SystemExit(main())
