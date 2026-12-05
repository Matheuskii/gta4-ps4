#!/usr/bin/env python3
"""Identify an Orbis build and rank the 64-byte sampler buckets with its ELF."""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import subprocess

from ps4 import ROOT, digest, label, read_build, save_json
import tomllib


def manifest(a):
    with a.elf.open('rb') as f:
        if f.read(4) != b'\x7fELF':
            raise ValueError('ELF inválido')
    with a.eboot.open('rb') as f:
        if f.read(4) != bytes.fromhex('4f153d1d'):
            raise ValueError('EBOOT sem cabeçalho SELF Orbis')
    hashes = {k: digest(getattr(a, k)) for k in ('elf','eboot','pkg','profile')}
    # GNU readelf may exit 1 on an unrelated Orbis .note.dlopen.
    sections = subprocess.check_output(['readelf', '-WS', str(a.elf)], text=True)
    match = None
    if '.note.gnu.build-id' in sections.split():
        notes = subprocess.run(['readelf', '-n', str(a.elf)], capture_output=True, text=True)
        match = re.search(r'Build ID:\s*([0-9a-fA-F]+)', notes.stdout)
        if not match:
            raise ValueError('Falha ao ler a seção GNU build ID do ELF')
    save_json(a.builds / (label(a.build) + '.json'),
              dict(build=a.build, sha256=hashes, elf_build_id=match[1] if match else None,
                   profile_values=tomllib.loads(a.profile.read_text()), schema=1))


def symbol_table(elf):
    output = subprocess.check_output(['nm', '-S', '-n', '-C', '--defined-only', str(elf)], text=True)
    funcs = {}
    anchor = None
    for line in output.splitlines():
        fields = line.split(None, 3)
        if len(fields) != 4 or fields[2] not in ('t','T','W','w','i','I'):
            continue
        start, size = (int(n,16) for n in fields[:2])
        if fields[3] == 'rex::ps5diag::NowMs()':
            anchor = start
        if size and (start not in funcs or fields[2] == 'T'):
            funcs[start] = (start+size, fields[3])
    if anchor is None:
        raise ValueError('ELF sem símbolo âncora rex::ps5diag::NowMs()')
    return sorted(funcs), funcs, anchor


def rank(lines, table):
    starts, funcs, anchor = table
    hits = defaultdict(Counter)
    # "part" lines contain disjoint buckets. Parent-pair lines are a second
    # projection of the same samples and would duplicate them here.
    row = re.compile(r'ps5 prof: tid (\d+) (.+?): \d+ samples, \d+ '
                     r'(in game code|in libraries, by caller) part \d+:(.*)')
    for line in lines:
        m = row.search(line)
        if not m:
            continue
        group = hits[(m[1],m[2],m[3])]
        for offset, count in re.findall(r'\b([\dA-Fa-f]+):(\d+)\b', m[4]):
            addr = anchor + int(offset,16) - 0x10000000
            i = bisect_right(starts,addr) - 1
            # The emitter rounds down to 64 bytes relative to its anchor.
            name = '[bloco sem atribuição única]'
            if i >= 0:
                end, fn = funcs[starts[i]]
                if addr+64 <= end and (i+1 == len(starts) or starts[i+1] >= addr+64):
                    name = fn
            group[name] += int(count)
    return hits


def symbolize(a):
    identity = json.loads(a.manifest.read_text())
    lines = a.log.read_text(encoding='utf-8-sig',errors='replace').splitlines()
    if read_build(lines) != identity['build'] or digest(a.elf) != identity['sha256']['elf']:
        raise ValueError('Build do log ou SHA-256 do ELF diverge do manifesto')
    groups = rank(lines, symbol_table(a.elf))
    if not any(groups.values()):
        print('Nenhum bloco de amostras do sampler neste log.')
        return
    for (tid,role,kind), buckets in sorted(groups.items()):
        print(f'{role} · tid {tid} · {kind} · {sum(buckets.values())} amostras publicadas')
        for name,n in buckets.most_common(a.top):
            print(f'  {n:6}  {name}')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(required=True)
    m=sub.add_parser('manifest'); m.add_argument('build'); m.add_argument('--builds',type=Path,default=ROOT/'builds')
    for k in ('pkg','eboot','elf','profile'):
        m.add_argument('--'+k,type=Path,required=True)
    m.set_defaults(run=manifest)
    s=sub.add_parser('rank'); s.add_argument('log',type=Path); s.add_argument('--elf',type=Path,required=True)
    s.add_argument('--manifest',type=Path,required=True); s.add_argument('--top',type=int,default=15)
    s.set_defaults(run=symbolize)
    a=p.parse_args()
    try:
        a.run(a)
    except (OSError,ValueError,KeyError,subprocess.CalledProcessError) as e:
        p.exit(1,f'Erro: {e}\n')


if __name__ == '__main__':
    main()
