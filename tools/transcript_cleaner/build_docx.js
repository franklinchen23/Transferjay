#!/usr/bin/env node
// Render a cleaned-transcript JSON (from clean_transcript.py) as .docx.
// Usage: node build_docx.js cleaned.json out.docx

const fs = require('fs');
const { Document, Packer, Paragraph, TextRun, AlignmentType } = require('docx');

const [inJson, outDocx] = process.argv.slice(2);
if (!inJson || !outDocx) {
  console.error('usage: node build_docx.js cleaned.json out.docx');
  process.exit(1);
}
const data = JSON.parse(fs.readFileSync(inJson, 'utf-8'));

const FONT = { ascii: 'Microsoft YaHei', eastAsia: 'Microsoft YaHei', hAnsi: 'Microsoft YaHei' };

const children = [
  new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { after: 120 },
    children: [new TextRun({ text: data.title, bold: true, size: 32, font: FONT })],
  }),
];
if (data.note) {
  children.push(new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { after: 240 },
    children: [new TextRun({ text: data.note, size: 21, color: '666666', font: FONT })],
  }));
}
for (const turn of data.turns) {
  // multi-paragraph turns keep their internal line breaks
  const lines = turn.text.split('\n');
  const runs = [new TextRun({ text: `${turn.role}：`, bold: true, size: 21, font: FONT })];
  lines.forEach((line, i) => {
    runs.push(new TextRun({ text: line, size: 21, font: FONT, break: i > 0 ? 1 : 0 }));
  });
  children.push(new Paragraph({ spacing: { after: 160, line: 320 }, children: runs }));
}

const doc = new Document({ sections: [{ children }] });
Packer.toBuffer(doc).then((buf) => {
  fs.writeFileSync(outDocx, buf);
  console.log(`${outDocx}: ${data.turns.length} turns`);
});
