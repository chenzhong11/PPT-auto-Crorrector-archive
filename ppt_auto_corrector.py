import cv2
import numpy as np
import math
import torch
from segment_anything import sam_model_registry, SamAutomaticMaskGenerator
import os
import glob
from natsort import natsorted  # 用于自然排序（可选）

# ================== 配置参数 ==================
INPUT_DIR = "input_dir"           # 原始图片文件夹
OUTPUT_DIR = "corrected_ppt"         # 输出文件夹

SAM_CHECKPOINT = "sam_vit_h_4b8939.pth"
MODEL_TYPE = "vit_h"
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"

# 输出图像尺寸 如16：9
TARGET_WIDTH = 1920*2
TARGET_HEIGHT = 1080*2

# 排序方式：'size_asc'（小到大）, 'size_desc'（大到小）, 'name'（文件名自然排序）
# 注意：原项目的 size_desc 是按“文件体积”排，跟PPT顺序无关；时间序列用 'name'
SORT_BY = "name"

# ===== 适配 6GB 显存 + 提升选屏准确率的新增参数 =====
DETECT_LONG = 1200      # SAM 检测用的下采样长边（原图 4000+ 直接跑会 OOM）
SAM_POINTS = 16         # 自动掩码点阵密度（32 太重，16 足够框住大屏）


# ================== 工具函数 ==================
def sort_points(pts):
    """将四个点排序为：左上、右上、右下、左下"""
    pts = pts.astype(np.float32)
    s = pts.sum(axis=1)
    diff = np.diff(pts, axis=1)

    rect = np.zeros((4, 2), dtype=np.float32)
    rect[0] = pts[np.argmin(s)]      # 左上：x+y 最小
    rect[2] = pts[np.argmax(s)]      # 右下：x+y 最大
    rect[1] = pts[np.argmin(diff)]   # 右上：x-y 最小
    rect[3] = pts[np.argmax(diff)]   # 左下：x-y 最大

    return rect

