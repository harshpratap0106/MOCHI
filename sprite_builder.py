"""Generate transparent animated sprites, wave frames, icons, and color themes for Mochi."""

from pathlib import Path
from typing import Optional
import cv2
import numpy as np
from PIL import Image, ImageEnhance, ImageDraw


COLOR_THEMES: dict[str, dict[str, float]] = {
    "blue": {"label": "Sky Blue", "hue": -1, "sat_mul": 1.0, "val_mul": 1.0, "val_add": 0},
    "pink": {"label": "Baby Pink", "hue": 162, "sat_mul": 0.85, "val_mul": 1.06, "val_add": 10},
    "green": {"label": "Mint Green", "hue": 60, "sat_mul": 0.85, "val_mul": 1.02, "val_add": 6},
    "white": {"label": "Snow White", "hue": 102, "sat_mul": 0.12, "val_mul": 1.18, "val_add": 32},
    "yellow": {"label": "Sunny Yellow", "hue": 25, "sat_mul": 0.92, "val_mul": 1.08, "val_add": 12},
    "purple": {"label": "Lavender Purple", "hue": 136, "sat_mul": 0.78, "val_mul": 1.04, "val_add": 8},
}


def remove_background_clean(img_bgr: np.ndarray) -> np.ndarray:
    """Extract the fluffy blue bird with soft anti-aliased alpha edges and zero floor residue."""
    h, w = img_bgr.shape[:2]

    border_mask = np.zeros((h, w), dtype=bool)
    margin = 20
    border_mask[:margin, :] = True
    border_mask[-margin:, :] = True
    border_mask[:, :margin] = True
    border_mask[:, -margin:] = True

    ys, xs = np.mgrid[0:h, 0:w]
    xn = (xs / w).astype(np.float64)
    yn = (ys / h).astype(np.float64)

    by, bx = np.where(border_mask)
    bxn = bx / w
    byn = by / h
    A = np.column_stack([
        np.ones_like(bxn), bxn, byn, bxn * bxn, bxn * byn, byn * byn
    ])
    A_full = np.column_stack([
        np.ones_like(xn.ravel()), xn.ravel(), yn.ravel(),
        (xn * xn).ravel(), (xn * yn).ravel(), (yn * yn).ravel()
    ])

    bg_est = np.zeros_like(img_bgr, dtype=np.float64)
    for c in range(3):
        vals = img_bgr[by, bx, c].astype(np.float64)
        coef, _, _, _ = np.linalg.lstsq(A, vals, rcond=None)
        bg_est[:, :, c] = (A_full @ coef).reshape(h, w)

    diff = np.linalg.norm(img_bgr.astype(np.float64) - bg_est, axis=2)

    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    orange_mask = (hsv[:, :, 0] >= 5) & (hsv[:, :, 0] <= 26) & (hsv[:, :, 1] > 90) & (hsv[:, :, 2] > 70)

    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    lap = np.abs(cv2.Laplacian(gray, cv2.CV_32F, ksize=3))
    tex = cv2.GaussianBlur(lap, (15, 15), 4.0)

    dist_body = np.sqrt(((xs - 0.50 * w) / (0.385 * w)) ** 2 + ((ys - 0.58 * h) / (0.375 * h)) ** 2)
    dist_crest = np.sqrt(((xs - 0.50 * w) / (0.20 * w)) ** 2 + ((ys - 0.22 * h) / (0.19 * h)) ** 2)
    inside_prior = (dist_body <= 1.05) | (dist_crest <= 1.0) | orange_mask

    gc_mask = np.full((h, w), cv2.GC_PR_BGD, dtype=np.uint8)
    gc_mask[border_mask] = cv2.GC_BGD
    floor_outside = (ys > int(h * 0.66)) & (dist_body > 0.96) & (~orange_mask)
    gc_mask[floor_outside] = cv2.GC_BGD
    gc_mask[ys > int(h * 0.955)] = cv2.GC_BGD
    gc_mask[(~inside_prior) & (tex < 4.0)] = cv2.GC_BGD

    core = (((ys - int(h * 0.56)) / int(h * 0.28)) ** 2 + ((xs - int(w * 0.50)) / int(w * 0.26)) ** 2) <= 1.0
    gc_mask[core] = cv2.GC_FGD
    gc_mask[orange_mask] = cv2.GC_FGD
    gc_mask[inside_prior & ((diff > 22) | (tex > 5.0))] = cv2.GC_PR_FGD

    scale = 0.5
    small_bgr = cv2.resize(img_bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    small_gc = cv2.resize(gc_mask, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_NEAREST)
    bgd_model = np.zeros((1, 65), np.float64)
    fgd_model = np.zeros((1, 65), np.float64)
    cv2.grabCut(small_bgr, small_gc, None, bgd_model, fgd_model, 6, cv2.GC_INIT_WITH_MASK)

    fg_small = np.where((small_gc == cv2.GC_FGD) | (small_gc == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    fg_mask = cv2.resize(fg_small, (w, h), interpolation=cv2.INTER_LINEAR)

    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats((fg_mask > 127).astype(np.uint8))
    if num_labels > 1:
        largest = 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA])
        fg_mask = np.where(labels == largest, fg_mask, 0).astype(np.uint8)

    fg_float = fg_mask.astype(np.float32) / 255.0
    bottom_smooth = (ys > int(h * 0.80)) & (tex < 3.2) & (~orange_mask)
    fg_float[bottom_smooth] *= 0.0

    fg_bin = (fg_float > 0.45).astype(np.uint8)
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(fg_bin)
    if num_labels > 1:
        largest = 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA])
        fg_float = np.where(labels == largest, fg_float, 0.0)

    dilated = cv2.dilate(fg_float, np.ones((19, 19), np.uint8))
    eroded = cv2.erode(fg_float, np.ones((11, 11), np.uint8))
    edge_band = (dilated > 0.05) & (eroded < 0.95)

    fur_signal = np.clip((diff - 12.0) / 34.0 + (tex / 10.0) * 0.5, 0.0, 1.0).astype(np.float32)
    alpha = fg_float.copy()
    upper_edge = edge_band & (ys <= int(h * 0.84))
    alpha[upper_edge] = np.maximum(fg_float[upper_edge] * 0.7, fur_signal[upper_edge] * dilated[upper_edge])
    alpha[eroded > 0.95] = 1.0
    alpha[ys > int(h * 0.955)] = 0.0
    alpha = cv2.GaussianBlur(alpha, (3, 3), 0.8)

    rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB).astype(np.float32)
    bg_rgb = bg_est[:, :, ::-1].astype(np.float32)
    semi = (alpha > 0.05) & (alpha < 0.85)
    a_safe = np.maximum(alpha[:, :, None], 0.30)
    decontam = np.clip((rgb - (1.0 - alpha[:, :, None]) * bg_rgb) / a_safe, 0, 255)
    rgb[semi] = decontam[semi]

    return np.dstack([rgb.astype(np.uint8), np.clip(alpha * 255, 0, 255).astype(np.uint8)])


