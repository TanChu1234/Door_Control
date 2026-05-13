# Door Control Server Commands

Tài liệu này mô tả dữ liệu client gửi đến `server.py` qua WebSocket.

## 1. Địa chỉ kết nối

Server mặc định chạy theo cấu hình trong `door_config.json`:

- Host bind: `0.0.0.0`
- Port: `5555`

Khi client kết nối trên cùng máy, dùng:

```text
ws://127.0.0.1:5555
```

Nếu kết nối từ máy khác trong mạng LAN, dùng IP thật của máy đang chạy `server.py`, ví dụ:

```text
ws://192.168.1.10:5555
```

## 2. Format command hiện tại

Server nhận message dạng JSON:

```json
{
  "door": "door_a",
  "action": "pulse"
}
```

### Các field

- `door`: tên cửa được khai báo trong `door_config.json`
- `action`: lệnh điều khiển cửa

### Các action hợp lệ

- `on`: bật relay của cửa đó
- `off`: tắt relay của cửa đó
- `pulse`: bật relay trong `pulse_seconds`, sau đó tự tắt

## 3. Ví dụ command

Mở cửa `door_a` trong thời gian xung:

```json
{
  "door": "door_a",
  "action": "pulse"
}
```

Bật giữ relay của `door_b`:

```json
{
  "door": "door_b",
  "action": "on"
}
```

Tắt relay của `door_b`:

```json
{
  "door": "door_b",
  "action": "off"
}
```

## 4. Response từ server

### Thành công

```json
{
  "ok": true,
  "door": "door_a",
  "action": "pulse",
  "device": 0
}
```

### Lỗi door không tồn tại

```json
{
  "ok": false,
  "error": "Unknown door: door_x",
  "doors": ["door_a", "door_b"]
}
```

### Lỗi action không hợp lệ

```json
{
  "ok": false,
  "error": "Invalid action: open",
  "supported_actions": ["on", "off", "pulse"]
}
```

### Lỗi relay

```json
{
  "ok": false,
  "door": "door_a",
  "action": "pulse",
  "device": 0,
  "error": "Relay command failed"
}
```

## 5. Tương thích lệnh cũ

Server vẫn hỗ trợ message text cũ:

- `"1"` => `on`
- `"0"` => `off`
- `"2"` => `pulse`

Khi dùng kiểu cũ này, server sẽ áp dụng lên `door` mặc định đầu tiên trong `door_config.json`.

## 6. Ví dụ dùng với client.py

Pulse một cửa:

```powershell
python client.py --door door_a --action pulse
```

Pulse nhiều cửa:

```powershell
python client.py --door door_a door_b --action pulse
```

Bật relay của `door_b`:

```powershell
python client.py --door door_b --action on
```

## 7. Mapping cửa sang thiết bị

Server đọc mapping từ `door_config.json`, ví dụ:

```json
"doors": {
  "door_a": {
    "device": 0,
    "pulse_seconds": 2.0
  },
  "door_b": {
    "device": 1,
    "pulse_seconds": 2.0
  }
}
```

Ý nghĩa:

- `door_a` điều khiển relay device `0`
- `door_b` điều khiển relay device `1`

Server hiện không còn dùng `channel`; mỗi cửa được xác định bằng `device`.
