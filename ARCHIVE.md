# 归档说明（ARCHIVE）

## 声明

本项目基于开源项目 [AkanthaWang/PPT-auto-Crorrector](https://github.com/AkanthaWang/PPT-auto-Crorrector) 二次开发。**仅作本课题组自用归档备份，非官方分发版本**，不代表上游作者立场。上游沿用其原有 LICENSE（见 `LICENSE`）；本归档在其之上新增的脚本、文档与修改以相同许可共享。如上游作者或任何第三方对此有异议，可随时联系下架。

本仓库是 `PPT-auto-Crorrector` 项目的**核心文件归档备份**，用于记录"会议 PPT 照片屏自动定位矫正 + 按内容分场合 PDF"的完整流程，不含原始照片与任何图像产出。

## 来源

- 上游开源项目：<https://github.com/AkanthaWang/PPT-auto-Crorrector>
- 本归档在其基础上二次开发，适配固定/多变机位的会场大屏，并增加了"按幻灯片内容分场"（而非按时间点）的合 PDF 逻辑。

## 本归档包含（核心文件）

| 类别 | 文件 | 作用 |
|---|---|---|
| 自动识别 | `ppt_auto_corrector.py` | 屏幕自动定位 + 透视矫正（亮度优先级联，机位无关） |
| 分场合 PDF | `split_by_content.py` | 按相邻照片最大自然空档分发言人，输出 `by_topic/*.pdf` |
| 手动矫正 | `apply_manual.py` | 读取手动四角坐标重做透视矫正 |
| 手动拉框工具 | `make_correction.py` + `image_to_pdf.py` | 生成自包含网页 `correction/correction.html` 供拖四角 |
| 议程/主题 | `agenda.md` | 纯"发言人 → 主题"映射（已抹去时间，仅作命名参考） |
| 流程文档 | `SOP_照片屏识别矫正合PDF.md` | 七步标准操作流程 |
| 知识库 | `ima知识库_PPT照片屏识别矫正.md` | 可导入腾讯 ima 的知识库文档 |
| 配置 | `requirements.txt` / `.gitignore` / `LICENSE` | 依赖与许可 |
| 矫正坐标 | `correction/manual_boxes.json` | 手动矫正四角坐标（示例批次） |
| 矫正 UI | `correction/correction.html` | 手动拉框网页工具（自包含） |

## 明确排除（不入库）

- `input_dir/`（75 张原始照片）
- `corrected_ppt/`（75 张矫正图产出）
- `by_topic/`（最终 PDF + 核对拼图）
- `sam_vit_h_4b8939.pth`（2.4GB SAM ViT-H 模型权重，`.gitignore` 已忽略 `*.pth`）

> 模型权重需自行从 Segment-Anything 官方下载后放置到运行目录；识别脚本 `ppt_auto_corrector.py` 第 14 行 `SAM_CHECKPOINT` 指向该文件。

## 运行环境

- conda 环境 `cv_tools`（Python 3.10）：`torch`(CUDA) + `opencv-python` + `segment_anything` + `natsort`
- 数据流程：`input_dir/`（原图）→ `corrected_ppt/`（矫正图）→ `by_topic/`（最终 PDF）
- 完整操作步骤见 `SOP_照片屏识别矫正合PDF.md`

## 关键约定（踩坑固化）

- 按幻灯片**内容/发言人标识**分场，`agenda.md` 仅作主题命名，不作为时间切分依据；
- 默认**不去重**、**不删原图/产出**（自动去重曾误删真页）；
- `cv2.imwrite` 在含中文路径下会**静默失败**，写盘统一用 PIL 保存；
- 凡写盘都要核对磁盘 mtime/大小，不轻信"脚本打印成功"。