def crop_to_content(rgba: np.ndarray, pad: int = 16) -> np.ndarray:
    ys, xs = np.where(rgba[:, :, 3] > 10)
    y0 = max(0, int(ys.min()) - pad)
    y1 = min(rgba.shape[0], int(ys.max()) + pad + 1)
    x0 = max(0, int(xs.min()) - pad)
    x1 = min(rgba.shape[1], int(xs.max()) + pad + 1)
    return rgba[y0:y1, x0:x1]


def recolor_feathers(base_rgba: np.ndarray, theme_name: str) -> np.ndarray:
    """Shift only the bird's blue feathers to a chosen color theme while keeping eyes & beak natural."""
    cfg = COLOR_THEMES.get(theme_name)
    if not cfg or cfg["hue"] < 0:
        return base_rgba.copy()

    out = base_rgba.copy()
    h, w = out.shape[:2]
    ys, xs = np.mgrid[0:h, 0:w]

    hsv = cv2.cvtColor(out[:, :, :3], cv2.COLOR_RGB2HSV).astype(np.float32)
    # Blue feather range in OpenCV HSV (H in 82..126)
    hue_w = np.clip(1.0 - np.abs(hsv[:, :, 0] - 102.0) / 24.0, 0.0, 1.0)
    sat_w = np.clip((hsv[:, :, 1] - 25.0) / 45.0, 0.0, 1.0)
    # Protect only the inner blue irises inside the eyeballs (not the brow feathers)
    eye_left = (((xs - 0.402 * w) / (0.026 * w)) ** 2 + ((ys - 0.392 * h) / (0.026 * h)) ** 2) < 1.0
    eye_right = (((xs - 0.548 * w) / (0.026 * w)) ** 2 + ((ys - 0.392 * h) / (0.026 * h)) ** 2) < 1.0
    mask = hue_w * sat_w
    mask[eye_left | eye_right] = 0.0

    new_hsv = hsv.copy()
    new_hsv[:, :, 0] = cfg["hue"]
    new_hsv[:, :, 1] = np.clip(hsv[:, :, 1] * cfg["sat_mul"], 0, 255)
    new_hsv[:, :, 2] = np.clip(hsv[:, :, 2] * cfg["val_mul"] + cfg["val_add"], 0, 255)

    recolored = cv2.cvtColor(new_hsv.astype(np.uint8), cv2.COLOR_HSV2RGB).astype(np.float32)
    orig = out[:, :, :3].astype(np.float32)
    blended = orig * (1.0 - mask[:, :, None]) + recolored * mask[:, :, None]
    out[:, :, :3] = np.clip(blended, 0, 255).astype(np.uint8)
    return out


