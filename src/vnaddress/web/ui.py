"""Giao diện tự kiểm thử, mount vào cùng service tại /ui.

Gọi thẳng hàm trích xuất trong tiến trình (không qua HTTP) để tránh phụ thuộc
địa chỉ tự gọi chính mình khi chạy sau reverse proxy.
"""

from __future__ import annotations

import json
import time

import gradio as gr

from .. import converter as CV
from .. import extractor as EA
from .. import ner as NER

SAMPLE = json.dumps(
    {
        "chunks_original": [
            "**[SOURCE]** news : The National Assembly Building at 1 Doc Lap "
            "Street will open its doors to visitors this week. Opening hours "
            "are from 8:30 am to 4:30 pm.",
            "**[SOURCE]** mia : Nhà Quốc hội Việt Nam tọa lạc tại số 1 đường "
            "Độc Lập, phường Điện Biên, quận Ba Đình, Hà Nội.\nGiờ mở cửa từ "
            "8h00 đến 17h00 hằng ngày.",
            "**[SOURCE]** local : Chi nhánh phía Nam đặt tại số 135 Nam Kỳ "
            "Khởi Nghĩa, phường Bến Nghé, Quận 1, TP.HCM.",
            "**[SOURCE]** thongbao : Sau sáp nhập, trụ sở chuyển về xã Tam "
            "Hợp, Tỉnh Nghệ An.",
            "**[SOURCE]** youtube :  công  trình  này  xây  dựng  trong  5  "
            "năm\n{ts:42} \n và  đưa  vào  sử  dụng  từ  lâu.",
        ]
    },
    ensure_ascii=False,
    indent=2,
)

STATUS_ICON = {"ok": "✅ ok", "partial": "🟡 partial", "ambiguous": "🟠 ambiguous",
               "not_found": "🔴 not_found", "inferred": "🔵 inferred"}
ERA_ICON = {"legacy": "cũ (trước 7/2025)", "from_2025": "mới (từ 7/2025)"}
CONVERT_ICON = {
    "converted": "✅ converted",
    "already_new": "🔵 already_new",
    "province_only": "🟡 province_only",
    "failed": "🔴 failed",
}

STATUS_HELP = """
| status | nghĩa |
|---|---|
| `ok` | có phường/xã và tra được trong danh mục hành chính |
| `partial` | chỉ tới cấp tỉnh/huyện, thiếu cấp dưới |
| `ambiguous` | có phường nhưng không đủ thông tin định vị (`phường 1` có ở rất nhiều tỉnh) |
| `not_found` | ghi đủ cấp nhưng danh mục không có đơn vị này |
| `inferred` | suy luận từ ngữ cảnh tài liệu, **không** có trong câu gốc |
"""

CONVERT_HELP = """
| convert_status | nghĩa |
|---|---|
| `converted` | đổi thành công từ đơn vị cũ sang đơn vị mới |
| `already_new` | đầu vào vốn đã theo đơn vị mới (chuẩn hoá) |
| `province_only` | chỉ ra được cấp tỉnh |
| `failed` | không tra được trong bảng ánh xạ |
"""


def parse_input(raw: str):
    raw = raw.strip()
    if not raw:
        return []
    if raw[0] in "{[":
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            pass
        else:
            if isinstance(data, dict):
                return data.get("chunks_original") or data.get("chunks") or []
            if isinstance(data, list):
                return [c if isinstance(c, str) else json.dumps(c) for c in data]
    return [c.strip() for c in raw.split("\n\n") if c.strip()]


def excerpt(chunk, start, end, pad=30):
    a, b = max(0, start - pad), min(len(chunk), end + pad)
    return (("…" if a else "") + chunk[a:start] + "【" + chunk[start:end] + "】"
            + chunk[end:b] + ("…" if b < len(chunk) else "")).replace("\n", " ⏎ ")


def _ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 3)


