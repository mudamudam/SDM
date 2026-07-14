# -*- coding: utf-8 -*-
"""
CT1-1 一键配置
从PLC sheet筛选数据，生成新的数据库（SAS）Excel和配置文件

功能：
1. 从PLC sheet筛选含"接触器/断路器/制动器"的数据
2. 生成新的"数据库（SAS）"Excel（包含读取地址F列）
3. 生成CT1-1一键配置.json
"""

import json
import os
import tkinter as tk
from tkinter import filedialog, messagebox
import openpyxl


BASE_DIR = r"D:\苏港\靖江\代码文件\统计分析\1\0511_STAYBLE"


def select_excel_file():
    root = tk.Tk()
    root.withdraw()
    file_path = filedialog.askopenfilename(
        title="选择Excel文件",
        filetypes=[("Excel文件", "*.xlsx"), ("所有文件", "*.*")],
        initialdir=BASE_DIR
    )
    root.destroy()
    return file_path


def determine_type(name):
    """根据元器件名称确定类型"""
    if '断路器' in name:
        return 'CB'
    elif '接触器' in name:
        return 'KM'
    elif '制动器' in name:
        return 'KM'  # 制动器归类为KM
    return None


def parse_bit_address(bit_addr_str):
    """解析位地址，如'3001.0' -> r_addr=3001, bit=1"""
    if not bit_addr_str:
        return None, None
    try:
        bit_addr = str(bit_addr_str)
        if '.' in bit_addr:
            parts = bit_addr.split('.')
            r_addr = int(parts[0])
            bit = int(parts[1]) if len(parts) > 1 else 0
        else:
            r_addr = int(bit_addr)
            bit = 0
        return r_addr, bit
    except:
        return None, None


def load_plc_data(excel_file):
    """从PLC sheet加载数据，筛选包含接触器/断路器/制动器的"""
    wb = openpyxl.load_workbook(excel_file, data_only=True)
    ws = wb['PLC']

    plc_data = {}  # key: 显示名称, value: (r_addr, bit, 位地址字符串)

    for row in ws.iter_rows(min_row=9, values_only=True):
        bit_addr = row[8]  # I列：位地址
        display_name = row[9]  # J列：显示名称

        if not display_name or not bit_addr:
            continue

        display_name = str(display_name).strip()

        # 筛选包含接触器/断路器/制动器的
        if '接触器' in display_name or '断路器' in display_name or '制动器' in display_name:
            r_addr, bit = parse_bit_address(bit_addr)
            if r_addr is not None:
                plc_data[display_name] = (r_addr, bit, bit_addr)

    print(f"从PLC筛选了 {len(plc_data)} 条含接触器/断路器/制动器的数据")
    return plc_data


