# PPT 照片屏识别 · 矫正 · 合 PDF 标准作业流程（SOP）

> 适用项目：PPT-auto-Crorrector（本地照片屏识别、透视矫正、按发言人/主题排序、合 PDF 归档）
> 整理日期：2026-08-17
> 用途：每次执行时对照本流程，保证步骤一致、不漏页、不错分场。

---

## 0. 一句话总览

```
会议屏幕照片 (input_dir)
   → 自动/手动识别 PPT 四角
   → 透视矫正为标准幻灯片 (corrected_ppt)
   → 按发言人内容分场、按拍摄时间排序
   → 拼成以「发言人_会议主题」命名的 PDF (by_topic)
```

---

## 1. 项目目录与角色

| 路径 | 角色 | 说明 |
|------|------|------|
| `input_dir/` | **输入** | 原始会议屏幕照片，命名 `IMG_YYYYMMDD_HHMMSS.jpg` |
| `correction/` | 手动矫正工具 | `correction.html`（浏览器打开，拉四角导出 JSON） |
| `correction/manual_boxes.json` | 手动四角坐标 | 覆盖自动识别，逐张指定四角 |
| `corrected_ppt/` | **输出（矫正图）** | 透视矫正后 `corrected_原文件名.jpg`（3840×2160，无损） |
| `select_boxes.json` | 自动识别结果 | 自动四角定位，被 manual 覆盖后回写 |
| `by_topic/` | **最终产物** | `发言人_会议主题.pdf` + 同名 `_contact.jpg` 核对拼图 |
| `ppt_auto_corrector.py` | 自动识别主程序 | SAM 四角检测 + 透视矫正 |
| `apply_manual.py` | 应用手动坐标 | 读 manual_boxes.json 重矫正、覆盖 corrected_ppt |
| `split_by_content.py` | 分场合 PDF | 按幻灯片内容分场、按时间排序生成 PDF |
| `agenda.md` | 主题命名参考 | **仅** 发言人→主题映射，不含时间 |

> ⚠️ **运行环境**：本项目脚本必须用 `cv_tools` conda 环境运行（`D:/Anaconda3/envs/cv_tools/python.exe`），base 环境缺少 `cv2`。下文命令中的 `python` 均指该环境解释器。

---

## 2. 标准流程（七步）

### 步骤 1 · 将待识别的 PPT 图片放入 input 文件夹

- 把原始照片放进 **`input_dir/`**。
- 命名保持相机/手机的时间戳格式：`IMG_YYYYMMDD_HHMMSS.jpg`（后续排序与时间识别都靠它，不要改文件名）。
- 不要手动删除或改动 `corrected_ppt/`，重跑会自动覆盖。

### 步骤 2 · 启动 Python 工具进行识别（四角定位）

- **自动识别（SAM）**：
  ```bash
  D:/Anaconda3/envs/cv_tools/python.exe ppt_auto_corrector.py
  ```
  结果：四角写 `select_boxes.json`，矫正图写 `corrected_ppt/corrected_*.jpg`。
- **识别不准的帧**（亮房屏墙、复杂背景、框过大/歪）直接走步骤 5 手动矫正，不必依赖自动结果。

### 步骤 3 · 识别后的文件输出到 output 文件夹

- 自动识别产物在 **`corrected_ppt/`**，每张 `corrected_原文件名.jpg`，全分辨率 3840×2160、无损 JPEG。
- 这就是「outputs」对应物（见步骤 4）。

### 步骤 4 · 输入/输出文件夹命名对应（input ↔ output）

- 约定：**输入 `input_dir` ↔ 输出 `corrected_ppt`** 一一对应（即 inputs / outputs 概念）。
- 若想把文件夹统一改名（如 `inputs` / `outputs`），必须同步修改三处路径常量，保持一致，否则脚本找不到文件：
  - `ppt_auto_corrector.py`：`INPUT_DIR` / `OUTPUT_DIR`
  - `apply_manual.py`：`INPUT` / `OUTPUT`
  - `split_by_content.py`：`CORR`
- 推荐：保留现有命名，仅在文档/沟通中用「输入/输出」表述对应即可。

### 步骤 5 · 第一轮反馈：带连续编号，定位需手动矫正的帧

**目的**：让用户用「第几张」而不是记文件名，快速指出哪些帧需要手动拉四角。

**反馈物（二选一或都看）**：
1. `by_topic/发言人_会议主题_contact.jpg` 拼图——已标页码 `#1..#N`（顺序=时间序），一眼看哪张裁歪。
2. 运行下方命令打印「编号 ↔ 文件名 ↔ 时间 ↔ 发言人」清单：

