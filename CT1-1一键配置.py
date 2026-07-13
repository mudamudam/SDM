# -*- coding: utf-8 -*-
"""
CT1-1 一键配置
直接从Excel表格生成配置文件，不参考原始config文件

输出字段：
- type: 根据"断路器"->CB，"接触器"->KM
- name: 直接使用Excel中的数据名称
- w_caddr: 第一次出现的映射地址
- w_taddr: 第二次出现的映射地址
- r_addr, trigger_condition, active_bits, bit: 暂时空着
"""

import json
import os
import tkinter as tk
from tkinter import filedialog, messagebox
import openpyxl


BASE_DIR = r"D:\苏港\靖江\代码文件\统计分析\1\0511_STAYBLE"
OUTPUT_JSON = os.path.join(BASE_DIR, "CT1-1一键配置.json")


def select_excel_file():
    """弹窗让用户选择Excel文件"""
    root = tk.Tk()
    root.withdraw()
    file_path = filedialog.askopenfilename(
        title="选择Excel文件 - 数据库（SAS）sheet",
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
    return None


def generate_config(excel_file_path):
    """直接从Excel生成配置，不参考其他文件"""

    # 读取Excel文件
    wb = openpyxl.load_workbook(excel_file_path)
    ws = wb['数据库（SAS）']

    # 用于存储结果：按出现顺序生成key
    services = {}
    prev_name = None
    count = 0

    print(f"正在读取: {excel_file_path}")
    print("-" * 50)

    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[0]:
            break

        name = row[0]           # 数据名称
        addr_str = row[2]       # 映射地址
        if not addr_str:
            continue
        addr = int(addr_str)

        # 只处理包含"断路器"或"接触器"的行
        comp_type = determine_type(name)
        if not comp_type:
            continue

        # 生成key：CB1, CB2, KM1, KM2...
        if name != prev_name:
            # 新元器件
            if comp_type == 'CB':
                count += 1
                key = f"CB{count}"
            else:
                count += 1
                key = f"KM{count}"
            services[key] = {
                "type": comp_type,
                "name": name,  # 直接使用Excel中的名称
                "r_addr": "",  # 暂时空着
                "w_caddr": addr,  # 第一次出现
                "w_taddr": "",  # 后面更新
                "trigger_condition": {
                    "active_bits": []
                },
                "bit": ""
            }
            print(f"w_caddr {addr} -> {name} ({key})")
        else:
            # 同一元器件第二次出现
            if "w_taddr" not in services[key]:
                services[key]["w_taddr"] = addr
                print(f"w_taddr {addr} -> {name} ({key})")

        prev_name = name

    print("-" * 50)

    # 构建JSON结构
    config = {
        "config": {
            "modbus_ip": "",
            "modbus_port": "",
            "db_path": ""
        },
        "services": services
    }

    # 保存JSON
    with open(OUTPUT_JSON, 'w', encoding='utf-8') as f:
        json.dump(config, f, ensure_ascii=False, indent=2)

    print(f"\n已保存到: {OUTPUT_JSON}")
    print(f"共处理: {len(services)} 个元器件")

    return len(services)


def main():
    """主函数"""
    default_excel = os.path.join(BASE_DIR, "No.1靖江物联网平台采集表v1.1.xlsx")

    excel_file = select_excel_file()
    if not excel_file:
        excel_file = default_excel

    if not os.path.exists(excel_file):
        messagebox.showerror("错误", "文件不存在")
        return

    count = generate_config(excel_file)
    messagebox.showinfo("完成", f"已处理 {count} 个元器件\n文件: {OUTPUT_JSON}")


if __name__ == "__main__":
    main()