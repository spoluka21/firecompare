"""
MODE 3 — DOCX EXPORTER

Експортує Mode3Memo у формат DOCX через Node.js docx-js.

Архітектура:
1. Python формує JSON з даними меморандуму
2. Зберігає у тимчасовий файл
3. Викликає Node.js скрипт, який читає JSON і генерує DOCX через docx-js
"""
import json
import subprocess
import tempfile
from pathlib import Path

from engine.mode3_memo import Mode3Memo


# JavaScript-скрипт, що приймає JSON і генерує DOCX
DOCX_GENERATOR_JS = r"""
const fs = require('fs');
const path = require('path');
const {
    Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell,
    HeadingLevel, AlignmentType, BorderStyle, WidthType, ShadingType,
    LevelFormat, PageOrientation,
} = require('docx');

const memoJsonPath = process.argv[2];
const outputDocxPath = process.argv[3];

const memo = JSON.parse(fs.readFileSync(memoJsonPath, 'utf-8'));

// ── Стилі ──
const documentStyles = {
    default: {
        document: { run: { font: "Arial", size: 22 } }  // 11pt
    },
    paragraphStyles: [
        { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
          run: { size: 32, bold: true, font: "Arial", color: "2E75B6" },
          paragraph: { spacing: { before: 240, after: 120 }, outlineLevel: 0 } },
        { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
          run: { size: 26, bold: true, font: "Arial", color: "1F4E79" },
          paragraph: { spacing: { before: 200, after: 100 }, outlineLevel: 1 } },
    ]
};

const numbering = {
    config: [
        { reference: "bullets",
          levels: [{ level: 0, format: LevelFormat.BULLET, text: "•",
            alignment: AlignmentType.LEFT,
            style: { paragraph: { indent: { left: 720, hanging: 360 } } } }] }
    ]
};

// ── Допоміжні функції ──
function makePara(text, opts = {}) {
    return new Paragraph({
        children: [new TextRun({ text: text, ...opts })],
        spacing: { after: 120 },
        ...opts.alignment ? { alignment: opts.alignment } : {},
    });
}

function makeBullet(text) {
    return new Paragraph({
        numbering: { reference: "bullets", level: 0 },
        children: [new TextRun({ text: text })],
    });
}

function makeTable(rows) {
    if (!rows || rows.length === 0) return null;
    const colCount = rows[0].length;
    const tableWidth = 9360;
    const colWidth = Math.floor(tableWidth / colCount);
    const columnWidths = Array(colCount).fill(colWidth);
    
    const border = { style: BorderStyle.SINGLE, size: 1, color: "CCCCCC" };
    const borders = { top: border, bottom: border, left: border, right: border };
    
    const tableRows = rows.map((row, rowIdx) => {
        const isHeader = rowIdx === 0;
        return new TableRow({
            children: row.map(cellText => {
                return new TableCell({
                    borders,
                    width: { size: colWidth, type: WidthType.DXA },
                    shading: isHeader 
                        ? { fill: "D5E8F0", type: ShadingType.CLEAR }
                        : undefined,
                    margins: { top: 80, bottom: 80, left: 120, right: 120 },
                    children: [
                        new Paragraph({
                            children: [new TextRun({
                                text: String(cellText),
                                bold: isHeader,
                                size: 20,
                            })]
                        })
                    ]
                });
            })
        });
    });
    
    return new Table({
        width: { size: tableWidth, type: WidthType.DXA },
        columnWidths,
        rows: tableRows,
    });
}

function renderSection(section) {
    const children = [];
    children.push(new Paragraph({
        heading: HeadingLevel.HEADING_2,
        children: [new TextRun({ text: section.title })],
    }));
    
    for (const para of (section.content || [])) {
        children.push(makePara(para));
    }
    
    if (section.table_data && section.table_data.length > 0) {
        const tbl = makeTable(section.table_data);
        if (tbl) {
            children.push(tbl);
            children.push(makePara("", { size: 8 }));  // spacing
        }
    }
    
    for (const bullet of (section.bullet_points || [])) {
        children.push(makeBullet(bullet));
    }
    
    return children;
}

// ── Будуємо документ ──
const docChildren = [];

// Титул
docChildren.push(new Paragraph({
    heading: HeadingLevel.HEADING_1,
    alignment: AlignmentType.CENTER,
    children: [new TextRun({ text: memo.title })],
}));

docChildren.push(new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { after: 360 },
    children: [new TextRun({ text: memo.subtitle, italics: true, size: 20 })],
}));

// Розділи
const sections = [
    memo.section_1_profile,
    memo.section_2_compliance,
    memo.section_3_technical,
    memo.section_4_economics,
    memo.section_5_position,
    memo.section_6_strengths_weaknesses,
    memo.section_7_summary,
];

for (const sec of sections) {
    docChildren.push(...renderSection(sec));
}

// ── Зберегти ──
const doc = new Document({
    styles: documentStyles,
    numbering: numbering,
    sections: [{
        properties: {
            page: {
                size: { width: 12240, height: 15840 },
                margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 },
            }
        },
        children: docChildren,
    }]
});

Packer.toBuffer(doc).then(buffer => {
    fs.writeFileSync(outputDocxPath, buffer);
    console.log("DOCX created: " + outputDocxPath);
}).catch(err => {
    console.error("Error: " + err.message);
    process.exit(1);
});
"""


def export_memo_to_docx(memo: Mode3Memo, output_path: str) -> str:
    """
    Експортує меморандум у DOCX.
    Повертає шлях до створеного файлу.
    """
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    
    with tempfile.TemporaryDirectory() as tmpdir:
        # 1. Зберігаємо JSON
        json_path = Path(tmpdir) / "memo.json"
        json_path.write_text(memo.model_dump_json(indent=2), encoding="utf-8")
        
        # 2. Зберігаємо JS скрипт
        js_path = Path(tmpdir) / "generate.js"
        js_path.write_text(DOCX_GENERATOR_JS, encoding="utf-8")
        
        # 3. Запускаємо
        result = subprocess.run(
            ["node", str(js_path), str(json_path), str(output)],
            capture_output=True,
            text=True,
        )
        
        if result.returncode != 0:
            raise RuntimeError(
                f"DOCX generation failed:\nstdout: {result.stdout}\nstderr: {result.stderr}"
            )
    
    return str(output)
