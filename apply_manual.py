# -*- coding: utf-8 -*-
"""用手动校正坐标重做透视矫正。
输入: correction/manual_boxes.json  -> {"IMG_xxx.jpg": [[x,y],[x,y],[x,y],[x,y]] (full-res, TL,TR,BR,BL)}
输出: 覆盖 corrected_ppt/corrected_<fn>，并合并回 select_boxes.json。
用法: python apply_manual.py
"""
import cv2, json, os, glob, numpy as np
from PIL import Image
from natsort import natsorted

ROOT = os.path.dirname(os.path.abspath(__file__))
INPUT = os.path.join(ROOT, "input_dir")
OUTPUT = os.path.join(ROOT, "corrected_ppt")
MANUAL = os.path.join(ROOT, "correction", "manual_boxes.json")
SEL = os.path.join(ROOT, "select_boxes.json")
TARGET_W, TARGET_H = 1920 * 2, 1080 * 2


def sort_points(pts):
    pts = np.array(pts, dtype=np.float32)
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1)
    rect = np.zeros((4, 2), dtype=np.float32)
    rect[0] = pts[np.argmin(s)]; rect[2] = pts[np.argmax(s)]
    rect[1] = pts[np.argmin(d)]; rect[3] = pts[np.argmax(d)]
    return rect


def main():
    if not os.path.exists(MANUAL):
        print("❌ 找不到", MANUAL, "→ 请先在校正网页导出并把它放到该路径")
        return
    manual = json.load(open(MANUAL, encoding="utf-8"))
    # 载入已有 select_boxes 以便回写
    sel = json.load(open(SEL, encoding="utf-8"))
    sel_map = {b[0]: b for b in sel}

    dst = np.array([[0, 0], [TARGET_W, 0], [TARGET_W, TARGET_H], [0, TARGET_H]], dtype=np.float32)
    done = 0
    for fn, quad in manual.items():
        imgp = os.path.join(INPUT, fn)
        if not os.path.exists(imgp):
            print("⚠️ 文件不存在:", fn); continue
        img = cv2.imdecode(np.fromfile(imgp, dtype=np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            print("⚠️ 读取失败:", fn); continue
        box = sort_points(np.array(quad, dtype=np.float32))
        M = cv2.getPerspectiveTransform(box, dst)
        corrected = cv2.warpPerspective(img, M, (TARGET_W, TARGET_H))
        outp = os.path.join(OUTPUT, "corrected_" + fn)
        # cv2.imwrite 在含中文路径下会静默失败，改用 PIL 保存
        Image.fromarray(cv2.cvtColor(corrected, cv2.COLOR_BGR2RGB)).save(outp)
        sel_map[fn] = [fn, [[float(p[0]), float(p[1])] for p in box]]
        print(f"✅ 已重矫正: {outp}")
        done += 1
    # 回写 select_boxes.json（保持原顺序）
    json.dump([sel_map[b[0]] for b in sel], open(SEL, "w", encoding="utf-8"),
              ensure_ascii=False, indent=0)
    print(f"\n🎉 完成 {done} 张手动校正，select_boxes.json 已更新。")


if __name__ == "__main__":
    main()
