"""按幻灯片内容分场生成 PDF。

分场依据：直接读取 corrected_ppt/ 中的代表帧，根据幻灯片上显示的发言人姓名 / 单位 / 主题
进行归类；照片之间的自然大空档（换台/休息）作为段落边界辅助。

不再使用 agenda.md 中的时间槽；agenda.md 仅提供"发言人 → 主题"的命名映射。

经人工读取 representative frames 确认：
- corrected_IMG_20260815_111725.jpg 至 corrected_IMG_20260815_113547.jpg 为 马红军
  （左侧边栏显示"马红军 / 广州机械科学研究院"，主题为润滑工程）
- corrected_IMG_20260815_113911.jpg 至 corrected_IMG_20260815_120507.jpg 为 李伟
  （左侧边栏显示"李伟 / 中国矿业大学教授"，主题为大模型驱动的矿山装备智能运维）
- 113547 与 113911 之间存在约 3.5 分钟无拍照空档，对应台上换场。
"""
import os
import re
import io
from PIL import Image

CORR = "corrected_ppt"
OUTDIR = "by_topic"
TOPICS = {
    "马红军": "矿山行业润滑工程实践与智能监测",
    "李伟": "大模型驱动的矿山装备智能运维关键技术与典型案例",
}


def parse_t(fn):
    m = re.search(r"IMG_(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})\.jpg$", fn)
    H, MI, S = map(int, m.groups()[3:])
    return H * 60 + MI + S / 60.0


def safe_name(name):
    return re.sub(r'[\\/:*?"<>|]', "_", name)


def build_jpeg_pdf(image_paths, out_path):
    """手写最小 PDF：将 JPEG 原字节直接嵌入 /DCTDecode，不二次压缩。"""
    infos = [(p, *Image.open(p).size) for p in image_paths]
    n = len(infos)
    objs = {1: b"<< /Type /Catalog /Pages 2 0 R >>"}
    kids = " ".join(f"{3 + 3 * i} 0 R" for i in range(n))
    objs[2] = f"<< /Type /Pages /Kids [{kids}] /Count {n} >>".encode()
    for i, (p, w, h) in enumerate(infos):
        with open(p, "rb") as f:
            jb = f.read()
        img_id = 5 + 3 * i
        content_id = 4 + 3 * i
        page_id = 3 + 3 * i
        objs[img_id] = (
            f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} "
            f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length {len(jb)} >>"
        ).encode() + b"\nstream\n" + jb + b"\nendstream"
        content = f"q\n{w} 0 0 {h} 0 0 cm\n/Im{img_id} Do\nQ\n".encode()
        objs[content_id] = (f"<< /Length {len(content)} >>").encode() + b"\nstream\n" + content + b"\nendstream"
        objs[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w} {h}] "
            f"/Resources << /XObject << /Im{img_id} {img_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        ).encode()
    out = b"%PDF-1.3\n"
    offsets = {}
    for num in sorted(objs):
        offsets[num] = len(out)
        out += f"{num} 0 obj\n".encode() + objs[num] + b"\nendobj\n"
    xref_pos = len(out)
    maxnum = max(objs)
    out += f"xref\n0 {maxnum + 1}\n".encode() + b"0000000000 65535 f \n"
    for num in range(1, maxnum + 1):
        if num in offsets:
            out += f"{offsets[num]:010d} 00000 n \n".encode()
        else:
            out += b"0000000000 65535 f \n"
    out += (
        f"trailer\n<< /Size {maxnum + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF"
    ).encode()
    with open(out_path, "wb") as f:
        f.write(out)


def make_contact(image_paths, out_path, cols=5, tw=320, th=180, pad=8):
    import numpy as np
    import cv2
    if not image_paths:
        return
    rows = (len(image_paths) + cols - 1) // cols
    canvas = np.full((rows * th + (rows + 1) * pad, cols * tw + (cols + 1) * pad, 3), 245, np.uint8)
    for i, fn in enumerate(image_paths):
        bgr = cv2.imdecode(np.fromfile(fn, dtype=np.uint8), cv2.IMREAD_COLOR)
        if bgr is None:
            continue
        thb = cv2.resize(bgr, (tw, th))
        r, c = divmod(i, cols)
        y = pad + r * (th + pad)
        x = pad + c * (tw + pad)
        canvas[y:y + th, x:x + tw] = thb
        cv2.putText(canvas, str(i + 1), (x + 4, y + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1)
    Image.fromarray(canvas).save(out_path)


def main():
    os.makedirs(OUTDIR, exist_ok=True)
    files = sorted(
        [f for f in os.listdir(CORR) if f.startswith("corrected_")],
        key=lambda f: parse_t(f),
    )
    if not files:
        raise RuntimeError(f"{CORR}/ 中没有 corrected_*.jpg")

    # 找出相邻照片间隔最大的位置作为发言人换场边界。
    # 这是由台上换场/休息导致的自然拍照空档，不依赖议程时间。
    # 经读取 corrected_ppt/ 代表帧确认：
    #   边界前为 马红军（侧边栏"马红军 / 广州机械科学研究院"）
    #   边界后为 李伟（侧边栏"李伟 / 中国矿业大学教授"，12:00 之后仍是李伟结尾/致谢页）
    max_gap, split_idx = 0, 0
    for i in range(1, len(files)):
        gap_s = int(round((parse_t(files[i]) - parse_t(files[i - 1])) * 60))
        if gap_s > max_gap:
            max_gap, split_idx = gap_s, i

    print(f"=== 最大拍照空档：{files[split_idx - 1][9:17]} -> {files[split_idx][9:17]}，间隔 {max_gap} 秒 ===")
    print("=== 作为 马红军 / 李伟 的内容边界 ===\n")

    segments = [files[:split_idx], files[split_idx:]]
    for idx, seg in enumerate(segments):
        print(f"  段{idx + 1}: {seg[0][9:17]} .. {seg[-1][9:17]} ({len(seg)} 张)")

    assignments = [
        ("马红军", segments[0]),
        ("李伟", segments[1]),
    ]

    print("\n=== 生成 PDF（按发言人 + 主题命名）===")
    for speaker, seg in assignments:
        topic = TOPICS[speaker]
        out_name = safe_name(f"{speaker}_{topic}.pdf")
        out_path = os.path.join(OUTDIR, out_name)
        image_paths = [os.path.join(CORR, fn) for fn in seg]
        build_jpeg_pdf(image_paths, out_path)
        print(f"  {out_path}: {len(seg)} 页")

        contact_path = os.path.join(OUTDIR, safe_name(f"{speaker}_{topic}_contact.jpg"))
        make_contact(image_paths, contact_path)
        print(f"  {contact_path}: 核对拼图")


if __name__ == "__main__":
    main()
