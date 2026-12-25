# Hướng dẫn sử dụng — Đồng bộ lịch báo giảng

Địa chỉ: **https://teacher-workspace-lr8u.onrender.com**

Chức năng này lấy **tên bài** và **đồ dùng dạy học** từ lịch báo giảng của một lớp khác (file nguồn) rồi điền vào lịch
báo giảng của lớp bạn (file đích), **theo đúng thời khóa biểu của lớp bạn**. Định dạng file của bạn được giữ nguyên.

---

## 1. Chuẩn bị file (trên máy tính, bằng Excel)

**File nguồn:** lịch báo giảng của lớp khác, có các tuần cần lấy (một file một tuần, hoặc một file nhiều tuần đều được). Không cần sửa gì.

**File đích:** file mẫu có **thời khóa biểu của lớp bạn** (ví dụ **MAU_LBG.xlsx**), cột **Tên bài để trống**. Dùng một file mẫu này cho mọi tuần:

- **Không cần** đổi tên sheet, copy sheet hay sửa ngày tháng. Tên sheet là gì cũng được.
- Các tuần chọn được lấy từ **file nguồn**. Ví dụ file nguồn có tuần 1 đến 19 thì chọn được tuần 1 đến 19.
- Mỗi tuần bạn chọn được tạo thành **một file riêng**.
- Tuần nào thời khóa biểu khác bình thường: copy file mẫu, sửa cột **Môn**, lưu lại rồi làm riêng tuần đó.

File đích có nhiều sheet vẫn dùng được: tuần có sheet “TUẦN n” lấy thời khóa biểu của sheet đó, các tuần khác lấy từ sheet “MẪU”.
File kiểu cũ (bảng lệch dòng so với mẫu) vẫn đọc được.

> Nếu file của bạn là `.xls`, mở bằng Excel → **File → Save As** → chọn **Excel Workbook (.xlsx)**.

## 2. Đăng nhập

Mở địa chỉ trên bằng trình duyệt máy tính (Chrome hoặc Edge), nhập email và mật khẩu.

> Nếu trang trắng hoặc quay lâu khi vừa mở: hệ thống đang "thức dậy" sau thời gian không dùng — đợi khoảng 1 phút.

## 3. Đồng bộ — 4 bước

Vào menu **Lịch báo giảng**.

**Bước 1 — Tải file:** chọn (hoặc kéo thả) **File nguồn** và **File đích**, bấm **Tải lên và đọc file**.

**Bước 2 — Chọn tuần và môn:**

- Các ô **Tuần**: ô trắng là tuần chọn được, ô xanh là tuần đang chọn. Chọn một hay nhiều tuần đều được. Ô viền nét đứt là tuần chưa dùng được (chấm cam:
  file đích không có thời khóa biểu cho tuần đó; chấm xám: file đích đã có tên bài; chấm đỏ: không đọc được bảng). Dòng nhắc bên dưới nói rõ cần làm gì.
- Các ô **Môn**: tích môn nào thì điền môn đó. Nút **Mặc định** bỏ các môn giáo viên bộ môn dạy. Lựa chọn được nhớ cho lần sau.
- Bấm **Phân tích và xem trước**.

**Bước 3 — Xem trước:**

- Khối **Tên sheet, tiêu đề và ngày tháng**: tên sheet, tiêu đề tuần, ngày từng thứ và ngày ký sẽ được sửa theo file nguồn — bảng ghi rõ
  giá trị hiện tại và giá trị mới. Bạn không cần tự sửa.
- Mỗi môn hiện **Điền** (xanh) hoặc **Bỏ qua** (cam) kèm lý do. Bấm vào một môn để xem từng tiết sẽ điền.
- Hàng **Ngày nghỉ**: nếu tuần có ngày nghỉ mà hệ thống chưa nhận ra (hoặc nhận nhầm), bấm vào ngày đó để đổi
  *Đi học ↔ Nghỉ*. Hệ thống tự phân tích lại.
- Bấm **Tạo file**.

**Bước 4 — Kết quả:**

- Mỗi tuần có một nút **Tải file** riêng. File gốc của bạn không bị thay đổi.
- Mục **Việc cần làm thủ công** liệt kê các môn chưa được điền — mở file kết quả và điền tay (có nút **Sao chép**, **In**).
- **Làm lượt mới** để xử lý file khác.

## 4. Vì sao một môn bị "Bỏ qua"?

Hệ thống chỉ điền khi chắc chắn đúng. Khi không chắc, nó bỏ qua môn đó trong tuần đó để bạn tự điền:

| Lý do hiển thị | Nghĩa | Bạn làm gì |
|---|---|---|
| Lệch số tiết | Số tiết của môn ở hai lớp khác nhau trong tuần | Điền tay môn đó |
| Trùng ngày nghỉ | Môn có tiết rơi vào ngày nghỉ (ở lớp nguồn hoặc lớp bạn) | Điền tay, sắp xếp bài theo lịch bù |
| Nguồn chưa có tên bài | File nguồn để trống tên bài ở một tiết của môn | Kiểm tra file nguồn, điền tay |
| Chỉ có ở một file | Môn chỉ xuất hiện ở một trong hai file | Kiểm tra tên môn / thời khóa biểu |

Ngày nghỉ được nhận ra khi cả buổi ở file nguồn không có tên bài hoặc có chữ **"Nghỉ"**.

## 5. Lưu ý

- File đích phải **để trống cột Tên bài**. Nếu đã có tên bài (ví dụ lấy nhầm file kết quả lần trước), hệ thống bỏ qua để không ghi đè.
- Muốn làm lại hoặc làm tiếp tuần khác: dùng lại chính file mẫu trống đó.
- File tải lên chỉ dùng để xử lý và **tự xóa sau tối đa 60 phút** (hoặc khi bấm *Làm lượt mới* / *Đăng xuất*).
  Nếu thấy thông báo **"Phiên xử lý đã hết hạn"**, chỉ cần tải file lên lại.
- Mỗi file tối đa **5MB**.
