# SDM 项目上传 Git 仓库说明

> 参考仓库：`D:\苏港\泰州过船港务\代码文件\称重系统后台\weight\weight`（称重/生产作业调度平台）
> 生成日期：2026-09-30

---

## ⭐ 执行记录（2026-09-30 已完成首次上传）

| 项 | 实际值 |
|---|---|
| 远程仓库 | `https://github.com/mudamudam/SDM`（已存在，含 main、ZhenJiang_Ship_Loader 分支） |
| SDM 所在分支 | `master`（作为新分支推入，未动仓库原有内容） |
| 首次提交 | `fa782eb` SDM 原型机首版（46 个文件） |
| 已排除 | SDM_DATA.db*、日志、__pycache__、.idea、.serena、CYCLE/cycle.log*、**含真实密码的 config/redis_config.json** |
| 已上传的配置模板 | `config/redis_config.example.json`（password 留空） |
| 本地分支跟踪 | master → origin/master |

日常更新：

```powershell
git add .
git commit -m "改动描述"
git push          # 已跟踪 origin/master，直接推即可
```

> 注：仓库默认分支是 main（原有内容），查看 SDM 代码需在 GitHub 页面左上角切换到 `master` 分支。
> 如想把 master 设为默认分支：GitHub 仓库 → Settings → Branches 中切换。

---

## 一、参考仓库的关键信息

| 项目 | 值 |
|---|---|
| 远程地址 | `https://133277wfyS@github.com/mudamudam/Frontend-Backend.git` |
| 托管平台 | GitHub（账号 mudamudam） |
| 提交身份 | name=`Developer`，email=`developer@example.com` |
| 分支命名惯例 | 按日期：`0731`、`0819_v2`、`0903`、`0921`…，主分支 `master` |
| 凭据方式 | Windows 凭据管理器保存的 GitHub 登录凭据（PAT） |

---

## 二、上传前必须先做：排除敏感与运行时文件

SDM 目录下有数据库、日志和**含 Redis 密码的配置**，不能直接全部上传。
在 `D:\苏港\原型机\SDM` 下新建 `.gitignore` 文件，内容如下：

```gitignore
# 数据库与运行时数据
SDM_DATA.db
SDM_DATA.db-shm
SDM_DATA.db-wal
config/store/
config/load_*.json
config/total.json

# 日志
log/
sdm.log

# Python 运行产物
__pycache__/
*.pyc

# IDE / 工具
.idea/
.zcode/
*.bak

# 含密码的连接配置（重要！）
config/redis_config.json
```

> ⚠️ **密码安全提醒**：`config/redis_config.json` 中已填入真实 Redis 密码，
> 上传前务必确认它已被 gitignore。如需让协作者拿到配置结构，可另存一份
> `config/redis_config.example.json`（password 留空）一并上传。

---

## 三、方案 A：上传到 GitHub 新建独立仓库（推荐）

SDM 与称重系统是两个独立项目，独立仓库互不干扰、权限清晰。

**第 1 步：在 GitHub 网页上新建仓库**

1. 登录 `github.com`（账号 mudamudam）
2. 右上角 `+` → `New repository`
3. 仓库名建议：`SDM`（或 `SDM_Prototype`），**不要**勾选 README/.gitignore/License 初始化
4. 点击 `Create repository`

**第 2 步：本地初始化并推送**（PowerShell，工作目录 `D:\苏港\原型机\SDM`）

```powershell
# 1. 初始化 git 仓库
git init

# 2. 配置提交身份（与参考仓库保持一致）
git config user.name "Developer"
git config user.email "developer@example.com"

# 3. 确认 .gitignore 已建好，检查将上传的文件列表（核对没有 db/log/密码文件）
git add .
git status

# 4. 首次提交
git commit -m "SDM 原型机首版: CT1设备健康/CT2效率/CT4能耗/CYCLE循环 + Redis通信模块"

# 5. 关联远程仓库（对应参考仓库同一 GitHub 账号）
git branch -M master
git remote add origin https://133277wfyS@github.com/mudamudam/SDM.git

# 6. 推送（首次会弹出 GitHub 登录/凭据验证，与参考仓库用同一套凭据）
git push -u origin master
```

---

## 四、方案 B：传到现有 Frontend-Backend 仓库的新分支

如果要求 SDM 与称重系统放在**同一个仓库**，则用新分支承载：

```powershell
# 工作目录仍在 D:\苏港\原型机\SDM
git init
git config user.name "Developer"
git config user.email "developer@example.com"
git add .
git status                      # 核对无 db/log/密码文件
git commit -m "SDM 原型机首版"

# 复用参考仓库的远程地址
git remote add origin https://133277wfyS@github.com/mudamudam/Frontend-Backend.git

# 按参考仓库的日期命名惯例建分支（按参考仓库 fetch 后再建，避免冲突）
git fetch origin
git checkout -b 0930_SDM origin/master
git add . && git commit -m "SDM 原型机首版"   # checkout 切分支后需重新 add
git push -u origin 0930_SDM
```

> ⚠️ 方案 B 缺点：SDM 与称重系统的文件 histories 互不相干，日后互相拉取分支
> 会看到对方项目的全部文件，管理混乱。**仅在明确要求"必须同仓库"时使用。**

---

## 五、日常更新流程（首次上传成功后）

```powershell
git add .
git status                # 核对变更
git commit -m "本次改动的描述"
git push
```

---

## 五·一、分支常用操作

```powershell
# ---- 查看 ----
git branch                # 查看本地分支（* 标记当前所在分支）
git branch -a             # 查看本地 + 远程所有分支
git remote -v             # 确认当前文件夹连的是哪个远程仓库

# ---- 创建并切换到新分支（如开新版本开发） ----
git switch -c 1001_v2     # 新建分支 1001_v2 并切换过去（-c = create）
git checkout -b 1001_v2   # 旧写法，效果相同

# ---- 在分支之间切换 ----
git switch master         # 切回 master（切换后整个文件夹的文件会变成该分支的内容）
git switch 1001_v2        # 再切回开发分支

# ---- 新分支首次推送（建立远程跟踪） ----
git push -u origin 1001_v2

# ---- 分支开发完成后，合并回 master ----
git switch master         # 先切回 master
git merge 1001_v2         # 把开发分支的改动合并进来
git push                  # 推送更新
git branch -d 1001_v2     # 删除已合并的本地分支（可选）

# ---- 删除远程分支（慎用） ----
git push origin --delete 1001_v2
```

> 记忆要点：`switch` 管"去哪条分支"，`push -u origin 分支名` 管"把新分支第一次挂到远程"。
> 只有第一次推送某分支需要 `-u`，之后直接 `git push`。

---

## 六、常见问题

| 问题 | 处理 |
|---|---|
| push 要求登录 | 使用与参考仓库相同的 GitHub 账号凭据（Windows 凭据管理器已存有则自动通过） |
| `remote origin already exists` | `git remote set-url origin <新地址>` 替换 |
| 误提交了 db/密码文件 | `git rm --cached <文件>` 后重新提交推送，并尽快改密码 |
| 检查远程地址 | `git remote -v` |
| 查看分支 | `git branch -a` |

---

## 七、执行清单（按顺序勾选）

- [ ] 1. 在 `D:\苏港\原型机\SDM` 创建 `.gitignore`（第二节内容）
- [ ] 2. 复制 `config/redis_config.json` 为 `redis_config.example.json` 并清空密码字段
- [ ] 3. 选定方案 A（新仓库）或 B（同仓库新分支）
- [ ] 4. 按对应方案执行命令
- [ ] 5. `git status` / GitHub 网页复核：无 db、无日志、无密码文件
