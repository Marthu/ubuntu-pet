"""从蓝幕循环视频抽帧、抠图去溢色并生成写实金渐层的精灵图。

用法：python3 tools/build_realistic_cat.py [视频所在目录]
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

SIZE = 256
OUT = Path(__file__).resolve().parent.parent / "assets" / "golden_cat"
# 原始绿幕/蓝幕视频不随仓库分发；放到这里，或用第一个命令行参数指定目录。
DEFAULT_SRC = Path(__file__).resolve().parent / "source_videos"

# 每个状态：(采样帧率, 播放帧率, 可选指定帧号列表(1-based))
CLIPS = {
    "idle": (6, 6, None),
    # 只取纯连续迈步的完整步态周期，去掉首尾起停站立帧，避免「脚停了身子还在滑」。
    "walk": (10, 10, list(range(6, 19))),
    "sleep": (4, 4, None),
    "drag": (6, 6, None),
    "fall": (12, 10, [3, 4, 5, 19, 20, 21]),
    # 跳过原视频里耳尖轻微触顶的第 8 帧，让开心跳跃全程耳朵完整。
    "react": (8, 8, [1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15]),
    # 跨窗口跳跃的腾空动作帧。
    "jump": (8, 8, [6, 7, 9, 10]),
    "cling": (6, 6, None),
}


def key_blue_screen(rgb: np.ndarray) -> np.ndarray:
    """蓝幕抠图 + 边缘反混色去溢色，返回 RGBA uint8。"""
    f = rgb.astype(np.float32)
    r, g, b = f[:, :, 0], f[:, :, 1], f[:, :, 2]

    # 从四角取本帧实际的蓝幕色（防止不同视频有轻微色偏）。
    corners = np.concatenate([f[:8, :8].reshape(-1, 3), f[:8, -8:].reshape(-1, 3),
                              f[-8:, :8].reshape(-1, 3), f[-8:, -8:].reshape(-1, 3)], axis=0)
    bg = np.median(corners, axis=0)

    # 金渐层的毛色、深棕纹、粉鼻子和绿眼睛都满足 B <= max(R, G)。
    # 只有蓝幕、蓝幕阴影和边缘混合像素有明显的蓝色溢出。
    max_rg = np.maximum(r, g)
    excess_b = b - max_rg

    # 软抠图区间：[20, 88] 兼顾蓬松毛边与爪下蓝色阴影的彻底去除。
    low, high = 20.0, 88.0
    alpha = 1.0 - np.clip((excess_b - low) / (high - low), 0.0, 1.0)

    # 进一步抑制爪下极暗的蓝色接触阴影（红通道极低且蓝明显高于绿）。
    dark_blue_shadow = (r < 28.0) & (b > g * 1.25) & (excess_b > 12.0)
    alpha = np.where(dark_blue_shadow, np.minimum(alpha, np.clip((20.0 - excess_b) / 8.0, 0.0, 1.0)), alpha)

    # 清理几乎不可见的噪点，避免拖出幽灵边框。
    alpha = np.where(alpha < 0.05, 0.0, alpha)

    # 光学反混色：C_obs = alpha * C_fg + (1 - alpha) * bg => 还原前景真实颜色，消除蓝边。
    a_safe = np.maximum(alpha, 0.12)[:, :, None]
    fg = (f - (1.0 - alpha[:, :, None]) * bg[None, None, :]) / a_safe
    fg = np.clip(fg, 0.0, 255.0)

    # 边缘轻度去溢色：对半透明及紧邻边缘的像素压掉多余的蓝分量。
    fg_max_rg = np.maximum(fg[:, :, 0], fg[:, :, 1])
    rim = alpha < 0.98
    fg[:, :, 2] = np.where(rim, np.minimum(fg[:, :, 2], fg_max_rg), fg[:, :, 2])
    # 对主体最外圈残留的轻微蓝反光再做温和压制。
    mild_spill = (fg[:, :, 2] > fg_max_rg + 8.0) & (alpha > 0.0)
    fg[:, :, 2] = np.where(mild_spill, fg_max_rg + 8.0, fg[:, :, 2])

    # 完全透明的像素 RGB 清零，避免双线性缩放时把背景色渗进边缘。
    fg = np.where(alpha[:, :, None] > 0.0, fg, 0.0)

    rgba = np.empty((*rgb.shape[:2], 4), dtype=np.uint8)
    rgba[:, :, :3] = np.round(fg).astype(np.uint8)
    rgba[:, :, 3] = np.round(alpha * 255.0).astype(np.uint8)
    return rgba


def extract_frames(video: Path, sample_fps: int, picks: list[int] | None) -> list[np.ndarray]:
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"fps={sample_fps}", f"{d}/f%03d.png"],
            check=True,
        )
        files = sorted(Path(d).glob("f*.png"))
        if picks is not None:
            files = [files[i - 1] for i in picks if 1 <= i <= len(files)]
        elif len(files) > 2:
            # 首尾帧来自同一张参考图，去掉最后一帧避免循环停顿一拍。
            files = files[:-1]
        return [key_blue_screen(np.array(Image.open(p).convert("RGB"))) for p in files]


def bbox(rgba: np.ndarray, thresh: int = 20) -> tuple[int, int, int, int]:
    ys, xs = np.where(rgba[:, :, 3] >= thresh)
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def union_bbox(frames: list[np.ndarray]) -> tuple[int, int, int, int]:
    boxes = [bbox(f) for f in frames]
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def place_frame(rgba: np.ndarray, crop_box: tuple[float, float, float, float], pad_bottom: int = 8) -> Image.Image:
    """将源帧中 crop_box 指定的正方形区域等比缩放到 SIZE×SIZE，保持比例与基准线一致。"""
    cx0, cy0, cx1, cy1 = crop_box
    src_side = max(cx1 - cx0, cy1 - cy0)
    # 留少量边距，底部落到 SIZE - pad_bottom。
    scale = (SIZE - 2 * pad_bottom) / src_side
    im = Image.fromarray(rgba, "RGBA")
    new_w = max(1, round(im.width * scale))
    new_h = max(1, round(im.height * scale))
    # 预乘 alpha 后再缩放，避免半透明边缘变暗或偏色。
    arr = rgba.astype(np.float32)
    a = arr[:, :, 3:4] / 255.0
    premul = np.concatenate([arr[:, :, :3] * a, arr[:, :, 3:4]], axis=2)
    premul_im = Image.fromarray(np.clip(np.round(premul), 0, 255).astype(np.uint8), "RGBA")
    resized = premul_im.resize((new_w, new_h), Image.Resampling.LANCZOS)
    r_arr = np.array(resized, dtype=np.float32)
    ra = r_arr[:, :, 3:4] / 255.0
    unpremul = np.where(ra > 1e-4, r_arr[:, :, :3] / np.maximum(ra, 1e-4), 0.0)
    clean = np.concatenate([np.clip(np.round(unpremul), 0, 255), r_arr[:, :, 3:4]], axis=2).astype(np.uint8)
    resized = Image.fromarray(clean, "RGBA")

    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    ox = round(SIZE / 2 - ((cx0 + cx1) / 2) * scale)
    oy = round((SIZE - pad_bottom) - cy1 * scale)
    canvas.paste(resized, (ox, oy))
    return canvas


SOURCE_VIDEO = {"jump": "react"}


def main():
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SRC
    raw = {}
    for name, (sample_fps, _play_fps, picks) in CLIPS.items():
        video = src / f"golden_cat_{SOURCE_VIDEO.get(name, name)}.mp4"
        if not video.exists():
            raise SystemExit(f"找不到视频：{video}")
        raw[name] = extract_frames(video, sample_fps, picks)
        print(f"抽帧并抠图：{name} ({len(raw[name])} 帧)")

    # 地面类动作共用同一套缩放与水平中心，保证切换状态时猫的大小和脚底高度一致。
    grounded = ["idle", "walk", "react"]
    boxes = {k: union_bbox(v) for k, v in raw.items()}
    g_x0 = min(boxes[k][0] for k in grounded)
    g_y0 = min(boxes[k][1] for k in grounded)
    g_x1 = max(boxes[k][2] for k in grounded)
    g_y1 = boxes["idle"][3]  # 以站立脚底作为统一地面线
    g_side = max(g_x1 - g_x0, g_y1 - g_y0)

    # 睡觉沿用同样的缩放比例，把身体底部贴齐地面。
    sx0, sy0, sx1, sy1 = boxes["sleep"]
    sleep_box = ((sx0 + sx1 - g_side) / 2, sy1 - g_side, (sx0 + sx1 + g_side) / 2, sy1)

    # 拎起和下落（竖直姿势）共用同一套视野，使猫身充满高度且居中。
    air = ["drag", "fall"]
    a_x0 = min(boxes[k][0] for k in air)
    a_y0 = min(boxes[k][1] for k in air)
    a_x1 = max(boxes[k][2] for k in air)
    a_y1 = max(boxes[k][3] for k in air)
    a_side = max(a_x1 - a_x0, a_y1 - a_y0)
    air_box = ((a_x0 + a_x1 - a_side) / 2, (a_y0 + a_y1 - a_side) / 2,
               (a_x0 + a_x1 + a_side) / 2, (a_y0 + a_y1 + a_side) / 2)

    # 扒边探头：测出爪子背后笔直的贴边竖线（seam_x），把这条线对齐到画布左侧固定位置。
    cling_frames = raw["cling"]
    cx0, cy0, cx1, cy1 = boxes["cling"]
    # 找第一帧中贴着直边那段身体（避开左右伸出的两只爪子，取每行最左不透明像素的众数/中位数）。
    a0 = cling_frames[0][:, :, 3] >= 120
    left_edge_xs = [int(np.argmax(a0[y])) for y in range(cy0, cy1 + 1) if a0[y].any()]
    # 竖直贴边线上有很多行共享同一个最左 x，用 75 分位避开更靠左的爪尖，同时落在直边上。
    seam_src_x = float(np.percentile(left_edge_xs, 55))
    # 统一缩放让扒边猫的头和站立猫差不多大，并且完整放进 256×256 画布里。
    c_side = max(cx1 - cx0, cy1 - cy0)
    cling_pad = 8
    cling_scale = (SIZE - 2 * cling_pad) / c_side
    # 让爪子最左端留 cling_pad 像素，算出贴边线在 256 画布里的归一化位置。
    seam_dst_x = cling_pad + (seam_src_x - cx0) * cling_scale
    cling_seam_ratio = round(seam_dst_x / SIZE, 4)

    crop_for = {
        "idle": (g_x0, g_y1 - g_side, g_x1, g_y1),
        "walk": (g_x0, g_y1 - g_side, g_x1, g_y1),
        "react": (g_x0, g_y1 - g_side, g_x1, g_y1),
        "jump": (g_x0, g_y1 - g_side, g_x1, g_y1),
        "sleep": sleep_box,
        "drag": air_box,
        "fall": air_box,
    }

    OUT.mkdir(parents=True, exist_ok=True)
    meta = {
        "name": "写实金渐层",
        "frame_size": SIZE,
        "base_size": 48,
        "smooth": True,
        "drag_anchor_y": 0.18,
        "cling_seam_x": cling_seam_ratio,
        "mouth": [0.785, 0.555],
        "mouth_frames": 4,
        "animations": {},
    }

    for name, (_sample_fps, play_fps, _picks) in CLIPS.items():
        if name == "cling":
            # 扒边帧水平按左边界 cx0 对齐、竖直居中。
            frames = []
            for f in raw[name]:
                arr = f.astype(np.float32)
                a = arr[:, :, 3:4] / 255.0
                premul = np.concatenate([arr[:, :, :3] * a, arr[:, :, 3:4]], axis=2)
                im = Image.fromarray(np.clip(np.round(premul), 0, 255).astype(np.uint8), "RGBA")
                nw, nh = max(1, round(im.width * cling_scale)), max(1, round(im.height * cling_scale))
                r_arr = np.array(im.resize((nw, nh), Image.Resampling.LANCZOS), dtype=np.float32)
                ra = r_arr[:, :, 3:4] / 255.0
                unpremul = np.where(ra > 1e-4, r_arr[:, :, :3] / np.maximum(ra, 1e-4), 0.0)
                clean = np.concatenate([np.clip(np.round(unpremul), 0, 255), r_arr[:, :, 3:4]], axis=2).astype(np.uint8)
                resized = Image.fromarray(clean, "RGBA")
                canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
                ox = round(cling_pad - cx0 * cling_scale)
                oy = round(SIZE / 2 - ((cy0 + cy1) / 2) * cling_scale)
                canvas.paste(resized, (ox, oy))
                frames.append(canvas)
        else:
            if name == "walk":
                # 消除视频里原地走路时的轻微水平漂移，保证循环接缝平滑不跳动。
                ref_cx = float(np.where(raw["idle"][0][:, :, 3] > 80)[1].mean())
                cx0, cy0, cx1, cy1 = crop_for[name]
                frames = []
                for f in raw[name]:
                    fcx = float(np.where(f[:, :, 3] > 80)[1].mean())
                    shift = fcx - ref_cx
                    frames.append(place_frame(f, (cx0 + shift, cy0, cx1 + shift, cy1)))
            else:
                frames = [place_frame(f, crop_for[name]) for f in raw[name]]
        sheet = Image.new("RGBA", (SIZE * len(frames), SIZE), (0, 0, 0, 0))
        for i, fr in enumerate(frames):
            sheet.paste(fr, (i * SIZE, 0))
        path = OUT / f"{name}.png"
        sheet.save(path, optimize=True)
        meta["animations"][name] = {"file": path.name, "fps": play_fps}
        print(f"已保存：{path} ({sheet.width}x{sheet.height}, {path.stat().st_size // 1024} KB)")

    (OUT / "animations.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"完成：{OUT}")


if __name__ == "__main__":
    main()
