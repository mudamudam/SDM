# -*- coding: utf-8 -*-
import sys
sys.stdout.reconfigure(encoding='utf-8')

import openpyxl
import zipfile

# 读取xlsx内部XML
with zipfile.ZipFile('No.1靖江物联网平台采集表v1.1_SAS_out.xlsx', 'r') as z:
    sheet_xml = z.read('xl/worksheets/sheet1.xml').decode('utf-8')

    # 查找包含"计时"和"分析"的行
    import re
    # 找D2单元格
    match = re.search(r'<c r="D2"[^>]*><is><t>([^<]+)</t></is></c>', sheet_xml)
    if match:
        print(f'D2: {match.group(1)}')

    # 找D108单元格
    match = re.search(r'<c r="D108"[^>]*><is><t>([^<]+)</t></is></c>', sheet_xml)
    if match:
        print(f'D108: {match.group(1)}')