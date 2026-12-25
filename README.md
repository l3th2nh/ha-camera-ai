# Camera AI — Frigate cho Home Assistant (thông báo · khuôn mặt Immich · nhật ký)

Tích hợp HACS quản lý phần **Frigate** trong Home Assistant:

- 🔔 **Thông báo kèm ảnh** khi Frigate có cảnh báo (người, ô tô, xe máy…), ghi **tên người** nếu nhận ra mặt
  (`👤 Mẹ Tâm — 21:05`), người lạ thì báo ưu tiên cao (`⚠️ Người lạ — 02:14`). Nhận ra mặt muộn → thông báo được
  **thay bằng tên đúng** (cùng `tag`).
- 🎚️ **Chế độ thông báo** (entity `select.camera_ai_che_do_thong_bao` + panel):
  **Mọi lúc · Chỉ ban đêm · Tắt**, kèm **tạm tắt 1h/4h** (cả nút ngay trong
  thông báo) và thời gian chờ giữa 2 lần báo.
- 🙂 **Đồng bộ khuôn mặt từ Immich**: lấy ảnh mặt rõ nhất của các người **có tên** trong Immich → nạp vào thư viện
  face recognition của Frigate (nút / dịch vụ `camera_ai.sync_faces`).
- 🎬 **Tab "Xem lại"**: danh sách lượt ghi (cảnh báo / phát hiện) từ Frigate, bấm là **phát ngay trong HA** — clip được
  chuẩn hoá cho iPhone (âm thanh AAC 44.1kHz, faststart) và đệm trên HA (~1.5GB).
- 🗂️ **Panel "Camera AI"** trên sidebar: xem trực tiếp, chế độ, nhật ký cảnh báo kèm ảnh (đã báo / lý do không báo),
  thư viện khuôn mặt, liên kết nhanh tới Frigate · Immich · NAS.

- 🚪 **Cửa cuốn đóng/mở bằng camera** (không cần cảm biến): mỗi cửa là 1 vùng tứ giác trên ảnh camera. Tích hợp
  so cấu trúc ảnh với **kho mẫu "cửa đóng"** tự cập nhật theo ánh sáng (ngày/đêm hồng ngoại), chống báo nhầm khi luồng
  camera rớt / đổi sáng / kho mẫu nhiễm (v0.5.0) → `binary_sensor`
  (garage_door) + `sensor` % mở + sự kiện `camera_ai_door` cho automation + thông báo (tùy chọn). Panel vẽ viền cửa
  lên ảnh trực tiếp và có nút *Đặt lại mẫu* (bấm khi cửa đang đóng).

## Yêu cầu
- Frigate ≥ 0.14 (đã thử 0.18) có MQTT, bật `face_recognition` nếu muốn gắn tên.
- Tích hợp **Frigate** (HACS `blakeblackshear/frigate-hass-integration`) — dùng proxy ảnh thông báo của nó.
- MQTT trong HA, app **Home Assistant Companion** để nhận thông báo.
- (Tùy chọn) Immich + API key (quyền đọc người & ảnh).

## Cài đặt
1. HACS → ⋮ → *Custom repositories* → `https://github.com/l3th2nh/ha-camera-ai` (Integration) → Download.
2. Khởi động lại HA → *Cài đặt → Thiết bị & dịch vụ → Thêm tích hợp → Camera AI*.
3. Nhập Frigate API (`http://<frigate>:5000`), link giao diện Frigate, dịch vụ notify, Immich URL + API key.
4. *Cấu hình* (Options): loại đối tượng cần báo, giờ đêm, thời gian chờ, tên hiển thị camera (`san_them=Sân - Thềm`), số ảnh mặt mỗi người.

## Dịch vụ
| Dịch vụ | Mô tả |
|---|---|
| `camera_ai.set_mode` | Đặt chế độ thông báo |
| `camera_ai.snooze` | Tạm tắt N phút (`0` = bật lại) |
| `camera_ai.sync_faces` | Đồng bộ mặt từ Immich (`people`, `per_person` tùy chọn) |
| `camera_ai.test_notify` | Gửi thông báo thử |

## Ghi chú
- Ảnh trong Immich là ảnh điện thoại (chính diện, đủ sáng) — camera an ninh nhìn từ trên xuống / hồng ngoại ban đêm
  khác nhiều. Nên bổ sung vài ảnh mặt từ chính camera qua tab **Faces → Train** của Frigate.
- Không lưu mật khẩu trong repo; API key Immich nằm trong config entry của HA.

## Cửa cuốn bằng camera — cấu hình
*Cấu hình* → ô **Cửa cuốn**, mỗi dòng 1 cửa:
```
Tên | x1,y1,x2,y2,x3,y3,x4,y4 | dải hàng | cảm biến (tùy chọn)
Cửa chính | 808,36,768,243,913,370,993,118 | 0-1 | binary_sensor.zigbee_door_contact_cua
Cửa phụ | 1142,102,1010,462,1262,592,1280,190 | 0-0.6 |
```
- Toạ độ trên khung **1280×720**, thứ tự góc: trên-trái, dưới-trái, dưới-phải, trên-phải của **phần cánh cửa nhìn thấy** (không gồm dầm/tường). Đổi viền → kho mẫu cũ tự xoá, học lại.
- *Dải hàng* `0-0.6` = chỉ dùng 60% phía trên (khi chân cửa hay bị xe che).
- Sự kiện cho automation: `camera_ai_door` với `door`, `open` (true/false), `frac`.
- *Cảm biến* (tùy chọn, vd Zigbee): dùng làm đáp án — chỉ học mẫu khi cảm biến báo đóng, tự dọn mẫu học nhầm.
  Cửa đã có cảm biến thì camera **không gửi thông báo** (tránh báo trùng — cảm biến/tích hợp `cua_cuon` lo việc đó),
  chỉ cung cấp % mở và nhật ký.

### Chống báo nhầm (v0.5.0)
- **Luồng camera rớt** (Wi-Fi yếu) → Frigate trả ảnh hỏng → trước đây báo "cả 2 cửa mở" cùng lúc. Nay hỏi
  `/api/stats` (camera_fps) + phát hiện ảnh đứng hình → tạm ngừng kết luận đến 20s sau khi luồng hồi phục.
- **Kho mẫu "đóng" không còn bị nhiễm ảnh cửa mở**: chỉ học khi đã đóng ổn định đủ lâu, mẫu mới phải gần mẫu gốc
  (gieo khi người dùng/cảm biến xác nhận), gieo mẫu chỉ khi cảnh đứng yên. Lên v0.5.0 kho cũ bị xoá, học lại.
- **Ngày/đêm có trễ** (ảnh IR bão hoà ≈ 0; ảnh chạng vạng ~5 không còn bị coi là đêm).
- **Đổi sáng toàn khung** (tường đối chứng đổi sáng VÀ mọi cửa cùng khác) → đóng băng vài giây.
- **Tiêu chí ánh sáng**: tỉ lệ sáng cửa/tường lệch khỏi lúc đóng là bằng chứng bổ sung cho "mở".
- Xác nhận theo **thời gian**: mở giữ ≥ 6s, đóng giữ ≥ 10s.
- Kiểm chứng trên 25 giờ bản ghi thật (24–25/12/2026, 43.789 khung 2s): cửa chính 12/12 lượt khớp Zigbee, 0 báo
  nhầm, 0 chập chờn (v0.4 đang chạy: 23 lượt, 6 sai hẳn); cửa phụ 10 lượt, cả 10 kiểm bằng mắt là cửa mở thật
  (v0.4 đang chạy: 27 lượt).
