#!/usr/bin/env python3
"""Clean ASR interview transcripts exported as .docx.

Takes a raw export (腾讯会议/讯飞等 "文字记录" docx), and:
  1. drops the event/meta header block (文字记录/会议主题/上传时间/智能纪要)
     and per-utterance timestamps;
  2. maps raw speaker ids (说话人 1/2/3...) to roles (e.g. 访问员/受访患者);
  3. applies a per-file list of exact-string corrections (wrong terms, drug
     brand/molecule names, hospital names...), each with an expected match
     count so a stale correction fails loudly instead of silently.

Usage:
    python3 clean_transcript.py input.docx config.json output.json

Config format (JSON):
    {
      "title": "访谈记录　录音 174（2026年8月4日）",
      "note": "说话人：访问员、受访患者",
      "speakers": {"1": "访问员", "2": "受访患者", "3": "受访患者"},
      "corrections": [
        {"find": "错词", "replace": "对词", "expect": 2, "why": "说明"}
      ]
    }

Output JSON: {"title", "note", "turns": [{"role", "time", "text"}]}
(the timestamp is preserved in the JSON for traceability; the docx builder
simply doesn't render it).
"""

import json
import re
import sys
import zipfile
from xml.etree import ElementTree as ET

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
SPEAKER_RE = re.compile(r'^说话人\s*(\d+)\s+(\d{1,2}:\d{2}:\d{2})\s*$')


def extract_paragraphs(path):
    with zipfile.ZipFile(path) as z:
        xml = z.read('word/document.xml')
    root = ET.fromstring(xml)
    paras = []
    for p in root.iter(W + 'p'):
        texts = []
        for node in p.iter():
            if node.tag == W + 't' and node.text:
                texts.append(node.text)
            elif node.tag == W + 'br':
                texts.append('\n')
        paras.append(''.join(texts))
    return paras


def parse_turns(paras):
    """Split paragraphs into (speaker_id, time, text) turns.

    Handles both layouts seen in exports: the marker as its own paragraph,
    and the marker as the first soft-break line of the utterance paragraph
    ("说话人 1 00:00:05\\n正文…"). Everything before the first speaker marker
    is the export's meta header and is dropped (returned for logging).
    """
    turns, header, current = [], [], None
    for para in paras:
        lines = [l.strip() for l in para.split('\n')]
        lines = [l for l in lines if l]
        if not lines:
            continue
        m = SPEAKER_RE.match(lines[0])
        if m:
            if current and current['text']:
                turns.append(current)
            current = {'speaker': m.group(1), 'time': m.group(2),
                       'text': '\n'.join(lines[1:])}
        elif current is None:
            header.extend(lines)
        else:
            current['text'] += ('\n' if current['text'] else '') + '\n'.join(lines)
    if current and current['text']:
        turns.append(current)
    return header, turns


def apply_corrections(turns, corrections):
    applied = []
    for corr in corrections:
        find, replace = corr['find'], corr['replace']
        expect = corr.get('expect')
        count = 0
        for turn in turns:
            count += turn['text'].count(find)
            turn['text'] = turn['text'].replace(find, replace)
        if expect is not None and count != expect:
            raise SystemExit(
                f"correction {find!r} -> {replace!r}: matched {count} times, "
                f"expected {expect}")
        applied.append((find, replace, count))
    return applied


def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    in_docx, config_path, out_json = sys.argv[1:4]
    with open(config_path, encoding='utf-8') as f:
        config = json.load(f)

    header, turns = parse_turns(extract_paragraphs(in_docx))
    applied = apply_corrections(turns, config.get('corrections', []))

    speakers = config.get('speakers', {})
    unknown = sorted({t['speaker'] for t in turns} - set(speakers))
    if unknown:
        raise SystemExit(f"unmapped speaker ids: {unknown}")

    out = {
        'title': config.get('title', ''),
        'note': config.get('note', ''),
        'turns': [
            {'role': speakers[t['speaker']], 'time': t['time'], 'text': t['text']}
            for t in turns
        ],
    }
    with open(out_json, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    print(f"{in_docx}: dropped header lines: {len(header)}; "
          f"turns: {len(out['turns'])}")
    for find, replace, count in applied:
        print(f"  fixed x{count}: {find} -> {replace}")


if __name__ == '__main__':
    main()
