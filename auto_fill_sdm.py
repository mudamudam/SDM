# -*- coding: utf-8 -*-
"""
SDM配置自动填写工具 v3
功能：读取xlsx → 登录 → 导航 → 逐条填表(含下拉框) → 保存并继续
"""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import pandas as pd
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.edge.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
import time
import threading
import re

class SDMAutoFill:
    def __init__(self, root):
        self.root = root
        self.root.title("SDM配置自动填写工具 v3")
        self.root.geometry("600x500")

        self.excel_file = ""
        self.driver = None
        self.is_running = False

        main = ttk.Frame(root, padding="10")
        main.pack(fill=tk.BOTH, expand=True)

        ttk.Label(main, text="1. 选择Excel文件:", font=("微软雅黑", 10, "bold")).pack(anchor=tk.W, pady=5)
        f1 = ttk.Frame(main)
        f1.pack(fill=tk.X, pady=5)
        self.file_entry = ttk.Entry(f1)
        self.file_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(f1, text="浏览...", command=self.select_file).pack(side=tk.LEFT, padx=5)

        ttk.Label(main, text="2. 网页地址:", font=("微软雅黑", 10, "bold")).pack(anchor=tk.W, pady=5)
        self.url_entry = ttk.Entry(main)
        self.url_entry.pack(fill=tk.X, pady=5)
        self.url_entry.insert(0, "http://191.166.17.20")

        # 控制按钮
        btn_frame = ttk.Frame(main)
        btn_frame.pack(pady=15)
        self.run_btn = ttk.Button(btn_frame, text="▶ 开始执行", command=self.start_task)
        self.run_btn.pack(side=tk.LEFT, padx=10)
        ttk.Button(btn_frame, text="⏹ 停止", command=self.stop).pack(side=tk.LEFT, padx=10)

        ttk.Label(main, text="执行日志:", font=("微软雅黑", 10, "bold")).pack(anchor=tk.W)
        self.log_text = tk.Text(main, height=18, width=60)
        self.log_text.pack(fill=tk.BOTH, expand=True, pady=5)
        self.status = ttk.Label(main, text="准备就绪", foreground="green")
        self.status.pack()

    def log(self, msg):
        self.log_text.insert(tk.END, msg + "\n")
        self.log_text.see(tk.END)

    def select_file(self):
        f = filedialog.askopenfilename(filetypes=[("Excel文件", "*.xlsx")])
        if f:
            self.excel_file = f
            self.file_entry.delete(0, tk.END)
            self.file_entry.insert(0, f)

    def stop(self):
        self.is_running = False
        self.log("正在停止...")

    def click_text(self, text, desc="", wait=3):
        try:
            el = WebDriverWait(self.driver, wait).until(
                EC.element_to_be_clickable((By.XPATH, f"//*[contains(text(), '{text}')]"))
            )
            self.driver.execute_script("arguments[0].scrollIntoView(true);", el)
            el.click()
            if desc: self.log(f"  ✓ {desc}")
            return True
        except:
            if desc: self.log(f"  × {desc}: 未找到")
            return False

    def fill_input(self, label_text, value, desc=""):
        """根据表单标签文本找到对应的输入框并填入"""
        try:
            el = WebDriverWait(self.driver, 5).until(
                EC.presence_of_element_located((By.XPATH,
                    f"//label[contains(text(),'{label_text}')]/following::input[1]"
                ))
            )
            el.clear()
            el.send_keys(str(value))
            if desc: self.log(f"  填{desc}: {value}")
            return True
        except:
            try:
                # 备选：用placeholder找
                el = self.driver.find_element(By.CSS_SELECTOR, f"input[placeholder='{label_text}']")
                el.clear()
                el.send_keys(str(value))
                if desc: self.log(f"  填{desc}: {value}")
                return True
            except Exception as e:
                if desc: self.log(f"  × 填{desc}失败")
                return False

    def select_dropdown(self, label_text, option_text):
        """点击下拉框(el-select)并选择指定选项"""
        try:
            # 点击下拉框触发器
            trigger = self.driver.find_element(By.XPATH,
                f"//label[contains(text(),'{label_text}')]/following::div[contains(@class,'el-select')][1]"
            )
            trigger.click()
            time.sleep(0.5)
            # 选择选项
            option = WebDriverWait(self.driver, 5).until(
                EC.element_to_be_clickable((By.XPATH, f"//span[contains(text(),'{option_text}')]"))
            )
            option.click()
            self.log(f"  ✓ 选{label_text}: {option_text}")
            return True
        except Exception as e:
            self.log(f"  × 选{label_text}失败: {str(e)}")
            return False

    def extract_sas_number(self, sas_str):
        """从SAS13000中提取数字13000"""
        nums = re.findall(r'\d+', str(sas_str))
        return nums[0] if nums else "0"

    def extract_bit(self, addr_str):
        """从3026.0中提取0（小数部分為位索引）"""
        if "." in str(addr_str):
            return str(addr_str).split(".")[1]
        return "0"

    def run_automation(self):
        try:
            url = self.url_entry.get().strip()
            if not url.startswith("http"):
                url = "http://" + url

            df = pd.read_excel(self.excel_file)
            total = len(df)

            # 启动浏览器
            self.log("启动Edge浏览器...")
            opts = Options()
            opts.add_argument("--disable-blink-features=AutomationControlled")
            self.driver = webdriver.Edge(options=opts)
            self.driver.maximize_window()

            # 登录
            self.log("--- 登录 ---")
            self.driver.get(url)
            time.sleep(3)
            self.driver.find_element(By.CSS_SELECTOR, "#app > div > form > div:nth-child(2) > div > div.el-input > input").send_keys("admin")
            self.driver.find_element(By.CSS_SELECTOR, "#app > div > form > div:nth-child(3) > div > div.el-input > input").send_keys("admin")
            self.driver.find_element(By.CSS_SELECTOR, "#app > div > form > button").click()
            time.sleep(3)
            self.log("  ✓ 登录成功")

            # 导航到配置页面（只做一次）
            self.click_text("数据采集", "导航-数据采集")
            time.sleep(1)
            self.click_text("配置管理", "导航-配置管理")
            time.sleep(2)

            # 逐条处理
            success = 0
            dialog_open = False
            for index, row in df.iterrows():
                if not self.is_running:
                    break

                self.log(f"\n--- 第 {index+1}/{total} 条 ---")

                # 关掉残留弹窗
                try:
                    self.driver.find_element(By.CSS_SELECTOR, "div.el-dialog__wrapper .el-dialog__close").click()
                    time.sleep(0.5)
                    dialog_open = False
                except:
                    pass

                if not dialog_open:
                    self.click_text("内部通信协议", "内部通信协议", wait=5)
                    time.sleep(1)
                    self.click_text("统计分析系统", "统计分析系统(SAS)", wait=5)
                    time.sleep(1)
                    try:
                        plus_btn = self.driver.find_element(By.CSS_SELECTOR, "div.attr_componet i.el-icon-plus")
                        self.driver.execute_script("arguments[0].scrollIntoView(true);", plus_btn)
                        time.sleep(0.5)
                        plus_btn.click()
                        self.log("  ✓ 点击+号")
                        dialog_open = True
                    except Exception as e:
                        self.log(f"  × 点击+号失败: {str(e)}")
                        continue
                    time.sleep(2)
                else:
                    self.log("  → 弹窗已开，直接填表")
                    time.sleep(1)

                # ===== 填表单 =====
                name_val = str(row.get("数据名称", ""))
                attr_val = str(row.get("属性名称", ""))      # 如 SAS13000
                read_addr = str(row.get("读取地址", ""))     # 如 3026.0

                # 1) 属性名称（文本输入）
                self.fill_input("属性名称", attr_val, "属性名称")

                # 2) 属性显示名称（文本输入）
                self.fill_input("属性显示名称", name_val, "属性显示名称")

                # 3) 属性类型 → 遥测数据（下拉框）
                self.select_dropdown("属性类型", "遥测数据")

                # 4) 字节序 → ABCD（下拉框）
                self.select_dropdown("字节序", "ABCD")

                # 5) 数据类型 → 无符号整数（下拉框）
                self.select_dropdown("数据类型", "无符号整数")

                # 6) 起始地址 = SAS后面的数字
                sas_num = self.extract_sas_number(attr_val)
                self.fill_input("起始地址", sas_num, "起始地址")

                # 7) 字节数 = 4
                self.fill_input("字节数", "4", "字节数")

                # 8) 位索引 = 读取地址的小数部分
                bit = self.extract_bit(read_addr)
                self.fill_input("位索引", bit, "位索引")

                # 9) 轮询时间ms = 1000
                self.fill_input("轮询时间", "1000", "轮询时间ms")

                time.sleep(0.5)

                # 点击"保存并继续"
                try:
                    # 多种方式尝试定位按钮
                    save_btn = None
                    for xpath in [
                        "//button[contains(.,'保存并继续')]",
                        "//span[contains(text(),'保存并继续')]/..",
                        "//div[contains(@class,'dialog-footer')]//button[last()]",
                        "//div[contains(@class,'el-dialog__footer')]//button[last()]"
                    ]:
                        try:
                            save_btn = self.driver.find_element(By.XPATH, xpath)
                            if save_btn:
                                break
                        except:
                            continue
                    
                    if save_btn:
                        self.driver.execute_script("arguments[0].scrollIntoView(true);", save_btn)
                        time.sleep(0.3)
                        # 用JS点击，绕过弹窗遮挡
                        self.driver.execute_script("arguments[0].click();", save_btn)
                        time.sleep(1.5)
                        self.log(f"  ✓ 保存并继续!")
                        success += 1
                    else:
                        self.log(f"  × 找不到保存并继续按钮")
                except Exception as e:
                    self.log(f"  × 保存并继续失败: {str(e)}")

            self.log(f"\n{'='*40}")
            self.log(f"完成! 成功 {success}/{total} 条")

        except Exception as e:
            self.log(f"错误: {str(e)}")
        finally:
            self.is_running = False
            self.status.config(text="执行完毕")
            self.run_btn.config(state=tk.NORMAL)

    def start_task(self):
        if not self.excel_file:
            messagebox.showwarning("警告", "请选择Excel文件!")
            return
        self.run_btn.config(state=tk.DISABLED)
        self.is_running = True
        thread = threading.Thread(target=self.run_automation)
        thread.daemon = True
        thread.start()

if __name__ == "__main__":
    root = tk.Tk()
    app = SDMAutoFill(root)
    root.mainloop()