def make_blink_frame(base_rgba: np.ndarray) -> np.ndarray:
    """Create a natural blinking frame covering both eyes with soft feather-colored eyelids."""
    out = base_rgba.copy()
    h, w = out.shape[:2]
    ys, xs = np.mgrid[0:h, 0:w]

    brow = out[int(h * 0.22):int(h * 0.28), int(w * 0.36):int(w * 0.60), :3]
    lid_rgb = np.median(brow.reshape(-1, 3), axis=0).astype(np.float32)

    hsv = cv2.cvtColor(out[:, :, :3], cv2.COLOR_RGB2HSV)
    orange_beak = (
        (hsv[:, :, 0] >= 8) & (hsv[:, :, 0] <= 25) & (hsv[:, :, 1] > 120) & (hsv[:, :, 2] > 120)
        & (ys > int(h * 0.39)) & (ys < int(h * 0.54)) & (xs > int(w * 0.435)) & (xs < int(w * 0.535))
    )
    beak_protect = cv2.dilate(orange_beak.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0

    eyes = [(0.392, 0.388, 0.088, 0.068), (0.556, 0.388, 0.088, 0.068)]
    lid_mask = np.zeros((h, w), dtype=np.float32)
    for cx_f, cy_f, rx_f, ry_f in eyes:
        d2 = ((xs - cx_f * w) / (rx_f * w)) ** 2 + ((ys - cy_f * h) / (ry_f * h)) ** 2
        m = np.clip((1.15 - d2) * 2.5, 0.0, 1.0)
        lid_mask = np.maximum(lid_mask, m)

    lid_mask[beak_protect] = 0.0
    orig_rgb = out[:, :, :3].astype(np.float32)
    out[:, :, :3] = np.clip(orig_rgb * (1.0 - lid_mask[:, :, None]) + lid_rgb * lid_mask[:, :, None], 0, 255).astype(np.uint8)

    pil_img = Image.fromarray(out)
    draw = ImageDraw.Draw(pil_img)
    for cx_f, cy_f, rx_f, ry_f in eyes:
        cx, cy = int(cx_f * w), int(cy_f * h)
        ew, eh = int(rx_f * w * 1.45), int(ry_f * h * 0.95)
        draw.arc([cx - ew // 2, cy - eh // 3, cx + ew // 2, cy + (eh * 2) // 3],
                 start=15, end=165, fill=(18, 44, 78, 240), width=max(5, int(w * 0.009)))
    res = np.array(pil_img)
    res[beak_protect] = base_rgba[beak_protect]
    return res


def make_talk_frame(base_rgba: np.ndarray, openness: float) -> np.ndarray:
    """Animate lower mouth/chin opening smoothly while keeping the orange upper beak 100% intact."""
    h, w = base_rgba.shape[:2]
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)

    hsv = cv2.cvtColor(base_rgba[:, :, :3], cv2.COLOR_RGB2HSV)
    orange_beak = (
        (hsv[:, :, 0] >= 8) & (hsv[:, :, 0] <= 26) & (hsv[:, :, 1] > 100) & (hsv[:, :, 2] > 100)
        & (ys > h * 0.38) & (ys < h * 0.56) & (xs > w * 0.40) & (xs < w * 0.58)
    )
    upper_beak = orange_beak & (ys < h * 0.486)

    cx = w * 0.485
    cy = h * 0.515
    rx = w * 0.068
    ry = h * 0.048
    dist2 = ((xs - cx) / rx) ** 2 + ((ys - cy) / ry) ** 2
    below_upper = np.clip((ys - h * 0.482) / (h * 0.015), 0.0, 1.0)
    weight = np.exp(-2.0 * dist2) * below_upper * (dist2 < 1.5)

    shift_y = h * 0.024 * openness
    moved = cv2.remap(base_rgba, xs, ys - shift_y * weight, interpolation=cv2.INTER_LINEAR,
                      borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))

    mouth_cx = w * 0.485
    mouth_cy = h * (0.498 + 0.007 * openness)
    mrx = w * 0.036
    mry = h * (0.010 + 0.012 * openness)
    m_dist = ((xs - mouth_cx) / mrx) ** 2 + ((ys - mouth_cy) / mry) ** 2
    mouth_mask = np.clip((1.0 - m_dist) * 2.5, 0.0, 1.0) * (ys > h * 0.486) * (~upper_beak)

    rgb = moved[:, :, :3].astype(np.float32)
    mouth_color = np.array([62.0, 18.0, 24.0], dtype=np.float32)
    rgb = rgb * (1.0 - 0.82 * mouth_mask[:, :, None]) + mouth_color * (0.82 * mouth_mask[:, :, None])
    moved[:, :, :3] = np.clip(rgb, 0, 255).astype(np.uint8)

    upper_beak_dilated = cv2.dilate(upper_beak.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    moved[upper_beak_dilated] = base_rgba[upper_beak_dilated]
    return moved


def extract_fluffy_wing(base_rgba: np.ndarray, side: str) -> Image.Image:
    """Create a realistic fluffy feather winglet sampled directly from the bird's own fur."""
    h, w = base_rgba.shape[:2]
    if side == "left":
        patch = base_rgba[int(h * 0.40):int(h * 0.64), int(w * 0.14):int(w * 0.34)].copy()
    else:
        patch = base_rgba[int(h * 0.40):int(h * 0.64), int(w * 0.66):int(w * 0.86)].copy()

    ph, pw = patch.shape[:2]
    ys, xs = np.mgrid[0:ph, 0:pw].astype(np.float32)
    cx, cy = (pw * 0.52, ph * 0.52)
    d = np.sqrt(((xs - cx) / (pw * 0.46)) ** 2 + ((ys - cy) / (ph * 0.44)) ** 2)
    wing_alpha = np.clip((1.0 - d) * 2.6, 0.0, 1.0)
    patch[:, :, 3] = np.clip(patch[:, :, 3].astype(np.float32) * wing_alpha, 0, 255).astype(np.uint8)
    return Image.fromarray(patch)


def make_fly_frame(base_rgba: np.ndarray, phase: int) -> np.ndarray:
    """Create playful flying frame with textured fluffy wings flapping from the body."""
    pil = Image.fromarray(base_rgba)
    w, h = pil.size
    left_wing = extract_fluffy_wing(base_rgba, "left")
    right_wing = extract_fluffy_wing(base_rgba, "right")

    configs = [
        (0.97, 1.03, -5, -28, 28, -20),
        (1.01, 0.99, -2, -6, 6, -6),
        (1.05, 0.95, 2, 24, -24, 12),
    ]
    sx, sy, body_ang, lw_ang, rw_ang, wy_off = configs[phase % 3]
    nw, nh = int(w * sx), int(h * sy)
    body_scaled = pil.resize((nw, nh), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (w + 48, h + 36), (0, 0, 0, 0))
    bx = (canvas.width - nw) // 2
    by = (canvas.height - nh) // 2 + (-5 if phase == 0 else (0 if phase == 1 else 4))

    lw_rot = left_wing.rotate(lw_ang, resample=Image.Resampling.BICUBIC, expand=True)
    rw_rot = right_wing.rotate(rw_ang, resample=Image.Resampling.BICUBIC, expand=True)

    ly = by + int(nh * 0.40) + wy_off
    ry = by + int(nh * 0.40) + wy_off
    canvas.alpha_composite(lw_rot, (max(0, bx - int(lw_rot.width * 0.38)), max(0, ly)))
    canvas.alpha_composite(rw_rot, (min(canvas.width - rw_rot.width, bx + nw - int(rw_rot.width * 0.62)), max(0, ry)))

    canvas.alpha_composite(body_scaled, (bx, by))
    rotated = canvas.rotate(body_ang, resample=Image.Resampling.BICUBIC, expand=False)
    return np.array(rotated)


def make_smile_frame(base_rgba: np.ndarray, big_laugh: bool = False) -> np.ndarray:
    """Add warm rosy cheeks, joyful squinting smile eyes, and upturned happy beak."""
    out = base_rgba.copy()
    h, w = out.shape[:2]
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)

    # 1. Add soft rosy pink blush on both cheeks below the eyes
    rgb = out[:, :, :3].astype(np.float32)
    blush_color = np.array([255.0, 128.0, 155.0], dtype=np.float32)
    for cx_f, cy_f in [(0.34, 0.49), (0.61, 0.49)]:
        d2 = ((xs - cx_f * w) / (0.055 * w)) ** 2 + ((ys - cy_f * h) / (0.036 * h)) ** 2
        blush_w = np.exp(-1.8 * d2) * 0.42
        rgb = rgb * (1.0 - blush_w[:, :, None]) + blush_color * blush_w[:, :, None]
    out[:, :, :3] = np.clip(rgb, 0, 255).astype(np.uint8)

    # 2. If big_laugh, make joyful upward-curved ^ ^ eyes + open happy smile mouth
    if big_laugh:
        brow = out[int(h * 0.22):int(h * 0.28), int(w * 0.36):int(w * 0.60), :3]
        lid_rgb = np.median(brow.reshape(-1, 3), axis=0).astype(np.float32)
        hsv = cv2.cvtColor(out[:, :, :3], cv2.COLOR_RGB2HSV)
        orange_beak = (
            (hsv[:, :, 0] >= 8) & (hsv[:, :, 0] <= 25) & (hsv[:, :, 1] > 120) & (hsv[:, :, 2] > 120)
            & (ys > int(h * 0.39)) & (ys < int(h * 0.54)) & (xs > int(w * 0.435)) & (xs < int(w * 0.535))
        )
        beak_protect = cv2.dilate(orange_beak.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0

        eyes = [(0.392, 0.388, 0.088, 0.068), (0.556, 0.388, 0.088, 0.068)]
        lid_mask = np.zeros((h, w), dtype=np.float32)
        for cx_f, cy_f, rx_f, ry_f in eyes:
            d2 = ((xs - cx_f * w) / (rx_f * w)) ** 2 + ((ys - cy_f * h) / (ry_f * h)) ** 2
            lid_mask = np.maximum(lid_mask, np.clip((1.15 - d2) * 2.5, 0.0, 1.0))
        lid_mask[beak_protect] = 0.0
        cur_rgb = out[:, :, :3].astype(np.float32)
        out[:, :, :3] = np.clip(cur_rgb * (1.0 - lid_mask[:, :, None]) + lid_rgb * lid_mask[:, :, None], 0, 255).astype(np.uint8)

        pil_img = Image.fromarray(out)
        draw = ImageDraw.Draw(pil_img)
        for cx_f, cy_f, rx_f, ry_f in eyes:
            cx, cy = int(cx_f * w), int(cy_f * h)
            ew, eh = int(rx_f * w * 1.35), int(ry_f * h * 0.95)
            # Happy upward ^ ^ arcs!
            draw.arc([cx - ew // 2, cy - eh // 3, cx + ew // 2, cy + eh],
                     start=195, end=345, fill=(18, 44, 78, 245), width=max(6, int(w * 0.011)))
        out = np.array(pil_img)
        out[beak_protect] = base_rgba[beak_protect]
        out = make_talk_frame(out, 0.75)
    else:
        # Gentle warm smile: raise lower cheek subtly under eyes + bright eye sparkles
        pil_img = Image.fromarray(out)
        draw = ImageDraw.Draw(pil_img)
        for sx_f, sy_f in [(0.415, 0.372), (0.562, 0.372)]:
            sx, sy = int(sx_f * w), int(sy_f * h)
            r = max(4, int(w * 0.011))
            draw.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 255, 255, 245))
        out = np.array(pil_img)

    return out