def find_screen_bright(v, img_mean, img_area, det_w, det_h, preferred_ratio):
    """亮度优先找屏幕：屏幕是暗化会场里最亮的“发光面板”，暗座椅被天然排除。

    多阈值搜索：暗底幻灯片（屏比墙略亮）需低阈值才能整片显出；
    亮底但有亮物干扰（如屏上方灯/窗）需高阈值才能把屏与干扰物分开。
    在各阈值下收集“近似 16:9 的大亮区”，统一按“面积主导 + 宽高比”打分取最优，
    从而一套参数同时应对明/暗底与干扰，且与机位无关。

    v            : HSV 的 V 通道（float32, HxW），取值 0-255
    img_mean     : 全图平均亮度
    img_area     : 检测图总面积（det_w*det_h）
    det_w,det_h  : 检测图宽高
    preferred_ratio : 期望宽高比（16/9）

    返回检测图坐标系下的 4 角 np.array (4,2,float32)，找不到返回 None。
    """
    v_u8 = np.clip(v, 0, 255).astype(np.uint8)
    k = max(7, int(min(det_w, det_h) * 0.015))
    k = k + 1 if k % 2 == 0 else k
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
    # 阈值从低到高扫描：低阈值抓暗底屏，高阈值把屏从干扰亮物中分离
    thr_list = [img_mean + d for d in (8, 16, 24, 32, 40, 50, 60)]
    thr_list = [max(t, 55.0) for t in thr_list]
    cands = []
    for thr in thr_list:
        _, bin_img = cv2.threshold(v_u8, thr, 255, cv2.THRESH_BINARY)
        bin_img = cv2.morphologyEx(bin_img, cv2.MORPH_CLOSE, kernel)
        bin_img = cv2.morphologyEx(bin_img, cv2.MORPH_OPEN, kernel)
        cnts, _ = cv2.findContours(bin_img, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in cnts:
            a = cv2.contourArea(c)
            if a < 0.05 * img_area:
                continue
            rect0 = cv2.minAreaRect(c)
            bw, bh = rect0[1]
            if min(bw, bh) <= 0:
                continue
            ar = max(bw, bh) / min(bw, bh)         # 长边 / 短边
            if ar < 1.3 or ar > 2.8:               # 屏幕是横向 16:9 ≈ 1.78
                continue
            box = cv2.boxPoints(rect0)
            # 用掩码验证“内部确实够亮”，排除被亮衣服/亮墙串起来的伪亮块
            mask = np.zeros(v.shape, dtype=np.uint8)
            cv2.fillPoly(mask, [np.int32(box)], 255)
            inner_v = float(v[mask > 0].mean())
            if inner_v < thr - 15:
                continue
            # 屏幕 = “最大的、近似 16:9 的亮区”，面积必须真正主导、不能过早饱和：
            # size_s 上限提到 25% 面积（一般屏占 30–45%，必拿满分；小亮斑/计时器占 5–14% 拿不到），
            # 这样大屏不会被“面积小但恰好贴近 16:9”的伪亮块反超（#75 那种左下角小亮物）。
            # aspect 惩罚放宽到 std=0.9：高阈值下孤立的屏（ar≈2.0）比被亮物合并的宽块（ar≈2.2）更贴 16:9，
            # 从而胜出（#41 那种屏上方有亮物干扰的情况）。
            aspect_s = math.exp(-((ar - preferred_ratio) / 0.9) ** 2)
            size_s = min(1.0, a / (0.25 * img_area))
            bright_s = float(np.clip((inner_v - img_mean) / 120.0 + 0.5, 0, 1))
            cands.append((size_s * aspect_s * (0.5 + 0.5 * bright_s), box))

    if not cands:
        return None
    cands.sort(key=lambda x: x[0], reverse=True)
    return cands[0][1].astype(np.float32)

def refine_box_to_edges(gray, box, band=100, max_shift=120):
    """把四边形 4 条边吸附到“屏内亮、屏外暗”的亮度跌落处（屏幕硬边框），
    从而向外扩到真实屏框，而不会像 Canny 那样被屏内文字/图表边缘骗进去（把框缩进屏内）。
    gray: 全分辨率灰度图；box: (4,2) float，顺序 TL,TR,BR,BL（sort_points 输出）。
    band/max_shift 给足向外扩张空间（屏常有暗边框/未填满，框会落在屏内），无亮度跌落则不动。
    """
    box = box.astype(np.float32).copy()
    H, Wd = gray.shape
    cen = box.mean(axis=0)
    for _ in range(2):
        newbox = box.copy()
        for (i, j) in [(0, 1), (1, 2), (2, 3), (3, 0)]:   # 上/右/下/左 四条边
            p1, p2 = box[i], box[j]
            d = p2 - p1
            length = float(np.linalg.norm(d))
            if length < 2:
                continue
            dirn = d / length
            n = np.array([-dirn[1], dirn[0]], dtype=np.float32)
            mid = (p1 + p2) / 2.0
            if np.dot(mid - cen, n) < 0:      # 让法线指向框外
                n = -n
            best_off, best_val = 0.0, -1e9
            Ns = max(5, int(length / 8))
            for off in range(-12, band + 1):   # 允许少量内收修正，主方向向外扩到屏框
                total = 0.0
                for t in range(Ns + 1):
                    base = p1 + dirn * (length * t / Ns) + n * off   # 当前候选边上的点
                    xi, yi = int(round(base[0] - n[0] * 6)), int(round(base[1] - n[1] * 6))  # 屏内 6px
                    xo, yo = int(round(base[0] + n[0] * 6)), int(round(base[1] + n[1] * 6))  # 屏外 6px
                    vin = int(gray[yi, xi]) if (0 <= xi < Wd and 0 <= yi < H) else 0
                    vout = int(gray[yo, xo]) if (0 <= xo < Wd and 0 <= yo < H) else 0
                    total += (vin - vout)     # 屏内亮 - 屏外暗，在屏幕边框处最大（转 int 防 uint8 下溢）
                if total > best_val:
                    best_val = total
                    best_off = float(off)
            if best_off > max_shift:
                best_off = max_shift
            elif best_off < -max_shift:
                best_off = -max_shift
            newbox[i] += n * best_off
            newbox[j] += n * best_off
        box = newbox
    return box


def find_screen_edges(gray, det_w, det_h, img_area, preferred_ratio):
    """边缘矩形检测：找图中最大的、近似 16:9 的四边形（屏幕硬边框）。
    对暗底幻灯片尤其有效——屏内文字少、边框矩形最突出；不依赖邻居、与机位无关。
    返回检测图坐标 (4,2) float32，找不到返回 None。"""
    g = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(g, 25, 110)
    k = max(5, int(min(det_w, det_h) * 0.012))
    k = k + 1 if k % 2 == 0 else k
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
    edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)
    cnts, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cands = []
    for c in cnts:
        a = cv2.contourArea(c)
        if a < 0.05 * img_area:
            continue
        peri = cv2.arcLength(c, True)
        approx = cv2.approxPolyDP(c, 0.02 * peri, True)
        if len(approx) == 4:
            pts = approx.reshape(-1, 2).astype(np.float32)
            xs, ys = pts[:, 0], pts[:, 1]
            w, h = max(xs) - min(xs), max(ys) - min(ys)
            if min(w, h) <= 0:
                continue
            ar = max(w, h) / min(w, h)
            box = sort_points(pts)
        else:
            rect0 = cv2.minAreaRect(c)
            bw, bh = rect0[1]
            if min(bw, bh) <= 0:
                continue
            ar = max(bw, bh) / min(bw, bh)
            box = cv2.boxPoints(rect0)
        if ar < 1.45 or ar > 2.3:
            continue
        aspect_s = math.exp(-((ar - preferred_ratio) / 0.35) ** 2)
        size_s = min(1.0, a / (0.20 * img_area))
        cands.append((aspect_s * size_s, box))
    if not cands:
        return None
    cands.sort(key=lambda x: x[0], reverse=True)
    return cands[0][1].astype(np.float32)


