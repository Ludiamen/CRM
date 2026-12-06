"""Заполнение шаблонов docx и xlsx (SPEC-031, FR-1163)."""
import re
import zipfile
from io import BytesIO

import xml.etree.ElementTree as ET

from defusedxml import ElementTree

PLACEHOLDER = re.compile(r"\$\{([A-Za-z0-9_]+)\}")
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
XML_NS = "http://www.w3.org/XML/1998/namespace"

ET.register_namespace("w", W[1:-1])


def _replace(text: str, values: dict) -> str:
    return PLACEHOLDER.sub(lambda match: str(values.get(match.group(1), "")), text)


def _docx_part(data: bytes, values: dict) -> bytes:
    root = ElementTree.fromstring(data)
    for paragraph in root.iter(W + "p"):
        nodes = list(paragraph.iter(W + "t"))
        text = "".join(node.text or "" for node in nodes)
        if not PLACEHOLDER.search(text):
            continue
        replaced = _replace(text, values)
        if nodes:
            nodes[0].text = replaced
            for node in nodes[1:]:
                node.text = ""
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def docx_bytes(data: bytes, values: dict) -> bytes:
    source = zipfile.ZipFile(BytesIO(data))
    output = BytesIO()
    with source, zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            content = source.read(item.filename)
            if item.filename == "word/document.xml" or re.match(r"word/(header|footer)\d*\.xml$", item.filename):
                content = _docx_part(content, values)
            target.writestr(item, content)
    return output.getvalue()


def xlsx_bytes(data: bytes, values: dict) -> bytes:
    from openpyxl import load_workbook

    workbook = load_workbook(BytesIO(data), data_only=False)
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and PLACEHOLDER.search(cell.value):
                    cell.value = _replace(cell.value, values)
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()