"""Ngân hàng mẫu câu cho bộ benchmark.

Mục đích: 500 tài liệu phải KHÁC NHAU thật sự. Bản trước dùng đúng 4 câu lặp
lại 500 lần, nên F1 = 1.000 chỉ chứng minh hệ thống khớp được 4 câu đó.

Văn phong mô phỏng các thể loại có thật trên web Việt: tin rao vặt nhà đất
(Chợ Tốt, Muaban.net, VnExpress Rao Vặt), thông báo chuyển trụ sở doanh nghiệp,
tin tuyển dụng, danh bạ cơ quan, bản tin địa phương, review, diễn đàn, phụ đề
YouTube.

Quy ước: `{admin}` là cụm đơn vị hành chính (đáp án), `{street}` là số nhà +
tên đường, các trường còn lại là nhiễu. Ký tự ngay sau `{admin}` luôn là dấu
câu hoặc từ viết thường, để ranh giới span không mơ hồ.
"""

# --- câu tiếng Việt CÓ địa chỉ ------------------------------------------

VI_WITH_STREET = [
    "{place} tọa lạc tại {street}, {admin}.",
    "Địa chỉ: {street}, {admin}.",
    "Bán nhà mặt tiền {street}, {admin}, giá {price} tỷ, sổ hồng chính chủ.",
    "Cho thuê mặt bằng kinh doanh {street}, {admin}, diện tích {area}m2, "
    "giá {price} triệu/tháng.",
    "Công ty thông báo chuyển trụ sở về {street}, {admin} kể từ ngày {date}.",
    "Trụ sở chính đặt tại {street}, {admin}. Điện thoại: {phone}.",
    "Chi nhánh mới khai trương tại {street}, {admin}, phục vụ từ 7h30.",
    "Quán nằm trên {street}, thuộc {admin}, nổi tiếng với món {food}.",
    "Dự án chung cư {proj} tại {street}, {admin} dự kiến bàn giao quý {q}.",
    "Đơn hàng được giao đến {street}, {admin}, người nhận vắng mặt.",
    "Trường {school} có địa chỉ {street}, {admin}, đang tuyển sinh.",
    "Điểm bán hàng bình ổn giá số {n}: {street}, {admin}.",
    "Nhà hàng {proj} — {street}, {admin} — nhận đặt tiệc cuối năm.",
    "Liên hệ: {street}, {admin} (trong giờ hành chính).",
    "Văn phòng công chứng chuyển về {street}, {admin} từ đầu tháng.",
    "Cần bán gấp lô đất mặt tiền {street}, {admin}, đã có sổ.",
]

VI_NO_STREET = [
    "Hộ khẩu thường trú: {admin}.",
    "Nơi sinh: {admin}.",
    "Ứng viên sẽ làm việc tại văn phòng {admin}, thu nhập {price} triệu/tháng.",
    "Cửa hàng mới khai trương ở {admin}, mở cửa từ 7h đến 22h.",
    "Theo thông báo, điểm tiêm chủng được đặt tại {admin}.",
    "UBND {admin} vừa ra thông báo về việc {topic}.",
    "Người dân {admin} phản ánh tình trạng {issue} kéo dài nhiều tháng.",
    "Bệnh nhân trú tại {admin} nhập viện tối {date}.",
    "Khu đất đấu giá thuộc {admin}, diện tích {area}m2.",
    "Sau sáp nhập, địa chỉ mới của đơn vị là {admin}.",
    "Trận mưa lớn khiến nhiều tuyến đường ở {admin} bị ngập.",
    "Lễ hội truyền thống được tổ chức tại {admin} vào rằm tháng Giêng.",
    "Danh sách cử tri khu vực {admin} đã được niêm yết công khai.",
    "Chợ phiên họp mỗi sáng chủ nhật tại {admin}.",
]

# câu mở đầu chunk bằng luôn địa chỉ
VI_LEAD = [
    "{admin} là nơi đặt trụ sở của đơn vị.",
    "{admin} vừa hoàn thành việc rà soát dân cư.",
    "{admin}, nơi có {place}, đang được đầu tư hạ tầng.",
]

# --- câu tiếng Anh CÓ địa chỉ (dạng hậu tố Ward/District/Province) --------

EN_WITH_ADMIN = [
    "The office is located in {admin_en}, and opens at 8 am.",
    "Registered address: {admin_en}. Enquiries by phone only.",
    "The new branch in {admin_en} started operating last month.",
    "Delivery is available to {admin_en} within 24 hours.",
]

# --- câu tiếng Anh KHÔNG có đơn vị hành chính (nhiễu có ích) --------------