```bash
D:/Anaconda3/envs/cv_tools/python.exe - <<'PY'
import os, re
CORR="corrected_ppt"
def parse_t(fn):
    m=re.search(r"IMG_(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})\.jpg$",fn)
    H,MI,S=map(int,m.groups()[3:]); return H*60+MI+S/60.0
files=sorted([f for f in os.listdir(CORR) if f.startswith("corrected_")],key=parse_t)
for i,f in enumerate(files,1):
    t=parse_t(f); h=int(t//60); mm=int(t%60); s=int(round((t%1)*60))
    print(f"#{i:02d}  {f[9:17]}  {h:02d}:{mm:02d}:{s:02d}  {f}")
PY
```

**手动矫正操作**：
1. 浏览器打开 `correction/correction.html`（双击即可，无需起服务）。
2. 把需矫正的原图（在 `input_dir/`）拖入，逐张把四个角**紧贴幻灯片内容边缘**重拉。
3. 点「导出」，复制文本框里的 JSON，发回。
4. 我写入 `correction/manual_boxes.json`，跑 `apply_manual.py` 重矫正并覆盖对应帧。

> 坐标格式：`{"IMG_xxx.jpg": [[x,y],[x,y],[x,y],[x,y]]}`（全分辨率四角，TL,TR,BR,BL 顺序不限，脚本会自动排序）。

### 步骤 6 · 确保所有 PPT 均符合矩形框裁剪适配

- 逐帧检查四角：应在图内（允许轻微负值表示贴边出框）、长宽比合理（屏幕通常 16:9，ar≈1.78；老屏可能 4:3）、面积足够大（不要收进墙面/黑边）。
- **框过大**（收进墙面、丢失幻灯片边缘）→ 在步骤 5 手动收紧。
- **框过小/歪斜** → 同上。
- 校验方式：看 `contact` 拼图逐张核对，或逐张打开 `corrected_ppt/corrected_*.jpg`。

### 步骤 7 · PDF 拼接（日期、名字、时间排序、会议名称对应）

```bash
D:/Anaconda3/envs/cv_tools/python.exe split_by_content.py
```
- 产物：`by_topic/发言人_会议主题.pdf` + 同名 `_contact.jpg` 核对拼图。
- **命名规则**：`发言人_会议主题.pdf`（例：`马红军_矿山行业润滑工程实践与智能监测.pdf`）。
- **排序**：按文件名时间戳 `HHMMSS` 升序 = 会议真实时间顺序。
- **日期**：来自文件名 `YYYYMMDD`。
- **分场**：按幻灯片内容（发言人边栏姓名/单位）划分，**不以议程时间硬切**；相邻照片最大自然拍照空档作辅助边界。
- **去重**：默认**关闭**（本项目照片不存在同页连拍，自动去重会误删真页），全部保留。

---

## 3. 成果校验（每次交付前必做）

- 两个 PDF 均逐页 `FFD8..FFD9` 解码 + `xref` 偏移校验：
  - **VALID 标准**：解码页数 = 预期页数、坏页 = 0、xref 偏移错 = 0。
- `corrected_ppt/` 每帧应 3840×2160 且可解码。
- 用 `contact` 拼图核对：有没有缺页、有没有错分场（甲的内容进乙的 PDF）。

---

## 4. 已固化的关键约定（踩坑沉淀，勿回退）

1. **分场按幻灯片内容，不按时间硬切**——照片上的发言人姓名/单位才是归属依据；议程时间槽会误判（如把马红军开场误归他人）。
2. **默认不去重**——用户确认本批无同页连拍，保留视觉相似的相邻页，绝不为「看着像」而删。
3. **`agenda.md` 只作主题命名参考**，不含时间信息。
4. **原图（`input_dir`）与矫正图（`corrected_ppt`）都不删**，中间产物可随时重跑。
5. **手动矫正反馈机制**：用连续编号（`#1..#N`）+ contact 拼图，让用户指「第几张」而非记文件名。
6. 运行环境固定为 `cv_tools` conda（base 无 cv2）。

---

## 5. 常用命令速查

```bash
# 自动识别 + 矫正
D:/Anaconda3/envs/cv_tools/python.exe ppt_auto_corrector.py

# 应用手动四角（覆盖对应帧）
D:/Anaconda3/envs/cv_tools/python.exe apply_manual.py

# 按内容分场 + 排序 + 合 PDF（生成 contact 拼图）
D:/Anaconda3/envs/cv_tools/python.exe split_by_content.py

# 打印「编号↔文件↔时间」清单（定位需手动矫正的帧）
# 见步骤 5 的命令片段
```

---

## 6. 典型一次完整执行顺序

```
1) 照片入 input_dir/
2) python ppt_auto_corrector.py          # 自动识别
3) 看 contact 拼图 / 编号清单，标出框不准的帧
4) correction.html 手动拉框 → 发回 JSON
5) 写 manual_boxes.json → python apply_manual.py   # 重矫正
6) python split_by_content.py            # 分场合 PDF
7) 校验 PDF（解码 + xref）+ 看 contact 拼图确认无缺页/错分
8) 交付 by_topic/ 下的 PDF
```
