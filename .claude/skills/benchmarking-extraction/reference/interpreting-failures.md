# Đọc kết quả đo và chẩn đoán lỗi

## Mục lục

- Ngữ nghĩa chấm điểm
- Bốn loại verdict và ý nghĩa
- Đọc bảng phân tích của report500
- Xuất Excel để soi từng case
- Thang chấm riêng của ab_ner
- Các bẫy đã gặp

## Ngữ nghĩa chấm điểm

Định nghĩa ở `bench/scoring.py`, nơi duy nhất:

- Một bản ghi **khớp** khi trùng đúng vị trí ký tự
  `(chunk_index, start_position, end_position)`.
- Khớp vị trí rồi mới so từng trường trong `FIELDS`.
- Lệch trường vẫn tính **true positive**, nhưng ghi riêng ở `field_errors`.

Lý do: bỏ sót cả một địa chỉ nghiêm trọng hơn là ghi sai tên phường của địa chỉ
đã tìm ra. Đừng đổi quy ước này chỉ để bảng số đẹp hơn.

## Bốn loại verdict

Xếp theo mức nghiêm trọng giảm dần (`CaseResult.verdict`):

| Verdict | Nghĩa | Hướng điều tra |
|---|---|---|
| `BỎ SÓT` | thiếu span đáp án | quét span (`find_subspans`), gazetteer thiếu tên, regex tiền tố không bắt |
| `LỆCH TRƯỜNG` | đúng vị trí, sai nội dung trường | `make_record` / `parse_admin`, nhầm cấp phường–quận |
| `THỪA` | sinh span không có trong đáp án | `filter_records` lọt, ngưỡng quá lỏng |
| `ĐÚNG` | khớp hoàn toàn | — |

`BỎ SÓT` và `THỪA` cùng xuất hiện trên một case thường là **lệch ranh giới**:
hệ bắt được địa chỉ nhưng cắt sai vài ký tự, nên vừa tính thiếu vừa tính thừa.
Kiểm tra `_extend_hyphen` và `group_subspans` (tham số `max_gap`).

## Đọc bảng phân tích của report500

`report500` tự cắt các case sai theo sáu chiều. Đọc theo thứ tự này:

1. **theo loại lỗi** — quyết định điều tra ở tầng nào (bảng trên).
2. **theo thời kỳ hành chính** — lệch hẳn về `trước sáp nhập` hoặc
   `sau sáp nhập 2025` nghĩa là thứ tự `ParseMode` trong `parse_admin()` sai,
   không phải lỗi quét span.
3. **theo cấp huyện / cấp xã** — sai dồn vào một loại đơn vị (`Thị xã`,
   `Đặc khu`) thì là thiếu alias trong gazetteer.
4. **theo kiểu gõ** — chỉ có ở bộ messy. Sai dồn vào `không dấu` hay `VIẾT HOA`
   là lỗi chuẩn hoá (`fold` / `key`), không phải lỗi danh mục.
5. **theo tỉnh** — sai dồn vào vài tỉnh thường là tên một âm tiết (`Huế`) hoặc
   tên trùng với từ thông thường.

Sai rải đều mọi chiều → lỗi ở tầng chung (bất biến vị trí, hoặc `filter_records`).
Sai dồn một chỗ → lỗi dữ liệu/alias, sửa hẹp.

## Xuất Excel để soi từng case

```bash
python -m bench.report500 -x build/bao_cao.xlsx
```

Ba sheet: `<N> case` (từng case, có auto-filter), `Tổng hợp`, `Phân tích lỗi`.
Cột "Lệch ở đâu" ghi tối đa 3 khác biệt đầu tiên dạng `trường: đáp án → trả về`.

In chi tiết span ra terminal thay vì Excel:

```bash
python -m bench.eval_testcases -v     # THIẾU / THỪA / LỆCH từng span
python -m bench.failcases -v          # kèm lý do vì sao case đó khó
```

## Thang chấm riêng của ab_ner

`bench/ab_ner.py` **cố ý** không dùng `scoring.py`. Nó chấm **nới lỏng**: đếm số
cấp (phường/quận/tỉnh) bắt được sau khi bỏ dấu và hạ chữ thường, không đòi trùng
vị trí ký tự.

Lý do: khi so hai engine với nhau, nhận đúng địa chỉ quan trọng hơn ranh giới
ký tự. Đừng "thống nhất" hai thang này — chúng trả lời hai câu hỏi khác nhau.

Nhóm `C. tỉnh 1 âm tiết thường` (`huế`) hiện 0/40 ở **cả hai** nhánh. Đó là điểm
yếu đã ghi nhận, không phải hồi quy mới.

## Các bẫy đã gặp

**`tagger` không bật hybrid.** `extract_with_trace(chunks, tagger=...)` chỉ điền
trường chẩn đoán `ner` để hiển thị, **không** đổi `locations`. Nhánh hybrid thật
là `ner.extract_hybrid()`. Từng có script đo truyền `tagger` cho
`extract_with_trace` rồi báo cáo là "đo nhánh NER" — thực chất đo một lượt
forward bỏ đi.

**Bộ đo trôi khỏi hàng thật.** `ab_ner.py` từng giữ bản NER riêng (chỉ lọc danh
mục, thiếu lọc phả hệ, một lượt) nên số A/B không phải số của code đang chạy.
Sau khi gọi thẳng `vnaddress.ner`, kết quả khớp đúng con số ghi trong
`deploy/README.md` (30/120 → 66/120). Nếu số đo lệch tài liệu, nghi ngờ bộ đo
trước khi nghi ngờ engine.

**Chạy thừa lượt trích xuất.** `admin_era` chỉ có ở bản ghi đầy đủ và mất sau
`slim()`. Cần nó thì giữ `locations` gốc ngay trong `run()`, đừng gọi
`extract()` thêm lượt nữa — bản cũ chạy tới 3× cùng dữ liệu.

**Đừng commit `build/`.** Deterministic nên ai chạy cũng ra file giống hệt.