def run(raw_input, engine, infer_context, slim_output, do_convert, repeat):
    chunks = parse_input(raw_input)
    if not chunks:
        raise gr.Error("Chưa có input. Dán JSON `chunks_original` hoặc text thuần.")

    hybrid = engine.startswith("hybrid")
    if hybrid and not NER.available():
        raise gr.Error("Image này không kèm thư viện model. Chọn engine 'rule', "
                       "hoặc build lại với --build-arg VARIANT=ner.")

    # ---- đo thời gian từng bước (giống gọi API extract / extract/hybrid) ----
    timing_rows = []
    device = None

    t0 = time.perf_counter()
    trace = EA.extract_with_trace(chunks, infer_context=infer_context)
    rule_locs = trace["locations"]
    rule_ms = _ms(t0)
    timing_rows.append([
        "rule", "/v1/extract", f"{rule_ms:.3f}",
        str(len(rule_locs)), "luật + danh mục",
    ])

    if hybrid:
        t0 = time.perf_counter()
        tagger = NER.get_tagger()
        load_ms = _ms(t0)
        if load_ms > 1:  # lần đầu nạp model mới đáng kể
            timing_rows.append([
                "ner-load", "(nạp model)", f"{load_ms:.3f}",
                "—", f"device=`{tagger.device}`",
            ])
        t0 = time.perf_counter()
        locs = NER.extract_hybrid(chunks, infer_context=infer_context,
                                  tagger=tagger)["locations"]
        hybrid_ms = _ms(t0)
        device = tagger.device
        timing_rows.append([
            "hybrid", "/v1/extract/hybrid", f"{hybrid_ms:.3f}",
            str(len(locs)), f"luật + NER trên `{device}`",
        ])
        extract_ms = hybrid_ms
        extract_engine = "hybrid"
    else:
        locs = rule_locs
        extract_ms = rule_ms
        extract_engine = "rule"

    convert_ms = 0.0
    converted = None
    if do_convert:
        t0 = time.perf_counter()
        converted = CV.convert_extracted(locs, keep_street=True)
        convert_ms = _ms(t0)
        path = ("/v1/extract_and_convert/hybrid" if hybrid
                else "/v1/extract_and_convert")
        n_ok = sum(1 for c in converted
                   if c["status"] in ("converted", "already_new"))
        timing_rows.append([
            "convert", path, f"{convert_ms:.3f}",
            str(n_ok), "ánh xạ cũ → sau sáp nhập 2025",
        ])

    total_ms = round(sum(float(r[2]) for r in timing_rows), 3)
    timing_rows.append([
        "TOTAL", "—", f"{total_ms:.3f}",
        str(len(locs)),
        f"extract={extract_engine}"
        + (f" + convert" if do_convert else ""),
    ])

    bench = (None if hybrid
             else EA.benchmark(chunks, infer_context, repeat=int(repeat)))

    # ---- tự kiểm tra vị trí ký tự ----
    verify = []
    bad = 0
    for l in locs:
        got = chunks[l["chunk_index"]][l["start_position"]:l["end_position"]]
        ok = got == l["value"]
        bad += not ok
        verify.append([
            "✅" if ok else "❌",
            f"#{l['chunk_index']} @ {l['start_position']}:{l['end_position']}",
            l["value"],
            got if not ok else "(khớp)",
        ])

    # ---- bảng kết quả (+ cột thời gian + convert nếu bật) ----
    table = []
    for i, l in enumerate(locs):
        row = [
            STATUS_ICON.get(l["status"], l["status"]),
            ERA_ICON.get(l.get("admin_era"), "—"),
            l["ward"] or "",
            l["district"] or "",
            l["province"] or "",
            f"#{l['chunk_index']} @ {l['start_position']}:{l['end_position']}",
            f"{extract_ms:.3f}",
            excerpt(chunks[l["chunk_index"]],
                    l["start_position"], l["end_position"]),
        ]
        if do_convert and converted is not None:
            c = converted[i]
            new = c.get("new") or {}
            row.extend([
                CONVERT_ICON.get(c["status"], c["status"]),
                new.get("full_address") or "",
                "⚠️" if new.get("ward_ambiguous") else "",
                f"{convert_ms:.3f}",
            ])
        else:
            row.extend(["", "", "", ""])
        table.append(row)

    spans = [[s["chunk_index"], f"{s['start']}:{s['end']}", s["kind"], s["text"]]
             for s in trace["subspans"]]

    # ---- summary ----
    if bench:
        timing_line = (f"benchmark rule **{bench['total_ms']:.3f} ms** "
                       f"({bench['chars_per_sec']:,} ký tự/giây, "
                       f"{bench['repeat']} vòng)")
    else:
        timing_line = (f"extract **{extract_ms:.3f} ms**"
                       + (f" · convert **{convert_ms:.3f} ms**"
                          if do_convert else "")
                       + f" · tổng **{total_ms:.3f} ms**"
                       + (f" trên `{device}`" if device else ""))

    summary = (
        f"engine **{'lai (luật + model)' if hybrid else 'luật + danh mục'}**"
        + (" · **convert → địa chỉ mới**" if do_convert else "")
        + f" · **{len(chunks)}** đoạn / "
        f"**{sum(len(c) for c in chunks):,}** ký tự → "
        f"**{len(locs)}** địa chỉ  \n"
        + timing_line + "  \n"
        + ("✅ **Tự kiểm tra: mọi vị trí ký tự đều khớp văn bản gốc.**"
           if bad == 0 else f"❌ **{bad} bản ghi lệch vị trí ký tự!**")
    )

    # ---- JSON output ----
    if do_convert and converted is not None:
        old_payload = EA.slim(locs) if slim_output else locs
        items = []
        for old_p, conv in zip(old_payload, converted):
            items.append({
                "old": old_p,
                "new": conv.get("new"),
                "convert_status": conv["status"],
                "note": conv.get("note"),
            })
        payload = {
            "items": items,
            "meta": {
                "n_chunks": len(chunks),
                "n_locations": len(locs),
                "engine": extract_engine,
                "timing_ms": {
                    "rule": rule_ms,
                    "extract": extract_ms,
                    "convert": convert_ms if do_convert else None,
                    "total": total_ms,
                },
            },
        }
    else:
        payload = {
            "locations": EA.slim(locs) if slim_output else locs,
            "meta": {
                "n_chunks": len(chunks),
                "n_locations": len(locs),
                "engine": extract_engine,
                "timing_ms": {
                    "rule": rule_ms,
                    "extract": extract_ms,
                    "total": total_ms,
                },
            },
        }

    return (summary, timing_rows, verify, table, spans,
            json.dumps(payload, ensure_ascii=False, indent=2))