def find_screen_sam(mask_generator, detect_img, hsv, img_area, det_w, det_h, preferred_ratio):
    """SAM 通用兜底：分割一切，按“严格 16:9 + 尺寸 + 矩形度 + 位置”打分选屏。
    屏幕几乎总是 ~16:9，而椅子/墙/天花板不是，所以宽高比主导打分即可稳定选屏，
    与机位完全无关。返回 (box_det (4,2) float32, info) 或 (None, None)。"""
    try:
        masks = mask_generator.generate(detect_img)
    except Exception as e:
        print(f"   ❌ SAM 处理失败: {e}")
        return None, None
    gray_det = cv2.cvtColor(detect_img, cv2.COLOR_BGR2GRAY)
    edges_det = cv2.Canny(gray_det, 50, 150)
    img_mean = float(gray_det.mean())
    best_box, max_score, best_info = None, -1.0, None
    for mask in masks:
        seg = mask['segmentation']
        area = int(seg.sum())
        if area < 0.01 * img_area or area > 0.6 * img_area:
            continue
        cnts, _ = cv2.findContours(seg.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cnts:
            continue
        c = max(cnts, key=cv2.contourArea)
        rect0 = cv2.minAreaRect(c)
        bw, bh = rect0[1]
        if min(bw, bh) <= 0:
            continue
        ar = max(bw, bh) / min(bw, bh)
        if ar < 1.45 or ar > 2.3:        # 严格 16:9（旋转不变，透视屏也准）
            continue
        box = cv2.boxPoints(rect0)
        area_norm = area / img_area
        aspect_s = math.exp(-((ar - preferred_ratio) / 0.22) ** 2)
        rect_s = cv2.contourArea(c) / (bw * bh)
        lum = float(gray_det[seg].mean())
        bright_s = float(np.clip((lum - img_mean) / 120.0 + 0.5, 0, 1))
        tex = float(edges_det[seg].mean()) / 255.0
        tex_s = min(1.0, tex / 0.08)
        cy = rect0[0][1]
        pos_s = 0.85 + 0.15 * (1.0 - cy / det_h)
        size_s = min(1.0, area_norm / 0.20)
        score = aspect_s * size_s * (0.6 + 0.4 * rect_s) * (0.6 + 0.4 * bright_s) * pos_s
        score *= (0.2 + 0.8 * aspect_s)   # 宽高比主导，确保选屏而非椅子/墙
        if score > max_score:
            max_score = score
            best_box = box
            best_info = (round(ar, 2), round(area_norm, 3))
    if best_box is None:
        return None, None
    return best_box.astype(np.float32), best_info


def get_file_size(filepath):
    """获取文件大小（字节）"""
    return os.path.getsize(filepath)


def main():
    # 1. 创建输出目录
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    print(f"✅ 输出目录: {OUTPUT_DIR}")

    # 2. 查找所有 IMG 开头的 jpg 图像
    pattern = os.path.join(INPUT_DIR, "*.jpg")
    image_paths = glob.glob(pattern)

    if not image_paths:
        print(f"❌ 在 {INPUT_DIR} 中未找到 *.jpg 文件")
        return

    print(f"找到 {len(image_paths)} 张图像")
    selections = []

    # 3. 根据配置排序
    if SORT_BY == "size_asc":
        image_paths.sort(key=get_file_size)
        print("📌 按文件大小升序处理")
    elif SORT_BY == "size_desc":
        image_paths.sort(key=get_file_size, reverse=True)
        print("📌 按文件大小降序处理")
    else:  # name 自然排序（推荐用于时间序列）
        image_paths = natsorted(image_paths)  # 如 IMG20250926093230
        print("📌 按文件名自然排序")

    # 4. 加载 SAM 模型
    print("🚀 加载 SAM 模型...")
    sam = sam_model_registry[MODEL_TYPE](checkpoint=SAM_CHECKPOINT)
    sam.to(device=DEVICE)
    mask_generator = SamAutomaticMaskGenerator(
        sam,
        points_per_side=SAM_POINTS,
        pred_iou_thresh=0.88,
        stability_score_thresh=0.92,
        crop_n_layers=0,                  # 关闭多尺度裁剪，省显存
        min_mask_region_area=800,
    )
    print("✅ SAM 模型加载完成")

    # 5. 逐张独立检测 + 矫正（每张靠自己的画面识别屏幕，不借用邻居、与机位无关）
    dst_points = np.array([[0, 0], [TARGET_WIDTH, 0], [TARGET_WIDTH, TARGET_HEIGHT], [0, TARGET_HEIGHT]], dtype=np.float32)
    for idx, img_path in enumerate(image_paths):
        filename = os.path.basename(img_path)
        print(f"\n🔄 检测 [{idx+1}/{len(image_paths)}]: {filename}")

        image = cv2.imread(img_path)
        if image is None:
            print(f"⚠️ 跳过（无法读取）: {filename}")
            continue

        height, width = image.shape[:2]
        detect_scale = DETECT_LONG / max(width, height)
        det_w, det_h = int(width * detect_scale), int(height * detect_scale)
        detect_img = cv2.resize(image, (det_w, det_h), interpolation=cv2.INTER_AREA)

        hsv = cv2.cvtColor(detect_img, cv2.COLOR_BGR2HSV)
        v = hsv[:, :, 2].astype(np.float32)
        img_mean = float(v.mean())
        img_area = det_w * det_h
        preferred_ratio = 16 / 9

        # --- 级联检测：每张独立识别屏幕，不依赖邻居、与机位无关 ---
        # 1) 亮度优先（主力，快）：find_screen_bright 多阈值搜索“最大 16:9 亮区（屏）”
        gray_det = cv2.cvtColor(detect_img, cv2.COLOR_BGR2GRAY)
        box_det = None
        method = None
        best_info = None
        box_b = find_screen_bright(v, img_mean, img_area, det_w, det_h, preferred_ratio)
        if box_b is not None:
            r0 = cv2.minAreaRect(np.int32(box_b))
            bw, bh = r0[1]
            ar_b = max(bw, bh) / min(bw, bh)
            area_r = float(cv2.contourArea(np.int32(box_b).reshape(-1, 1, 2))) / img_area
            box_det, method, best_info = box_b, "bright", (round(ar_b, 2), round(area_r, 3))

        # 2) SAM 通用兜底（仅当亮度完全找不到屏时；严格 16:9 主导，椅子/墙不选）
        if box_det is None:
            box_s, info_s = find_screen_sam(mask_generator, detect_img, hsv,
                                            img_area, det_w, det_h, preferred_ratio)
            if box_s is not None:
                box_det, method, best_info = box_s, "sam", info_s

        # 3) 边缘矩形兜底（SAM 偶发失败时补位）
        if box_det is None:
            box_e = find_screen_edges(gray_det, det_w, det_h, img_area, preferred_ratio)
            if box_e is not None:
                box_det, method, best_info = box_e, "edge", None

        if box_det is None:
            print(f"⚠️ 未检测到屏幕，跳过: {filename}")
            continue

        # 全分辨率坐标 + 排序 + 亮度跌落吸附到真实屏框（暗底无亮度跌落则基本不动）
        box_full = np.array(box_det, dtype=np.float32) / detect_scale
        box_sorted = sort_points(box_full)
        gray_full = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        box_sorted = refine_box_to_edges(gray_full, box_sorted)

        M = cv2.getPerspectiveTransform(box_sorted, dst_points)
        corrected = cv2.warpPerspective(image, M, (TARGET_WIDTH, TARGET_HEIGHT))
        output_path = os.path.join(OUTPUT_DIR, f"corrected_{filename}")
        cv2.imwrite(output_path, corrected)
        selections.append((filename, [[float(p[0]), float(p[1])] for p in box_sorted]))
        if best_info is not None:
            print(f"   ✅ [{method}] ar={best_info[0]} area={best_info[1]}")
        else:
            print(f"   ✅ [{method}]")
        print(f"✅ 已保存: {output_path}")

    # 保存选屏框坐标，供 verify_select.py 生成核对拼图（无需重跑 SAM）
    import json
    with open("select_boxes.json", "w", encoding="utf-8") as fj:
        json.dump(selections, fj, ensure_ascii=False)
    print(f"📝 选屏框已保存: select_boxes.json（共 {len(selections)} 张）")

    print(f"\n🎉 所有图像处理完成！结果保存在: {OUTPUT_DIR}")


if __name__ == "__main__":
    # 安装 natsort: pip install natsort
    try:
        from natsort import natsorted
    except ImportError:
        print("⚠️ 未安装 natsort，将使用默认排序。建议 pip install natsort")
        natsorted = sorted

    main()