EN_NOISE = [
    "The {place_en} will open to visitors this week. Opening hours are from "
    "8:30 am to 4:30 pm, and parking is not allowed inside the premises.",
    "{place_en} has been renovated and reopened to the public after two years "
    "of restoration work.",
    "Tourists are advised to arrive early at the {place_en}, as queues build "
    "up quickly in the afternoon.",
    "The {place_en} is closed on Mondays for maintenance. Group bookings must "
    "be made at least three days in advance.",
    "According to local authorities, the {place_en} welcomed more than "
    "{n}0,000 visitors last year.",
    "The **{place_en}** (Vietnamese: *{place}*) is one of the best known "
    "public buildings in the area.",
    "Photography is permitted inside the {place_en} but tripods are not "
    "allowed without a permit.",
    "A new ticketing system will be introduced at the {place_en} from next "
    "quarter, the operator said.",
]

# --- nhiễu thuần: phụ đề, bình luận, bảng biểu ---------------------------

NOISE = [
    " công  trình  này  xây  dựng  trong  {n}  năm\n{{ts:{ts}}} \n "
    "và  đưa  vào  sử  dụng  từ  lâu.",
    " mình  đi  hôm  qua  thấy  khá  đông\n{{ts:{ts}}} \n "
    "nên  các  bạn  đi  sớm  nhé.",
    " chỗ  này  gửi  xe  hơi  khó\n{{ts:{ts}}} \n "
    "nhưng  bù  lại  cảnh  đẹp.",
    "Mình đã tới đây 2 lần, lần nào cũng hài lòng. Nhân viên nhiệt tình, "
    "giá cả hợp lý.",
    "Ai biết chỗ này mấy giờ đóng cửa không ạ? Mình định đi cuối tuần.",
    "|Ngày|Giờ mở cửa|Ghi chú|\n|--|--|--|\n|Thứ 2 - Thứ 6|8h00 - 17h00|--|\n"
    "|Thứ 7|8h00 - 12h00|Chỉ buổi sáng|",
    "Bước 1: Chuẩn bị hồ sơ.\nBước 2: Nộp trực tiếp hoặc qua bưu điện.\n"
    "Bước 3: Chờ kết quả trong 3 ngày làm việc.",
    "Giá vé: người lớn 50.000 đồng, trẻ em dưới 6 tuổi miễn phí. "
    "Đoàn trên 20 người được giảm 10%.",
]

SOURCES_VI = ["local", "mia", "baodiaphuong", "raovat", "chotot", "danhba",
              "tuoitre", "vnexpress", "thongbao", "tuyendung"]
SOURCES_EN = ["news", "wiki", "tripadvisor", "lonelyplanet", "reuters", "cnn"]
SOURCES_NOISE = ["youtube", "forum", "reddit", "comment", "faq"]

PLACES_VI = [
    "Bệnh viện Đa khoa", "Trung tâm hành chính", "Bưu điện trung tâm",
    "Trường Tiểu học", "Chi nhánh ngân hàng", "Nhà văn hoá", "Chợ trung tâm",
    "Thư viện tỉnh", "Sân vận động", "Bảo tàng địa phương", "Nhà thi đấu",
    "Trạm y tế", "Công viên trung tâm", "Bến xe khách", "Nhà thờ giáo xứ",
]
PLACES_EN = [
    "General Hospital", "Administrative Centre", "Central Post Office",
    "Primary School", "Bank Branch", "Cultural House", "Central Market",
    "Provincial Library", "Stadium", "Local Museum", "Sports Hall",
    "Medical Station", "Central Park", "Coach Station", "Parish Church",
]

STREETS = [
    "Nguyễn Huệ", "Lê Lợi", "Trần Hưng Đạo", "Hai Bà Trưng", "Trần Quốc Toản",
    "Lý Thường Kiệt", "Nguyễn Trãi", "Ngô Gia Tự", "Quang Trung",
    "Trần Nhân Tông", "Chùa Bộc", "Nguyễn Thái Học", "Cô Giang", "Cô Bắc",
    "Điện Biên Phủ", "Phạm Ngũ Lão", "Nguyễn Thị Minh Khai", "Lê Duẩn",
    "Hùng Vương", "Phan Chu Trinh", "Nguyễn Du", "Bà Triệu", "Tôn Đức Thắng",
    "Võ Thị Sáu", "Cách Mạng Tháng Tám", "Nguyễn Văn Cừ", "Lý Tự Trọng",
    "Phan Đình Phùng", "Hoàng Văn Thụ", "Trường Chinh", "Tân Thới Nhất 01",
]

FOODS = ["bún bò", "phở gà", "bánh xèo", "cơm tấm", "mì Quảng", "bánh canh"]
TOPICS = ["cấp đổi căn cước", "tiêm phòng dại", "thu gom rác thải",
          "đăng ký tạm trú", "hỗ trợ hộ nghèo"]
ISSUES = ["ngập úng", "mất nước sinh hoạt", "ô nhiễm tiếng ồn",
          "đường xuống cấp", "thiếu đèn chiếu sáng"]
PROJECTS = ["An Bình", "Hoa Sen", "Thái Dương", "Bình Minh", "Đại Phúc",
            "Sao Mai", "Kim Long", "Hồng Phúc"]
SCHOOLS = ["THPT Chuyên", "THCS Lê Quý Đôn", "Tiểu học Kim Đồng",
           "Cao đẳng Nghề", "Mầm non Hoa Mai"]