def generate_config(excel_file_path):
    """从PLC数据生成新的Excel和JSON配置"""

    # 加载PLC数据
    plc_data = load_plc_data(excel_file_path)

    # 创建新Excel
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "数据库（SAS）"

    # 表头
    headers = ["数据名称", "属性名称", "映射地址", "备注"]
    for i, h in enumerate(headers, start=1):
        ws.cell(1, i, h)

    # F列（读取地址）
    ws.cell(1, 6, "读取地址")

    row_num = 2
    attr_start = 13000  # 起始属性名

    # 对PLC数据排序（按显示名称）
    sorted_names = sorted(plc_data.keys())

    attr_num = attr_start

    for display_name in sorted_names:
        r_addr, bit, bit_addr_str = plc_data[display_name]

        # 生成两个名称：xxx计数 和 xxx计时
        count_name = f"{display_name}计数"
        timer_name = f"{display_name}计时"

        # 写入第一行（计数）
        ws.cell(row_num, 1, count_name)
        ws.cell(row_num, 2, f"SAS{attr_num}")
        ws.cell(row_num, 3, attr_num)
        ws.cell(row_num, 6, bit_addr_str)
        row_num += 1

        attr_num += 4

        # 写入第二行（计时）
        ws.cell(row_num, 1, timer_name)
        ws.cell(row_num, 2, f"SAS{attr_num}")
        ws.cell(row_num, 3, attr_num)
        ws.cell(row_num, 6, bit_addr_str)
        row_num += 1

        attr_num += 4

    # 添加分析类数据
    analysis_data = [
        ("非工作通电时间", "SAS14000", 14000),
        ("工作通电时间", "SAS14004", 14004),
        ("起升1运行时间", "SAS14008", 14008),
        ("起升2运行时间", "SAS14012", 14012),
        ("变幅运行时间", "SAS14016", 14016),
        ("旋转运行时间", "SAS14020", 14020),
        ("行走运行时间", "SAS14024", 14024),
        ("作业台时", "SAS14028", 14028),
        ("单位时间稼动率", "SAS14032", 14032),
        ("单位性能稼动率", "SAS14036", 14036),
        ("总时间稼动率", "SAS14040", 14040),
        ("总性能稼动率", "SAS14044", 14044),
        ("单吨能耗", "SAS14048", 14048),
        ("台时产量", "SAS14052", 14052),
        ("累计作业量", "SAS14300", 14300),
    ]

    for name, attr, addr in analysis_data:
        ws.cell(row_num, 1, name)
        ws.cell(row_num, 2, attr)
        ws.cell(row_num, 3, addr)
        row_num += 1

    # 记录计时计数和分析类的起始和结束行
    timer_count_start = 2
    timer_count_end = row_num - len(analysis_data) - 1
    analysis_start = timer_count_end + 1
    analysis_end = row_num - 1

    # 添加DE列合并和分类标注
    timer_count_range = f"{attr_start}-{attr_num - 4}"
    analysis_range = "14000-14300"

    # 合并DE列: 计时计数
    ws.merge_cells(f'D{timer_count_start}:E{timer_count_end}')
    ws.cell(timer_count_start, 4, f"计时计数（{timer_count_range}）")

    # 合并DE列: 分析类
    ws.merge_cells(f'D{analysis_start}:E{analysis_end}')
    ws.cell(analysis_start, 4, f"分析类（{analysis_range}）")

    # 保存新Excel
    excel_output = excel_file_path.replace('.xlsx', '_SAS_out.xlsx')
    try:
        wb.save(excel_output)
    except:
        # 如果文件被占用，尝试删除后重新保存
        try:
            os.remove(excel_output)
            wb.save(excel_output)
        except:
            # 用另一个名字保存
            excel_output = excel_file_path.replace('.xlsx', '_SAS_new.xlsx')
            wb.save(excel_output)

    print(f"\n已生成新Excel: {excel_output}")

    # JSON输出路径：跟输入Excel同目录
    json_output = os.path.join(os.path.dirname(excel_file_path), "CT1-1一键配置.json")

    # 构建JSON配置
    services = {}
    cb_count = 0
    km_count = 0

    attr_num = attr_start

    for display_name in sorted_names:
        r_addr, bit, _ = plc_data[display_name]
        comp_type = determine_type(display_name)

        w_caddr = attr_num
        attr_num += 4
        w_taddr = attr_num
        attr_num += 4

        if comp_type == 'CB':
            cb_count += 1
            key = f"CB{cb_count}"
        else:
            km_count += 1
            key = f"KM{km_count}"

        services[key] = {
            "type": comp_type,
            "name": display_name,
            "r_addr": r_addr,
            "w_caddr": w_caddr,
            "w_taddr": w_taddr,
            "trigger_condition": {"active_bits": [bit]},
            "bit": bit
        }

    # 构建JSON
    config = {
        "config": {
            "modbus_ip": "10.20.164.15",
            "modbus_port": 502,
            "db_path": "SDM_DATA.db"
        },
        "services": services
    }

    with open(json_output, 'w', encoding='utf-8') as f:
        json.dump(config, f, ensure_ascii=False, indent=2)

    print(f"已保存配置: {json_output}")
    print(f"共处理: {len(services)} 个元器件")

    return len(services)


def main():
    excel_file = select_excel_file()
    if not excel_file:
        messagebox.showinfo("提示", "未选择文件")
        return

    count = generate_config(excel_file)
    messagebox.showinfo("完成", f"已处理 {count} 个元器件")


if __name__ == "__main__":
    main()