def make_curious_frame(base_rgba: np.ndarray) -> np.ndarray:
    """Cute listening/curious expression: slight head tilt + bright sparkling eyes."""
    pil = Image.fromarray(make_smile_frame(base_rgba, big_laugh=False))
    return np.array(pil.rotate(6, resample=Image.Resampling.BICUBIC, expand=False))


def make_alert_frame(base_rgba: np.ndarray) -> np.ndarray:
    """Classic Angry Birds fierce/cute V-shaped eyebrows + puffed cheeks for distraction guard & pokes."""
    out = base_rgba.copy()
    h, w = out.shape[:2]
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)

    # Warm puffed grumpy cheek blush
    rgb = out[:, :, :3].astype(np.float32)
    blush = np.array([255.0, 100.0, 100.0], dtype=np.float32)
    for cx_f, cy_f in [(0.34, 0.49), (0.61, 0.49)]:
        d2 = ((xs - cx_f * w) / (0.055 * w)) ** 2 + ((ys - cy_f * h) / (0.036 * h)) ** 2
        w_b = np.exp(-1.8 * d2) * 0.38
        rgb = rgb * (1.0 - w_b[:, :, None]) + blush * w_b[:, :, None]
    out[:, :, :3] = np.clip(rgb, 0, 255).astype(np.uint8)

    pil = Image.fromarray(out)
    draw = ImageDraw.Draw(pil)
    # Bold Angry Birds V-shaped eyebrows
    bw = max(9, int(w * 0.022))
    draw.line([int(w * 0.29), int(h * 0.28), int(w * 0.45), int(h * 0.355)], fill=(15, 22, 34, 248), width=bw)
    draw.line([int(w * 0.66), int(h * 0.28), int(w * 0.50), int(h * 0.355)], fill=(15, 22, 34, 248), width=bw)
    return np.array(pil)