def build_ui():
    with gr.Blocks(title="Trích xuất địa chỉ — self test") as demo:
        gr.Markdown("# 🗺️ Trích xuất địa chỉ Việt Nam — giao diện tự kiểm thử")
        gr.Markdown(
            "Cùng engine với API `POST /v1/extract` / `/v1/extract/hybrid` "
            "(và `/v1/extract_and_convert` khi bật convert). Output "
            "**span-faithful**: `chunk[start_position:end_position] == value`. "
            "Xem [`/docs`](/docs)."
        )

        with gr.Row():
            with gr.Column(scale=3):
                inp = gr.Textbox(
                    label="Input",
                    info='JSON {"chunks_original": [...]} hoặc text thuần '
                         "(mỗi đoạn cách nhau 1 dòng trống)",
                    lines=16, value=SAMPLE,
                )
            with gr.Column(scale=1):
                engine = gr.Radio(
                    label="Engine",
                    choices=["rule — luật + danh mục (nhanh)",
                             "hybrid — thêm model NER (recall cao hơn)"],
                    value="rule — luật + danh mục (nhanh)",
                    info="hybrid bắt thêm địa chỉ viết KHÔNG có tiền tố cấp. "
                         "Lần đầu phải nạp model.",
                )
                infer_context = gr.Checkbox(
                    label="Suy luận ngữ cảnh", value=False,
                    info="Gán tên đường vào phường/quận của tài liệu. "
                         "Là suy luận, có thể sai.")
                slim_output = gr.Checkbox(
                    label="Output gọn (8 trường)", value=True,
                    info="Tắt để xem thêm *_norm, mã hành chính, toạ độ.")
                do_convert = gr.Checkbox(
                    label="Convert → địa chỉ mới (sau sáp nhập 1/7/2025)",
                    value=False,
                    info="Giống /v1/extract_and_convert: mỗi địa chỉ kèm dạng "
                         "mới (bỏ cấp quận/huyện).",
                )
                repeat = gr.Slider(
                    label="Số vòng đo thời gian (chỉ engine rule)",
                    minimum=1, maximum=50, step=1, value=5,
                    info="Pipeline rule chạy cỡ micro-giây nên 1 vòng đo nhiễu.")
                btn = gr.Button("Trích xuất", variant="primary")

        summary = gr.Markdown()

        with gr.Accordion("⏱️ Thời gian chạy (rule / NER / convert)", open=True):
            gr.Markdown(
                "Đo từng bước tương ứng API: `/v1/extract` (rule), "
                "`/v1/extract/hybrid` (NER), `/v1/extract_and_convert` "
                "(khi bật convert). Cột **ms** là wall-clock một lần gọi.")
            t_timing = gr.Dataframe(
                headers=["bước", "API tương ứng", "ms", "n kết quả", "ghi chú"],
                column_widths=["12%", "28%", "12%", "12%", "36%"],
                wrap=True, interactive=False)

        with gr.Accordion("✅ Tự kiểm tra vị trí ký tự", open=True):
            gr.Markdown(
                "Cắt lại `chunk[start:end]` từ văn bản gốc rồi so với `value`.")
            t_verify = gr.Dataframe(
                headers=["", "chunk @ vị trí", "value", "cắt lại từ nguồn"],
                column_widths=["6%", "18%", "38%", "38%"],
                wrap=True, interactive=False)

        with gr.Accordion("Kết quả", open=True):
            t_main = gr.Dataframe(
                headers=[
                    "status", "thời kỳ", "phường/xã", "quận/huyện", "tỉnh/TP",
                    "chunk @ vị trí", "extract_ms", "ngữ cảnh",
                    "convert", "địa chỉ mới", "ambiguous?", "convert_ms",
                ],
                column_widths=["7%", "9%", "9%", "8%", "8%", "10%", "7%",
                               "14%", "8%", "12%", "4%", "4%"],
                wrap=True, interactive=False)
            gr.Markdown(STATUS_HELP + CONVERT_HELP)

        with gr.Accordion("Span đơn vị hành chính tìm được (bước trung gian)",
                          open=False):
            t_spans = gr.Dataframe(headers=["chunk", "vị trí", "cấp", "span"],
                                   wrap=True, interactive=False)

        out_json = gr.Code(label="Output JSON", language="json")

        btn.click(
            run,
            inputs=[inp, engine, infer_context, slim_output, do_convert, repeat],
            outputs=[summary, t_timing, t_verify, t_main, t_spans, out_json],
            api_name="extract_ui",
        )
    return demo
