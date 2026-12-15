# Sử dụng mAnki với Anki Desktop

Hướng dẫn này dành cho người muốn cài bộ từ vựng Oxford Appearance Audio vào Anki và sử dụng giao diện thẻ cùng điều khiển tốc độ phát âm. Các lệnh Docker bên dưới chạy từ thư mục `oxford_appearance_audio_v2/`.

## 1. Thành phần của bộ thẻ

- Dữ liệu: `oxford_appearance_anki.csv` — 508 ghi chú, hai trường `Front` và `Back`.
- Template nguồn: `templates/front-template.html` và `templates/back-template.html`.
- CSS nguồn: `styling.css`.
- Bộ template đã đóng gói JavaScript: `dist/front-template.html`, `dist/back-template.html`, `dist/styling.css`.

CSV đã chứa HTML cho nội dung từ vựng và URL âm thanh Oxford UK/US. Âm thanh được tải từ Oxford Learner's Dictionaries khi phát, không được nhúng thành tệp media trong CSV; cần có kết nối Internet và URL nguồn còn hoạt động.

## 2. Tạo template dùng riêng cho mAnki

Nên tạo Note Type riêng để không làm thay đổi các bộ thẻ khác đang dùng kiểu Basic.

1. Mở Anki Desktop.
2. Vào **Tools → Manage Note Types**.
3. Chọn **Add → Clone: Basic** (tên mục có thể hơi khác theo phiên bản).
4. Đặt tên, ví dụ `mAnki – Oxford Appearance`.
5. Mở **Fields…** và xác nhận có đúng hai trường `Front` và `Back`. Nếu tên trường khác, đổi tên hoặc thêm đúng hai trường này trước khi import.
6. Giữ Note Type này riêng cho bộ mAnki.

## 3. Sinh các tệp template

### Cách A — Docker Compose (khuyến nghị)

Cần Docker Desktop và Docker Compose v2.

Từ thư mục gốc repository:

```bash
cd oxford_appearance_audio_v2
docker compose --profile build build build
docker compose --profile build run --rm build
```

Sau khi chạy thành công, kiểm tra ba tệp:

```text
oxford_appearance_audio_v2/dist/
├── front-template.html
├── back-template.html
└── styling.css
```

### Cách B — Node.js cài trực tiếp

Yêu cầu Node.js theo phiên bản khai báo trong `package.json` (>= 22.16.0).

```bash
cd oxford_appearance_audio_v2
npm ci
npm run build
```

## 4. Cài template và CSS vào Anki

1. Trong Anki Desktop, mở **Tools → Manage Note Types**.
2. Chọn Note Type `mAnki – Oxford Appearance` → **Cards…**.
3. Mở thẻ **Card 1**.
4. Thay toàn bộ nội dung **Front Template** bằng nội dung tệp `dist/front-template.html`.
5. Thay toàn bộ **Back Template** bằng nội dung tệp `dist/back-template.html`.
6. Thay toàn bộ **Styling** bằng nội dung tệp `dist/styling.css`.
7. Lưu thay đổi và dùng nút Preview để kiểm tra giao diện.

Không dán CSS vào Front/Back Template. Ba tệp phải được đặt đúng ba vùng tương ứng. Nếu Anki báo lỗi template, kiểm tra lại tên trường `Front` và `Back`.

## 5. Import bộ dữ liệu CSV

1. Tạo một bản nhập không có dòng tiêu đề để Anki không biến `Front,Back` thành một ghi chú. Từ thư mục `oxford_appearance_audio_v2/`, chạy lệnh sau (giữ nguyên CSV gốc):

   ```bash
   tail -n +2 oxford_appearance_anki.csv > /tmp/manki-import.csv
   ```

2. Trong Anki Desktop, chọn **File → Import** và mở `/tmp/manki-import.csv`.
3. Chọn Deck đích, ví dụ `Oxford Appearance`.
4. Chọn Note Type `mAnki – Oxford Appearance`.
5. Ánh xạ cột thứ nhất vào trường `Front`, cột thứ hai vào `Back`.
6. Bật **Allow HTML in fields**. Đây là điều kiện bắt buộc để Anki diễn giải HTML trong dữ liệu thay vì hiển thị nguyên mã HTML.
7. Kiểm tra phần preview trước khi xác nhận import:
   - Nội dung Front phải bắt đầu bằng từ vựng (ví dụ `acne`), không phải một ghi chú có chữ `Front`.
   - Back phải hiển thị nghĩa tiếng Việt.
   - Số ghi chú dự kiến là 508.
   - Preview phải bắt đầu bằng từ `acne`; không được có ghi chú `Front`/`Back` ở đầu.
8. Chọn chế độ xử lý trùng lặp phù hợp. Nếu đây là lần cài đầu, xác nhận số ghi chú mới dự kiến trước khi import.

**Quan trọng:** Nếu 508 ghi chú đã có trong collection, không import lại chỉ để cập nhật giao diện. Hãy cập nhật Card Templates và Styling của Note Type hiện có. Import lại có thể cập nhật ghi chú trùng theo trường đầu tiên, tùy thiết lập import.

## 6. Sử dụng thẻ và điều khiển âm thanh

- Mặt trước hiển thị từ vựng và hai vùng phát âm UK/US.
- Nhấn nút phát của từng audio player để nghe cách phát âm.
- Các nút tốc độ được chèn bên dưới audio player; chọn tốc độ mong muốn để thay đổi tốc độ phát.
- Chọn **Show Answer** để xem nghĩa tiếng Việt và nhóm từ vựng.
- Đảm bảo thiết bị có kết nối Internet khi phát audio Oxford.

Nếu audio không phát, thử mở URL audio trong trình duyệt để phân biệt lỗi kết nối/nguồn âm thanh với lỗi template. Nếu nút tốc độ không xuất hiện, kiểm tra đã dùng các tệp trong `dist/` (không phải template nguồn chưa build) và đã thay đúng Front, Back, Styling.

## 7. Đồng bộ sang AnkiMobile / AnkiDroid

Sau khi kiểm tra trên Anki Desktop:

1. Đồng bộ collection với AnkiWeb từ Anki Desktop.
2. Đăng nhập cùng tài khoản trên AnkiMobile hoặc AnkiDroid.
3. Đồng bộ trên thiết bị di động.

Kiểm tra lại giao diện và audio trên thiết bị đích. Kết quả browser smoke test hoặc upstream Anki E2E không thay thế việc kiểm tra thực tế trên Anki Desktop/mobile.

## 8. Cập nhật phiên bản template sau này

Khi mã nguồn điều khiển tốc độ hoặc CSS thay đổi:

1. Chạy lại bước sinh template ở mục 3.
2. Mở Note Type mAnki → Cards… trên Anki Desktop.
3. Thay lại Front Template, Back Template và Styling bằng ba tệp mới trong `dist/`.
4. Không cần import lại CSV nếu dữ liệu 508 ghi chú không thay đổi.

## 9. Phạm vi kiểm thử và giới hạn

CI hiện có các kiểm thử JavaScript, browser smoke tests cho HTML template và một workflow chạy bộ Anki upstream Playwright E2E. Những kiểm thử này không tự động import CSV 508 ghi chú vào collection cá nhân, cũng không xác nhận trải nghiệm audio trên mọi phiên bản Anki Desktop/mobile. Người dùng nên thực hiện bước Preview và kiểm tra thủ công sau khi cài đặt.