def make_sleep_frame(base_rgba: np.ndarray, z_phase: int = 0) -> np.ndarray:
    """Cozy sleeping Mochi with peaceful closed eyes and soft floating Zzz."""
    closed = make_blink_frame(base_rgba)
    pil = Image.fromarray(closed)
    w, h = pil.size
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    canvas.alpha_composite(pil, (0, 0))
    draw = ImageDraw.Draw(canvas)

    # Draw soft floating 'Z' letters at top right
    offsets = [(int(w * 0.72), int(h * 0.22), 18), (int(w * 0.80), int(h * 0.14), 14)]
    if z_phase % 2 == 1:
        offsets = [(int(w * 0.74), int(h * 0.18), 18), (int(w * 0.83), int(h * 0.10), 14)]
    for zx, zy, sz in offsets:
        lw = max(3, sz // 5)
        draw.line([zx, zy, zx + sz, zy], fill=(225, 244, 255, 235), width=lw)
        draw.line([zx + sz, zy, zx, zy + sz], fill=(225, 244, 255, 235), width=lw)
        draw.line([zx, zy + sz, zx + sz, zy + sz], fill=(225, 244, 255, 235), width=lw)
    return np.array(canvas)


def make_sad_frame(base_rgba: np.ndarray) -> np.ndarray:
    """Cute sad/puppy-eyes Mochi with droopy brows, watery eye shine, and downturned beak."""
    out = base_rgba.copy()
    h, w = out.shape[:2]
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)

    cx, cy = w * 0.485, h * 0.505
    d2 = ((xs - cx) / (w * 0.055)) ** 2 + ((ys - cy) / (h * 0.04)) ** 2
    wt = np.exp(-2.0 * d2) * (ys > h * 0.475)
    out = cv2.remap(out, xs, ys - h * 0.012 * wt, interpolation=cv2.INTER_LINEAR,
                    borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))

    pil = Image.fromarray(out)
    draw = ImageDraw.Draw(pil)
    bw = max(7, int(w * 0.016))
    draw.line([int(w * 0.30), int(h * 0.345), int(w * 0.43), int(h * 0.295)], fill=(20, 40, 72, 235), width=bw)
    draw.line([int(w * 0.65), int(h * 0.345), int(w * 0.52), int(h * 0.295)], fill=(20, 40, 72, 235), width=bw)
    for tx_f, ty_f in [(0.39, 0.435), (0.555, 0.435)]:
        tx, ty = int(tx_f * w), int(ty_f * h)
        r = max(5, int(w * 0.014))
        draw.ellipse([tx - r, ty - r // 2, tx + r, ty + r // 2], fill=(185, 235, 255, 210))
    return np.array(pil)


def make_study_frame(base_rgba: np.ndarray) -> np.ndarray:
    """Cute studious Mochi wearing round smart glasses for Study/Pomodoro Mode."""
    out = make_smile_frame(base_rgba, big_laugh=False)
    h, w = out.shape[:2]
    pil = Image.fromarray(out)
    draw = ImageDraw.Draw(pil)
    rw = max(5, int(w * 0.011))
    frame_col = (35, 45, 65, 245)
    # Left & right round glasses lenses + bridge
    l_box = [int(w * 0.305), int(h * 0.320), int(w * 0.465), int(h * 0.462)]
    r_box = [int(w * 0.495), int(h * 0.320), int(w * 0.655), int(h * 0.462)]
    draw.ellipse(l_box, outline=frame_col, width=rw)
    draw.ellipse(r_box, outline=frame_col, width=rw)
    draw.arc([int(w * 0.455), int(h * 0.375), int(w * 0.505), int(h * 0.415)], start=180, end=360, fill=frame_col, width=rw)
    return np.array(pil)


def make_eat_frame(base_rgba: np.ndarray) -> np.ndarray:
    """Happy munching Mochi with joyful eyes and open beak for Feed Mochi."""
    return make_smile_frame(base_rgba, big_laugh=True)


def make_heart_frame(base_rgba: np.ndarray) -> np.ndarray:
    """Mochi with sparkling starry eyes holding a cute red heart."""
    out = make_smile_frame(base_rgba, big_laugh=False)
    h, w = out.shape[:2]
    pil = Image.fromarray(out)
    draw = ImageDraw.Draw(pil)
    # Sparkling star-shaped eye highlights
    for sx_f, sy_f in [(0.402, 0.390), (0.548, 0.390)]:
        sx, sy = int(sx_f * w), int(sy_f * h)
        r = max(6, int(w * 0.015))
        draw.line([sx - r, sy, sx + r, sy], fill=(255, 255, 255, 250), width=max(3, r // 2))
        draw.line([sx, sy - r, sx, sy + r], fill=(255, 255, 255, 250), width=max(3, r // 2))

    # Draw a plump red heart in front of Mochi's belly
    hx, hy = int(w * 0.50), int(h * 0.66)
    hr = int(w * 0.115)
    heart_col = (244, 63, 94, 250)
    outline_col = (190, 18, 60, 255)
    draw.ellipse([hx - hr, hy - hr, hx, hy], fill=heart_col, outline=outline_col, width=2)
    draw.ellipse([hx, hy - hr, hx + hr, hy], fill=heart_col, outline=outline_col, width=2)
    draw.polygon([(hx - hr, hy - hr // 4), (hx + hr, hy - hr // 4), (hx, hy + int(hr * 1.15))], fill=heart_col)
    draw.ellipse([hx - int(hr * 0.65), hy - int(hr * 0.72), hx - int(hr * 0.32), hy - int(hr * 0.40)], fill=(255, 190, 205, 210))
    return np.array(pil)


def _load_prop_rgba(name: str) -> Optional[Image.Image]:
    prop_path = Path(__file__).resolve().parent / "assets" / "props" / f"{name}.png"
    if prop_path.exists():
        return Image.open(prop_path).convert("RGBA")
    return None


def make_headphones_frame(base_rgba: np.ndarray) -> np.ndarray:
    """Cool music Mochi wearing the custom dark studio headphones cleanly framing its face."""
    out = make_smile_frame(base_rgba, big_laugh=False)
    h, w = out.shape[:2]
    pil = Image.fromarray(out)

    hp = _load_prop_rgba("headphones")
    if hp is not None:
        hw, hh = hp.size
        # Extract top headband arch (upper 48%) and fit cleanly over Mochi's head
        band = hp.crop((0, 0, hw, int(hh * 0.48)))
        bw_fit = max(48, int(w * 0.66))
        bh_fit = max(28, int(h * 0.24))
        band_fit = band.resize((bw_fit, bh_fit), Image.Resampling.LANCZOS)
        pil.alpha_composite(band_fit, (int(w * 0.49) - bw_fit // 2, int(h * 0.14)))

        # Place sleek outer earcups hugging Mochi's left and right cheeks without covering eyes/beak
        r_cup = hp.crop((int(hw * 0.48), int(hh * 0.42), hw, hh))
        cup_w = max(24, int(w * 0.19))
        cup_h = max(32, int(h * 0.23))
        r_fit = r_cup.resize((cup_w, cup_h), Image.Resampling.LANCZOS).rotate(10, expand=True, resample=Image.Resampling.BICUBIC)
        l_fit = r_cup.transpose(Image.Transpose.FLIP_LEFT_RIGHT).resize((cup_w, cup_h), Image.Resampling.LANCZOS).rotate(-10, expand=True, resample=Image.Resampling.BICUBIC)

        pil.alpha_composite(l_fit, (max(0, int(w * 0.14)), int(h * 0.30)))
        pil.alpha_composite(r_fit, (min(w - r_fit.width, int(w * 0.67)), int(h * 0.30)))
    else:
        draw = ImageDraw.Draw(pil)
        band_w = max(8, int(w * 0.022))
        draw.arc([int(w * 0.21), int(h * 0.17), int(w * 0.76), int(h * 0.58)], start=190, end=350, fill=(30, 41, 59, 250), width=band_w)

    draw = ImageDraw.Draw(pil)
    # Cute white music notes on left & right
    for nx_f, ny_f in [(0.11, 0.20), (0.84, 0.18)]:
        nx, ny = int(nx_f * w), int(ny_f * h)
        draw.ellipse([nx, ny + 14, nx + 14, ny + 26], fill=(248, 250, 252, 240))
        draw.line([nx + 12, ny + 18, nx + 12, ny - 6], fill=(248, 250, 252, 240), width=4)
        draw.line([nx + 12, ny - 6, nx + 24, ny], fill=(248, 250, 252, 240), width=5)
    return np.array(pil)


def make_guitar_frame(base_rgba: np.ndarray) -> np.ndarray:
    """Joyful Mochi rocking the custom black electric guitar."""
    out = make_smile_frame(base_rgba, big_laugh=True)
    h, w = out.shape[:2]
    pil = Image.fromarray(out)
    gt = _load_prop_rgba("guitar")
    if gt is not None:
        gt_w = max(48, int(w * 0.66))
        gt_h = max(44, int(gt_w * gt.height / gt.width))
        gt_fit = gt.resize((gt_w, gt_h), Image.Resampling.LANCZOS)
        px = max(0, min(w - gt_w, int(w * 0.54) - gt_w // 2))
        py = max(0, min(h - gt_h, int(h * 0.72) - gt_h // 2))
        pil.alpha_composite(gt_fit, (px, py))
    return np.array(pil)


def make_football_frame(base_rgba: np.ndarray) -> np.ndarray:
    """Sporty Mochi playing with the custom classic soccer/football."""
    out = make_smile_frame(base_rgba, big_laugh=False)
    h, w = out.shape[:2]
    pil = Image.fromarray(out)
    fb = _load_prop_rgba("football")
    if fb is not None:
        fd = max(36, int(w * 0.25))
        fb_fit = fb.resize((fd, fd), Image.Resampling.LANCZOS)
        px = max(0, int(w * 0.14))
        py = max(0, min(h - fd, int(h * 0.72)))
        pil.alpha_composite(fb_fit, (px, py))
    else:
        draw = ImageDraw.Draw(pil)
        fx, fy = int(w * 0.25), int(h * 0.84)
        fr = int(w * 0.105)
        draw.ellipse([fx - fr, fy - fr, fx + fr, fy + fr], fill=(248, 250, 252, 255), outline=(15, 23, 42, 255), width=4)
    return np.array(pil)


def make_water_frame(base_rgba: np.ndarray) -> np.ndarray:
    """Mochi sipping from the custom lavender tumbler with a straw."""
    out = make_smile_frame(base_rgba, big_laugh=False)
    h, w = out.shape[:2]
    pil = Image.fromarray(out)
    tm = _load_prop_rgba("tumbler")
    if tm is not None:
        tm_h = max(48, int(h * 0.44))
        tm_w = max(24, int(tm_h * tm.width / tm.height))
        tm_fit = tm.resize((tm_w, tm_h), Image.Resampling.LANCZOS)
        # Align straw tip (~65% width, top edge) right at Mochi's beak
        px = max(0, min(w - tm_w, int(w * 0.49) - int(tm_w * 0.65)))
        py = max(0, min(h - tm_h, int(h * 0.48)))
        pil.alpha_composite(tm_fit, (px, py))
    return np.array(pil)


def make_back_base(base_rgba: np.ndarray) -> np.ndarray:
    """Create smooth back-of-head and body feathers (without tail yet) matching exact color & fluff."""
    out = base_rgba.copy()
    h, w = out.shape[:2]
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)

    # Sample smooth downward-flowing body feathers from lower-mid chest without vertical flip
    chest_patch = out[int(h * 0.56):int(h * 0.82), int(w * 0.25):int(w * 0.75)].copy()
    face_patch = cv2.GaussianBlur(cv2.resize(chest_patch, (w, h), interpolation=cv2.INTER_CUBIC), (7, 7), 1.8)

    d2 = ((xs - 0.49 * w) / (0.24 * w)) ** 2 + ((ys - 0.41 * h) / (0.17 * h)) ** 2
    face_mask = np.clip((1.12 - d2) * 2.2, 0.0, 1.0)
    hsv = cv2.cvtColor(out[:, :, :3], cv2.COLOR_RGB2HSV)
    orange_face = (hsv[:, :, 0] >= 5) & (hsv[:, :, 0] <= 28) & (hsv[:, :, 1] > 75) & (ys > h * 0.34) & (ys < h * 0.58)
    face_mask = np.maximum(face_mask, cv2.GaussianBlur(orange_face.astype(np.float32), (11, 11), 3.0))
    face_mask = np.clip(face_mask, 0.0, 1.0)

    rgb_orig = out[:, :, :3].astype(np.float32)
    rgb_patch = face_patch[:, :, :3].astype(np.float32)
    out[:, :, :3] = np.clip(rgb_orig * (1.0 - face_mask[:, :, None]) + rgb_patch * face_mask[:, :, None], 0, 255).astype(np.uint8)

    # Soften front toes slightly when viewed from behind
    toe_band = (ys > h * 0.90) & orange_face
    out[toe_band, 3] = (out[toe_band, 3].astype(np.float32) * 0.35).astype(np.uint8)
    return out


def make_back_frame(base_rgba: np.ndarray) -> np.ndarray:
    """Create Mochi's full back view using its own exact feathers plus a cute centered fluffy tail."""
    out = make_back_base(base_rgba)
    h, w = out.shape[:2]

    crest_src = base_rgba[int(h * 0.04):int(h * 0.27), int(w * 0.36):int(w * 0.62)].copy()
    ch, cw = crest_src.shape[:2]
    cys, cxs = np.mgrid[0:ch, 0:cw].astype(np.float32)
    tail_d = np.sqrt(((cxs - cw * 0.50) / (cw * 0.46)) ** 2 + ((cys - ch * 0.55) / (ch * 0.45)) ** 2)
    tail_alpha_m = np.clip((1.05 - tail_d) * 2.4, 0.0, 1.0)
    crest_src[:, :, 3] = np.clip(crest_src[:, :, 3].astype(np.float32) * tail_alpha_m, 0, 255).astype(np.uint8)

    tail_pil = Image.fromarray(crest_src).resize((int(w * 0.26), int(h * 0.22)), Image.Resampling.LANCZOS)
    tail_rot = tail_pil.rotate(-14, resample=Image.Resampling.BICUBIC, expand=True)

    back_pil = Image.fromarray(out)
    tx = int(w * 0.50) - tail_rot.width // 2 + int(w * 0.02)
    ty = int(h * 0.72)
    shadow = tail_rot.copy()
    s_arr = np.array(shadow)
    s_arr[:, :, :3] = (s_arr[:, :, :3].astype(np.float32) * 0.42).astype(np.uint8)
    s_arr[:, :, 3] = (s_arr[:, :, 3].astype(np.float32) * 0.55).astype(np.uint8)
    back_pil.alpha_composite(Image.fromarray(s_arr), (tx - 3, ty + 5))
    back_pil.alpha_composite(tail_rot, (tx, ty))
    return np.array(back_pil)


def make_turn_frames(front_pil: Image.Image, back_base_pil: Image.Image, back_tail_pil: Image.Image) -> list[np.ndarray]:
    """Generate 8 horizontal 360-degree turntable spin frames showing front, sides (with single side tail), and back."""
    w, h = front_pil.size
    frames: list[np.ndarray] = []

    def _side_frame(tail_on_left: bool) -> np.ndarray:
        body = back_base_pil.resize((int(w * 0.74), h), Image.Resampling.LANCZOS)
        canvas = Image.new("RGBA", (w + 26, h), (0, 0, 0, 0))
        bx = (canvas.width - body.width) // 2
        f_arr = np.array(front_pil)
        fh, fw = f_arr.shape[:2]
        tuft = f_arr[int(fh * 0.04):int(fh * 0.24), int(fw * 0.38):int(fw * 0.60)].copy()
        th, tw = tuft.shape[:2]
        tys, txs = np.mgrid[0:th, 0:tw].astype(np.float32)
        td = np.sqrt(((txs - tw * 0.5) / (tw * 0.48)) ** 2 + ((tys - th * 0.5) / (th * 0.48)) ** 2)
        tuft[:, :, 3] = np.clip(tuft[:, :, 3].astype(np.float32) * np.clip((1.05 - td) * 2.4, 0, 1), 0, 255).astype(np.uint8)
        t_pil = Image.fromarray(tuft).resize((int(w * 0.22), int(h * 0.16)), Image.Resampling.LANCZOS)
        t_rot = t_pil.rotate(65 if tail_on_left else -65, resample=Image.Resampling.BICUBIC, expand=True)
        tx = max(0, bx - int(t_rot.width * 0.42)) if tail_on_left else min(canvas.width - t_rot.width, bx + body.width - int(t_rot.width * 0.58))
        ty = int(h * 0.70)
        canvas.alpha_composite(t_rot, (tx, ty))
        canvas.alpha_composite(body, (bx, 0))
        return np.array(canvas)

    frames.append(np.array(front_pil))                                                        # 0°
    frames.append(np.array(front_pil.resize((int(w * 0.80), h), Image.Resampling.LANCZOS)))   # 45°
    frames.append(_side_frame(tail_on_left=True))                                             # 90°
    frames.append(np.array(back_tail_pil.resize((int(w * 0.84), h), Image.Resampling.LANCZOS)))    # 135°
    frames.append(np.array(back_tail_pil))                                                         # 180°
    frames.append(np.array(back_tail_pil.transpose(Image.Transpose.FLIP_LEFT_RIGHT).resize((int(w * 0.84), h), Image.Resampling.LANCZOS)))  # 225°
    frames.append(_side_frame(tail_on_left=False))                                            # 270°
    frames.append(np.array(front_pil.transpose(Image.Transpose.FLIP_LEFT_RIGHT).resize((int(w * 0.80), h), Image.Resampling.LANCZOS))) # 315°
    return frames


def make_sneeze_frame(base_rgba: np.ndarray) -> np.ndarray:
    """Cute scrunched-eyes sneeze expression."""
    out = make_blink_frame(base_rgba)
    pil = Image.fromarray(out)
    w, h = pil.size
    return np.array(pil.rotate(-10, resample=Image.Resampling.BICUBIC, expand=False))


def make_stretch_frame(base_rgba: np.ndarray) -> np.ndarray:
    """Tall cozy stretch animation frame."""
    pil = Image.fromarray(make_blink_frame(base_rgba))
    w, h = pil.size
    return np.array(pil.resize((int(w * 0.90), int(h * 1.09)), Image.Resampling.LANCZOS))


def make_wave_frame(base_rgba: np.ndarray, phase: int) -> np.ndarray:
    """Create cheerful greeting frame where Mochi smiles warmly and raises its right wing to wave."""
    smiling = make_smile_frame(base_rgba, big_laugh=(phase % 2 == 1))
    pil = Image.fromarray(smiling)
    w, h = pil.size
    right_wing = extract_fluffy_wing(base_rgba, "right")
    wing_big = right_wing.resize((int(right_wing.width * 1.45), int(right_wing.height * 1.35)), Image.Resampling.LANCZOS)

    wing_angle = 32 if phase % 2 == 0 else 58
    body_tilt = -2 if phase % 2 == 0 else -5

    canvas = Image.new("RGBA", (w + 54, h + 40), (0, 0, 0, 0))
    bx = (canvas.width - w) // 2 - 4
    by = (canvas.height - h) // 2 + (-3 if phase % 2 == 0 else -6)

    rw_rot = wing_big.rotate(wing_angle, resample=Image.Resampling.BICUBIC, expand=True)
    wx = min(canvas.width - rw_rot.width, bx + w - int(rw_rot.width * 0.62))
    wy = max(4, by + int(h * 0.24) - (4 if phase % 2 == 0 else 12))

    canvas.alpha_composite(rw_rot, (wx, wy))
    canvas.alpha_composite(pil, (bx, by))
    rotated = canvas.rotate(body_tilt, resample=Image.Resampling.BICUBIC, expand=False)
    return np.array(rotated)


def build_theme_sprites(master_rgba: np.ndarray, out_dir: Path, theme: str, target_size: int = 190) -> None:
    """Generate full sprite set + icon for a specific feather color theme."""
    theme_dir = out_dir / theme
    theme_dir.mkdir(parents=True, exist_ok=True)

    themed_hi = recolor_feathers(master_rgba, theme)
    themed_pil = Image.fromarray(themed_hi)
    themed_pil.save(theme_dir / "bird_master.png")

    icon_canvas = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    thumb = themed_pil.copy()
    thumb.thumbnail((240, 240), Image.Resampling.LANCZOS)
    icon_canvas.paste(thumb, ((256 - thumb.width) // 2, (256 - thumb.height) // 2), thumb)
    icon_canvas.save(theme_dir / "bird.ico", format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])

    aspect = themed_hi.shape[1] / themed_hi.shape[0]
    bw = int(target_size * aspect)
    bh = target_size
    base_pil = themed_pil.resize((bw, bh), Image.Resampling.LANCZOS)
    base = np.array(base_pil)

    canvas_w = bw + 60
    canvas_h = bh + 48

    def save_centered(arr: np.ndarray, name: str, dy: int = 0) -> None:
        im = Image.fromarray(arr)
        canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        cx = (canvas_w - im.width) // 2
        cy = (canvas_h - im.height) // 2 + dy
        canvas.paste(im, (cx, cy), im)
        canvas.save(theme_dir / name)

    save_centered(base, "idle_0.png", dy=0)
    save_centered(np.array(base_pil.resize((int(bw * 1.02), int(bh * 0.98)), Image.Resampling.LANCZOS)), "idle_1.png", dy=2)
    save_centered(np.array(base_pil.resize((int(bw * 0.99), int(bh * 1.02)), Image.Resampling.LANCZOS)), "idle_2.png", dy=-2)

    blink_hi = make_blink_frame(themed_hi)
    save_centered(np.array(Image.fromarray(blink_hi).resize((bw, bh), Image.Resampling.LANCZOS)), "blink.png", dy=0)

    talk1_hi = make_talk_frame(themed_hi, 0.55)
    talk2_hi = make_talk_frame(themed_hi, 1.0)
    save_centered(np.array(Image.fromarray(talk1_hi).resize((bw, bh), Image.Resampling.LANCZOS)), "talk_1.png", dy=-1)
    save_centered(np.array(Image.fromarray(talk2_hi).resize((bw, bh), Image.Resampling.LANCZOS)), "talk_2.png", dy=-2)

    for idx in range(3):
        save_centered(make_fly_frame(base, idx), f"fly_{idx}.png", dy=0)

    for idx in range(2):
        save_centered(make_wave_frame(base, idx), f"wave_{idx}.png", dy=0)

    smile_hi = make_smile_frame(themed_hi, big_laugh=False)
    save_centered(np.array(Image.fromarray(smile_hi).resize((bw, bh), Image.Resampling.LANCZOS)), "smile.png", dy=-2)

    laugh_hi = make_smile_frame(themed_hi, big_laugh=True)
    save_centered(np.array(Image.fromarray(laugh_hi).resize((bw, bh), Image.Resampling.LANCZOS)), "laugh.png", dy=-5)

    curious_hi = make_curious_frame(themed_hi)
    save_centered(np.array(Image.fromarray(curious_hi).resize((bw, bh), Image.Resampling.LANCZOS)), "curious.png", dy=-1)

    alert_hi = make_alert_frame(themed_hi)
    save_centered(np.array(Image.fromarray(alert_hi).resize((bw, bh), Image.Resampling.LANCZOS)), "alert.png", dy=0)

    sleep0_hi = make_sleep_frame(themed_hi, 0)
    sleep1_hi = make_sleep_frame(themed_hi, 1)
    save_centered(np.array(Image.fromarray(sleep0_hi).resize((bw, bh), Image.Resampling.LANCZOS)), "sleep_0.png", dy=3)
    save_centered(np.array(Image.fromarray(sleep1_hi).resize((bw, bh), Image.Resampling.LANCZOS)), "sleep_1.png", dy=5)

    sad_hi = make_sad_frame(themed_hi)
    save_centered(np.array(Image.fromarray(sad_hi).resize((bw, bh), Image.Resampling.LANCZOS)), "sad.png", dy=2)

    study_hi = make_study_frame(themed_hi)
    save_centered(np.array(Image.fromarray(study_hi).resize((bw, bh), Image.Resampling.LANCZOS)), "study.png", dy=-1)

    eat_hi = make_eat_frame(themed_hi)
    save_centered(np.array(Image.fromarray(eat_hi).resize((bw, bh), Image.Resampling.LANCZOS)), "eat.png", dy=-3)

    for name, fn, dy in [
        ("heart", make_heart_frame, -2),
        ("headphones", make_headphones_frame, 0),
        ("guitar", make_guitar_frame, -2),
        ("football", make_football_frame, -2),
        ("water", make_water_frame, 0),
        ("sneeze", make_sneeze_frame, -4),
    ]:
        arr_hi = fn(themed_hi)
        save_centered(np.array(Image.fromarray(arr_hi).resize((bw, bh), Image.Resampling.LANCZOS)), f"{name}.png", dy=dy)

    stretch_lo = np.array(Image.fromarray(make_stretch_frame(themed_hi)).resize((int(bw * 0.90), int(bh * 1.09)), Image.Resampling.LANCZOS))
    save_centered(stretch_lo, "stretch.png", dy=-4)

    # Horizontal 360-degree turntable spin frames (front -> side -> back with tail -> side -> front)
    back_base_lo_pil = Image.fromarray(make_back_base(themed_hi)).resize((bw, bh), Image.Resampling.LANCZOS)
    back_hi = make_back_frame(themed_hi)
    back_lo_pil = Image.fromarray(back_hi).resize((bw, bh), Image.Resampling.LANCZOS)
    save_centered(np.array(back_lo_pil), "back.png", dy=0)

    for idx, arr in enumerate(make_turn_frames(base_pil, back_base_lo_pil, back_lo_pil)):
        save_centered(arr, f"turn_{idx}.png", dy=-2 if idx % 2 == 1 else 0)

    happy_pil = ImageEnhance.Brightness(Image.fromarray(smile_hi).resize((bw, bh), Image.Resampling.LANCZOS)).enhance(1.04)
    happy_arr = np.array(happy_pil.resize((int(bw * 1.04), int(bh * 0.96)), Image.Resampling.LANCZOS))
    save_centered(happy_arr, "happy.png", dy=-5)


def build_all_sprites(src_image: Path, out_dir: Path, target_size: int = 190) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    img_bgr = cv2.imread(str(src_image))
    if img_bgr is None:
        raise FileNotFoundError(f"Could not read image: {src_image}")

    rgba_full = remove_background_clean(img_bgr)
    cropped = crop_to_content(rgba_full, pad=16)

    for theme in COLOR_THEMES:
        build_theme_sprites(cropped, out_dir, theme, target_size=target_size)

    # Also copy default blue bird.ico to out_dir root for desktop shortcut stability
    (out_dir / "blue" / "bird.ico").replace(out_dir / "bird.ico") if False else None
    import shutil
    shutil.copy2(out_dir / "blue" / "bird.ico", out_dir / "bird.ico")
    print(f"Generated sprites for themes {list(COLOR_THEMES)} in {out_dir}")


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    build_all_sprites(root / "assets" / "original.jpg", root / "assets" / "sprites")
