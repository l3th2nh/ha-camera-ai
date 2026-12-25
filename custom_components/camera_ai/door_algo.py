"""Thuật toán nhận diện đóng/mở cửa cuốn — THUẦN numpy/Pillow (không phụ thuộc HA → chạy thử/mô phỏng được).

Mỗi khung:
  1. `rectify`: nắn tứ giác cửa (ảnh 1280x720) thành chữ nhật RW×RH; `features` lấy dải hàng `band`.
  2. `features`: ảnh xám làm mờ nhẹ, chia cho độ sáng trung bình (bù nắng/râm toàn cục).
  3. So với KHO MẪU "đóng" (nhiều mẫu, nhiều điều kiện sáng) — chọn mẫu giống nhất; mỗi hàng lấy TRUNG VỊ
     theo chiều ngang (người đứng che < nửa cửa không ảnh hưởng). Đếm số hàng khác LIÊN TIẾP từ chân cửa lên
     → `frac` ≈ phần cửa đã mở (cửa cuốn kéo từ dưới lên).
  4. Đổi trạng thái chỉ khi kết quả giữ đủ LÂU (giây, không phải số khung). Khi đóng & khung đứng yên → làm mới
     mẫu gần nhất (trung bình trượt), thỉnh thoảng thêm mẫu mới (điều kiện sáng mới).

v0.5.0 (2026-12-25) — sửa báo nhầm đo trên 10 ngày thật (nhiều lần CẢ 2 CỬA cùng "mở" trong 1 giây = đổi sáng
toàn khung, không phải cửa):
  - `Scene`: theo dõi độ sáng VÙNG TƯỜNG ĐỐI CHỨNG (REF_BOX, không bao giờ bị cửa che). Tường đổi sáng đột ngột
    (đèn gara bật/tắt, đèn xe, camera chỉnh phơi sáng) → ĐÓNG BĂNG mọi cửa vài giây, không kết luận, không học mẫu.
  - Ngày/đêm theo độ bão hoà màu CÓ TRỄ: ảnh hồng ngoại có bão hoà ≈ 0, còn lúc chạng vạng ảnh ngày nhạt màu xuống
    ~5.6 (ngưỡng cũ 6.0 → lật ngày↔đêm liên tục, so nhầm kho mẫu). Đổi chế độ → đóng băng thêm một lúc.
  - Xác nhận theo THỜI GIAN: mở phải giữ `open_s` giây, đóng phải giữ `close_s` giây (chống chập chờn giữa lượt).
  - Tiêu chí ÁNH SÁNG: tỉ lệ sáng (cửa ÷ tường đối chứng) so với lúc đóng — ban ngày cửa mở thì sáng lên (ánh sáng
    ngoài trời lọt vào), ban đêm (IR) thì tối đi (khoảng trống phía ngoài). Đổi sáng toàn khung thì tỉ lệ này ~ giữ nguyên.
    Dùng làm BẰNG CHỨNG BỔ SUNG: hình khác nhiều mà sáng không đổi đúng chiều thì đòi `frac` cao hơn.
  - CHỐNG NHIỄM KHO MẪU (nguyên nhân chính của chập chờn giữa lượt mở): kho "đóng" của v0.4 sau vài tuần chứa đầy ảnh
    CỬA ĐANG MỞ (thấy đường, cây, người, xe) → cửa mở lại "khớp" mẫu đóng → báo đóng giữa chừng, rồi học thêm ảnh mở.
    Nay: chỉ học khi đã đóng ổn định đủ lâu (và cảm biến thật — nếu có — báo đóng); mẫu MỚI phải gần các MẪU GỐC
    (gieo khi người dùng/cảm biến xác nhận đóng); gieo mẫu chỉ khi cảnh đứng yên; cửa có cảm biến thì TỰ DỌN mẫu
    khớp với ảnh lúc cảm biến báo đang mở mà lại khác hẳn số đông.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageFilter

FRAME_W, FRAME_H = 1280, 720
RW, RH = 48, 96
# Ngày/đêm: ảnh IR đen trắng có bão hoà ~0; ảnh ngày lúc chạng vạng xuống ~5. Trễ để không lật qua lại.
NIGHT_SAT_ON = 2.0      # bão hoà < → chuyển sang ĐÊM
NIGHT_SAT_OFF = 4.0     # bão hoà > → chuyển sang NGÀY
# Vùng tường đối chứng trên khung 1280x720 (tường trắng cuối gara, không bị cửa/xe che): x0, y0, x1, y1
REF_BOX = (570, 40, 740, 170)

PARAMS = {
    "feature": "int",    # "int" = độ sáng chuẩn hoá (đã chọn) | "hp" = cấu trúc (thử nghiệm)
    "row_t": 0.10,       # ngưỡng 1 hàng "khác"
    "open_t": 0.10,      # frac ≥ → nghiêng về MỞ
    "close_t": 0.05,     # frac ≤ → nghiêng về ĐÓNG
    "open_s": 6.0,       # giây — "mở" phải giữ liên tục chừng này mới công nhận
    "close_s": 10.0,     # giây — "đóng" phải giữ liên tục chừng này mới công nhận (chống chập chờn giữa lượt mở)
    "strong_t": 0.30,    # frac ≥ → hình khác rõ, không cần bằng chứng ánh sáng
    "lum_t": 0.12,       # |log(tỉ lệ sáng / tỉ lệ lúc đóng)| ≥ → ánh sáng đổi đúng kiểu "cửa mở"
    "alpha": 0.05,       # tốc độ làm mới mẫu khi đang đóng
    "stable_t": 0.025,   # khung "đứng yên" nếu trung vị |khung - khung trước| < ngưỡng
    "bank_max": 30,      # số mẫu tối đa mỗi chế độ sáng
    "bank_every": 1800,  # giây — tối thiểu giữa 2 lần thêm mẫu mới
    "learn_after": 60.0,   # giây — phải ĐÓNG liên tục chừng này mới được làm mới mẫu
    "add_after": 600.0,    # giây — phải ĐÓNG liên tục chừng này mới được thêm mẫu mới
    "anchor_t": 0.35,      # mẫu mới phải có frac ≤ ngưỡng này so với mẫu gốc gần nhất
    "anchor_max": 6,       # số mẫu gốc tối đa mỗi chế độ sáng
    "seed_still": 20.0,    # giây — cảnh phải đứng yên chừng này mới tự gieo mẫu (không có cảm biến)
    "purge_open": 15.0,    # giây — cảm biến báo mở liên tục chừng này mới dọn mẫu nhiễm
    "purge_major": 0.30,   # dọn mẫu j nếu ảnh khớp j (frac ≤ close_t) mà trung vị frac với cả kho ≥ ngưỡng này
}

SCENE = {
    "light_t": 0.05,     # |log(sáng tường / sáng tường trung bình gần đây)| ≥ → coi là đổi sáng toàn khung
    "light_hold": 10.0,  # giây đóng băng sau mỗi lần đổi sáng
    "mode_hold": 20.0,   # giây đóng băng sau khi đổi ngày↔đêm
    "ema": 0.3,          # tốc độ bám độ sáng tường (mỗi khung 2s)
}


def frame_sat(im: Image.Image) -> float:
    small = np.asarray(im.resize((160, 90)).convert("RGB")).astype(np.float32)
    return float((small.max(axis=2) - small.min(axis=2)).mean())


def frame_mode(im: Image.Image) -> str:
    """Giữ cho tương thích (không trễ). Dùng `Scene` để có trễ."""
    return "night" if frame_sat(im) < NIGHT_SAT_ON else "day"


def ref_level(im: Image.Image) -> float:
    if im.size != (FRAME_W, FRAME_H):
        im = im.resize((FRAME_W, FRAME_H))
    return float(np.asarray(im.crop(REF_BOX).convert("L"), dtype=np.float32).mean())


def rectify(im: Image.Image, quad, band=(0.0, 1.0)) -> np.ndarray:
    """Trả ảnh xám uint8 RH×RW đã nắn (cả cửa); `band` áp dụng ở `features`."""
    if im.size != (FRAME_W, FRAME_H):
        im = im.resize((FRAME_W, FRAME_H))
    return np.asarray(im.transform((RW, RH), Image.QUAD, tuple(quad), Image.BILINEAR).convert("L"))


def band_slice(band) -> slice:
    h0 = int(RH * band[0])
    h1 = max(h0 + 4, int(RH * band[1]))
    return slice(h0, h1)


def features(raw: np.ndarray, band=(0.0, 1.0), feature: str | None = None) -> np.ndarray:
    feature = feature or PARAMS["feature"]
    im = Image.fromarray(raw)
    g = np.asarray(im.filter(ImageFilter.GaussianBlur(1))).astype(np.float32)
    if feature == "hp":
        lo = np.asarray(im.filter(ImageFilter.GaussianBlur(4))).astype(np.float32)
        g = g - lo
        g = g / (float(np.std(g)) + 2.0)
    else:
        g = g / (float(g.mean()) + 1.0)
    return g[band_slice(band)]


def lum(raw: np.ndarray, band=(0.0, 1.0)) -> float:
    """Độ sáng trung bình dải đo (chưa chuẩn hoá) — cho tiêu chí ánh sáng."""
    return float(raw[band_slice(band)].mean())


def frac_from_rows(row: np.ndarray, t: float) -> float:
    hit = row > t
    n = miss = 0
    for v in hit[::-1]:          # từ chân cửa lên, cho phép hở 2 hàng
        if v:
            n += 1 + miss
            miss = 0
        else:
            miss += 1
            if miss > 2:
                break
    return n / len(row)


class Scene:
    """Trạng thái chung của khung hình (mọi cửa dùng chung): ngày/đêm có trễ + phát hiện đổi sáng toàn khung."""

    def __init__(self, params: dict | None = None) -> None:
        self.p = {**SCENE, **(params or {})}
        self.mode: str | None = None
        self.ref_ema: float | None = None
        self.frozen_until = 0.0
        self.last_light: float | None = None   # ts lần đổi sáng gần nhất (cho panel/chẩn đoán)
        self.ref = 0.0

    def update(self, sat: float | None, ref: float, ts: float, mode: str | None = None,
               fracs: list[float] | None = None) -> tuple[str, bool]:
        """→ (mode, frozen). `mode` truyền thẳng (mô phỏng) hoặc tính từ `sat` có trễ.

        `fracs` = độ khác của các cửa ở lần đo trước. Mở 1 cửa cũng làm tường sáng/tối theo (ánh sáng ngoài lọt vào),
        nên chỉ coi là ĐỔI SÁNG TOÀN KHUNG khi tường đổi sáng VÀ mọi cửa cùng khác đi (≥ 2 cửa)."""
        p = self.p
        if mode is None:
            if self.mode is None:
                mode = "night" if sat < NIGHT_SAT_ON else "day"
            elif self.mode == "day":
                mode = "night" if sat < NIGHT_SAT_ON else "day"
            else:
                mode = "day" if sat > NIGHT_SAT_OFF else "night"
        if self.mode is not None and mode != self.mode:
            self.frozen_until = max(self.frozen_until, ts + p["mode_hold"])
            self.ref_ema = None
        self.mode = mode
        self.ref = ref
        if self.ref_ema is None:
            self.ref_ema = ref
        else:
            all_doors = fracs is None or len(fracs) < 2 or all(f >= PARAMS["open_t"] for f in fracs)
            if abs(math.log((ref + 1.0) / (self.ref_ema + 1.0))) >= p["light_t"] and all_doors:
                self.frozen_until = max(self.frozen_until, ts + p["light_hold"])
                self.last_light = ts
            self.ref_ema = (1 - p["ema"]) * self.ref_ema + p["ema"] * ref
        return mode, ts < self.frozen_until


class DoorTracker:
    """Trạng thái 1 cửa. `update(g, mode, ts, ...)` → (is_open|None, frac)."""

    def __init__(self, params: dict | None = None) -> None:
        self.p = {**PARAMS, **(params or {})}
        self.bank: dict[str, list[np.ndarray]] = {"day": [], "night": []}
        self.lum_ref: dict[str, float | None] = {"day": None, "night": None}  # tỉ lệ sáng cửa/tường lúc ĐÓNG
        self.anchors: dict[str, list[np.ndarray]] = {"day": [], "night": []}  # mẫu gốc (đã xác nhận đóng)
        self.closed_since: float | None = None     # mốc bắt đầu ĐÓNG liên tục (không phiếu chờ)
        self.still_since: float | None = None      # mốc cảnh bắt đầu đứng yên
        self.sensor_open_since: float | None = None
        self.purged = 0                             # số mẫu nhiễm đã dọn (chẩn đoán)
        self.is_open: bool | None = None
        self.frac = 0.0
        self.lum_dev = 0.0
        self.mode: str | None = None
        self.prev: np.ndarray | None = None
        self.pending: bool | None = None
        self.pending_since = 0.0
        self.last_add = {"day": 0.0, "night": 0.0}
        self.ref_updated: float | None = None

    # ----- lưu / nạp -----
    def dump(self) -> dict:
        return {"bank": {m: [np.round(a, 3).tolist() for a in v] for m, v in self.bank.items()},
                "anchors": {m: [np.round(a, 3).tolist() for a in v] for m, v in self.anchors.items()},
                "lum_ref": self.lum_ref, "is_open": self.is_open}

    def load(self, d: dict) -> None:
        for m, lst in (d.get("bank") or {}).items():
            self.bank[m] = [np.array(a, dtype=np.float32) for a in lst if len(a) and len(a[0]) == RW]
        for m, lst in (d.get("anchors") or {}).items():
            self.anchors[m] = [np.array(a, dtype=np.float32) for a in lst if len(a) and len(a[0]) == RW]
        for m, v in (d.get("lum_ref") or {}).items():
            self.lum_ref[m] = v
        self.is_open = d.get("is_open")

    def seed(self, g: np.ndarray, mode: str, ts: float, lr: float | None = None) -> None:
        """Cửa chắc chắn ĐÓNG (người dùng xác nhận / cảm biến) → mẫu mới cho chế độ sáng hiện tại."""
        self.bank[mode] = [g.copy()] + [b for b in self.bank[mode] if b.shape == g.shape][: self.p["bank_max"] - 1]
        self.anchors[mode] = [g.copy()] + [a for a in self.anchors[mode] if a.shape == g.shape][: self.p["anchor_max"] - 1]
        self.closed_since = ts
        if lr is not None:
            self.lum_ref[mode] = lr
        self.last_add[mode] = ts
        self.ref_updated = ts
        self.is_open, self.frac, self.pending = False, 0.0, None

    # ----- mỗi khung -----
    def update(self, g: np.ndarray, mode: str, ts: float, sensor_closed: bool | None = None,
               frozen: bool = False, lr: float | None = None) -> tuple[bool | None, float]:
        """`lr` = log(độ sáng dải đo / độ sáng tường đối chứng) — None thì bỏ qua tiêu chí ánh sáng."""
        p = self.p
        switched = self.mode is not None and mode != self.mode
        self.mode = mode
        stable = self.prev is not None and self.prev.shape == g.shape and \
            float(np.median(np.abs(g - self.prev))) < p["stable_t"]
        self.prev = g
        if stable and not frozen:
            self.still_since = self.still_since if self.still_since is not None else ts
        else:
            self.still_since = None
        if sensor_closed is False:
            self.sensor_open_since = self.sensor_open_since if self.sensor_open_since is not None else ts
        else:
            self.sensor_open_since = None
        bank = [b for b in self.bank.get(mode, []) if b.shape == g.shape]
        self.bank[mode] = bank

        # Chưa có mẫu cho chế độ này, hoặc vừa đổi ngày↔đêm khi đang đóng mà mẫu cũ không khớp → gieo mẫu.
        # Chỉ gieo khi CHẮC cửa đóng: cảm biến báo đóng, hoặc (không cảm biến) cảnh đứng yên đủ lâu & không nghĩ là mở.
        if not bank or (switched and self.is_open is False and not self._matches(g, bank)):
            still = self.still_since is not None and ts - self.still_since >= p["seed_still"]
            if not frozen and (sensor_closed is True or (sensor_closed is None and self.is_open is not True and still)):
                self.seed(g, mode, ts, lr)
            return self.is_open, self.frac

        rows = [np.median(np.abs(g - b), axis=1) for b in bank]
        k = int(np.argmin([r.mean() for r in rows]))
        frac = frac_from_rows(rows[k], p["row_t"])

        # Tự dọn mẫu nhiễm (chỉ cửa có cảm biến): cảm biến báo MỞ đủ lâu mà ảnh vẫn "khớp" vài mẫu đóng trong khi
        # khác hẳn số đông → các mẫu khớp đó là ảnh cửa mở bị học nhầm → xoá (giữ lại ít nhất 1 mẫu).
        if not frozen and self.sensor_open_since is not None and ts - self.sensor_open_since >= p["purge_open"] \
                and len(bank) > 1:
            fr = [frac_from_rows(r, p["row_t"]) for r in rows]
            if float(np.median(fr)) >= p["purge_major"]:
                keep = [j for j, v in enumerate(fr) if v > p["close_t"]]
                if keep and len(keep) < len(bank):
                    self.purged += len(bank) - len(keep)
                    bank[:] = [bank[j] for j in keep]
                    rows = [rows[j] for j in keep]
                    bad = [a for a in self.anchors.get(mode, []) if a.shape == g.shape and
                           frac_from_rows(np.median(np.abs(g - a), axis=1), p["row_t"]) <= p["close_t"]]
                    if bad:
                        self.anchors[mode] = [a for a in self.anchors[mode] if not any(a is b for b in bad)]
                    k = int(np.argmin([r.mean() for r in rows]))
                    frac = frac_from_rows(rows[k], p["row_t"])
        self.frac = frac
        ref_l = self.lum_ref.get(mode)
        self.lum_dev = (lr - ref_l) if (lr is not None and ref_l is not None) else 0.0

        if frozen:
            # Đổi sáng toàn khung / vừa đổi ngày↔đêm: không kết luận, không học mẫu, bỏ phiếu đang chờ
            self.pending = None
            return self.is_open, frac

        # Bằng chứng ánh sáng: tỉ lệ sáng cửa/tường lệch khỏi lúc đóng (ngày thường sáng lên, đêm IR có khi tối đi,
        # có khi sáng lên vì đèn ngoài) — đổi sáng toàn khung thì tỉ lệ này gần như giữ nguyên.
        lum_ok = ref_l is None or lr is None or abs(self.lum_dev) >= p["lum_t"]
        if frac >= p["strong_t"] or (frac >= p["open_t"] and lum_ok):
            raw = True
        elif frac <= p["close_t"]:
            raw = False
        else:
            raw = None   # vùng lưng chừng: không bỏ phiếu, không huỷ phiếu đang chờ

        if raw is None:
            pass
        elif raw == self.is_open:
            self.pending = None
        elif raw != self.pending:
            self.pending, self.pending_since = raw, ts
        elif ts - self.pending_since >= (p["open_s"] if raw else p["close_s"]):
            self.is_open, self.pending = raw, None
            self.closed_since = ts if raw is False else None
        if self.is_open is not False or self.pending is not None:
            self.closed_since = None
        elif self.closed_since is None:
            self.closed_since = ts

        # Học mẫu: chỉ khi đã ĐÓNG liên tục đủ lâu, khung đứng yên, và cảm biến thật (nếu có) cũng báo đóng
        closed_for = ts - self.closed_since if self.closed_since is not None else 0.0
        if self.is_open is False and self.pending is None and frac <= p["close_t"] and stable \
                and sensor_closed is not False and closed_for >= p["learn_after"]:
            bank[k] = (1 - p["alpha"]) * bank[k] + p["alpha"] * g
            if lr is not None:
                self.lum_ref[mode] = lr if ref_l is None else (1 - p["alpha"]) * ref_l + p["alpha"] * lr
            self.ref_updated = ts
            if ts - self.last_add[mode] > p["bank_every"] and rows[k].mean() > p["row_t"] * 0.4 \
                    and closed_for >= p["add_after"] and self._near_anchor(g, mode):
                bank.append(g.copy())
                self.last_add[mode] = ts
                del bank[: -p["bank_max"]]
        return self.is_open, frac

    def _near_anchor(self, g, mode) -> bool:
        anchors = [a for a in self.anchors.get(mode, []) if a.shape == g.shape]
        if not anchors:
            return False
        best = min(anchors, key=lambda a: float(np.median(np.abs(g - a), axis=1).mean()))
        return frac_from_rows(np.median(np.abs(g - best), axis=1), self.p["row_t"]) <= self.p["anchor_t"]

    def _matches(self, g, bank) -> bool:
        rows = [np.median(np.abs(g - b), axis=1) for b in bank]
        return frac_from_rows(min(rows, key=lambda r: r.mean()), self.p["row_t"]) <= self.p["close_t"]

    @property
    def pct(self) -> int:
        return int(round(min(1.0, self.frac) * 100)) if self.is_open else 0


def lum_ratio(raw: np.ndarray, band, ref: float) -> float:
    """log(sáng dải đo của cửa / sáng tường đối chứng)."""
    return math.log((lum(raw, band) + 1.0) / (ref + 1.0))
