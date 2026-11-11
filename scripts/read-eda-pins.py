#!/usr/bin/env python3
"""Read LCEDA v3 eprj2 via a temporary copy; emit only schematic pin evidence.

Requires cryptography. Never starts EDA or writes beside the source database.
Format verified against installed LCEDA app.js: history data is AES-128-GCM
(tag appended, history UUID as IV), then gzip, then line-oriented JSON pairs.
Project history cipher material stays in memory and is never printed/exported.
This is a connectivity extractor, not an ERC, footprint or PCB routing checker.
"""
import argparse
import base64
import collections
import gzip
import hashlib
import json
import math
from pathlib import Path
import shutil
import sqlite3
import tempfile
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def records(doc, kind):
    return [(a, b) for a, b in doc['records'].values() if b is not None and a['type'] == kind]


def attrs(doc):
    result = collections.defaultdict(dict)
    for _, value in records(doc, 'ATTR'):
        result[value.get('parentId')][value['key']] = value.get('value')
    return result


def extract(copy_path, source_name, digest):
    db = sqlite3.connect(f'file:{copy_path}?mode=ro&immutable=1', uri=True)
    db.row_factory = sqlite3.Row
    project = db.execute('SELECT updated_at,branch_uuid FROM projects').fetchone()
    branch = db.execute('SELECT history_uuid FROM branches WHERE uuid=?', (project['branch_uuid'],)).fetchone()
    # UUID is validated before quoting the dynamic per-branch table name.
    branch_uuid = project['branch_uuid']
    if len(branch_uuid) != 32 or any(c not in '0123456789abcdef' for c in branch_uuid):
        raise ValueError('Invalid branch UUID')
    history = {row['uuid']: row for row in db.execute(f'SELECT * FROM project_history_{branch_uuid}')}
    chain, node = [], branch['history_uuid']
    while node:
        if node in chain:
            raise ValueError('History ancestry cycle')
        chain.append(node)
        node = history[node]['parent']
    documents, count = {}, 0
    for node in reversed(chain):
        cipher = AESGCM(bytes.fromhex(history[node]['key']))
        for row in db.execute('SELECT dataStr FROM history_data WHERE history_uuid=? ORDER BY id', (node,)):
            # Do not persist plaintext histories: they contain unrelated metadata.
            plain = gzip.decompress(cipher.decrypt(bytes.fromhex(node), base64.b64decode(row['dataStr']), None)).decode()
            count += 1
            doc = None
            for line in plain.split('|\n'):
                head, value = line.split('||', 1)
                head = json.loads(head)
                value = value.rstrip('|')
                value = json.loads(value) if value else None
                if head['type'] == 'DOCHEAD':
                    doc = value['uuid']
                    documents.setdefault(doc, {'records': {}})['head'] = value
                    documents[doc]['ticket'] = head['ticket']
                elif head['type'] != 'EDIT_HEAD' and doc:
                    documents[doc]['records'][(head['type'], head.get('id'))] = (head, value)
    structure = json.loads(db.execute('SELECT structure FROM project_structures WHERE branch_uuid=? ORDER BY ticket DESC,id DESC LIMIT 1', (branch_uuid,)).fetchone()[0])
    if len(structure['sheets']) != 1:
        raise ValueError('Select a sheet explicitly for a multi-sheet project')
    sheet_id = next(iter(structure['sheets']))
    sheet = documents[sheet_id]
    if str(sheet['head']['version']) != str(structure['sheets'][sheet_id]['version']):
        raise ValueError('History head and current project structure disagree')
    attributes = attrs(sheet)
    lines = [v for _, v in records(sheet, 'LINE') if v.get('lineGroup')]

    def on_segment(x, y, line):
        ax, ay, bx, by = [line[k] for k in ('startX', 'startY', 'endX', 'endY')]
        return (min(ax, bx) <= x <= max(ax, bx) and min(ay, by) <= y <= max(ay, by)
                and abs((x-ax)*(by-ay)-(y-ay)*(bx-ax)) < 1e-6)

    pins = []
    for comp_head, comp in records(sheet, 'COMPONENT'):
        ca = attributes[comp_head['id']]
        symbol = documents.get(ca.get('Symbol'))
        if not symbol:
            continue
        sa = attrs(symbol)
        device = documents.get(ca.get('Device'))
        inherited = records(device, 'META')[0][1].get('attributes', {}) if device else {}
        for pin_head, pin in records(symbol, 'PIN'):
            pa = sa[pin_head['id']]
            x, y = pin['x'], pin['y']
            if comp['isMirror']:
                raise ValueError('Mirrored symbol transform requires explicit validation')
            angle = math.radians(-comp['rotation'])
            x, y = (round(comp['x']+x*math.cos(angle)-y*math.sin(angle), 5),
                    round(comp['y']+x*math.sin(angle)+y*math.cos(angle), 5))
            groups = {line['lineGroup'] for line in lines if on_segment(x, y, line)}
            nets = {attributes[g].get('NET') or 'unnamed:'+g for g in groups}
            if ca.get('Global Net Name'):
                nets.add(ca['Global Net Name'])
            pins.append({'ref': ca.get('Designator', 'power'), 'pin': pa.get('Pin Number'),
                         'name': pa.get('Pin Name'), 'nets': sorted(nets), 'x': x, 'y': y,
                         'value': ca.get('Value') or inherited.get('Value')})
    aliases = {}

    def root(net):
        aliases.setdefault(net, net)
        if aliases[net] != net:
            aliases[net] = root(aliases[net])
        return aliases[net]

    for pin in pins:
        for other in pin['nets'][1:]:
            a, b = root(pin['nets'][0]), root(other)
            if a.startswith('unnamed:') and not b.startswith('unnamed:'):
                a, b = b, a
            aliases[b] = a
    for pin in pins:
        pin['nets'] = sorted({root(net) for net in pin['nets']})
    pcb_nets = {}
    for pcb_id in structure['pcbs']:
        pcb = documents[pcb_id]
        pa = attrs(pcb)
        refs = {a['id']: pa[a['id']].get('Designator') for a, _ in records(pcb, 'COMPONENT')}
        for a, b in records(pcb, 'PAD_NET'):
            key = json.loads(a['id'])
            pcb_nets[(refs.get(key[1]), key[2])] = b['padNet']
    mismatches, compared = [], 0
    for pin in pins:
        pcb_net = pcb_nets.get((pin['ref'], pin['pin']))
        named = [net for net in pin['nets'] if not net.startswith('unnamed:')]
        if pcb_net is not None and named:
            compared += 1
            if pcb_net not in named:
                mismatches.append([pin['ref'], pin['pin'], named, pcb_net])
    db.close()
    return {'source': source_name, 'sha256': digest, 'project_updated': project['updated_at']+' +08:00',
            'sheet_version': str(sheet['head']['version']), 'sheet_ticket': sheet['ticket'],
            'history_records': count, 'branch_ancestors': len(chain),
            'method': 'AES-128-GCM + gzip; main-branch replay; symbol transforms, wire NET and ground aliases; PCB PAD_NET cross-check',
            'pcb_named_pins_compared': compared, 'pcb_named_net_mismatches': mismatches,
            'pins': [pin for pin in pins if pin['ref'] != 'power']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    source, output = args.project.resolve(), args.output.resolve()
    eda_root = (Path.home()/'Documents/LCEDA-Pro').resolve()
    if output == source or output.is_relative_to(eda_root):
        parser.error('Output must be outside the LCEDA data tree')
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(prefix='wca-eda-read-') as temporary:
        copy = Path(temporary)/'project.eprj2'
        shutil.copyfile(source, copy)
        if hashlib.sha256(copy.read_bytes()).hexdigest() != before:
            raise RuntimeError('Source changed while copying')
        result = extract(copy, source.name, before)
    if hashlib.sha256(source.read_bytes()).hexdigest() != before:
        raise RuntimeError('Source changed while reading')
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
    print(f"Decoded {result['history_records']} histories, {result['sheet_ticket']=}, {len(result['pins'])} pins; source hash unchanged")


if __name__ == '__main__':
    main()
