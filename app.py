# ============================ STREAMLIT UI ============================
import streamlit as st
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

st.set_page_config(
    page_title="Tra cứu MST & BHXH",
    page_icon="🔎",
    layout="wide",
    initial_sidebar_state="expanded",
)

STATUS_LABELS = {
    "pending": "Chưa xử lý",
    "ok": "Thành công",
    "none": "Không có dữ liệu",
    "captcha": "Không giải được captcha",
    "err": "Lỗi",
}
OUTPUT_HEADERS = {
    "mst": ["Mã số thuế", "Tên người nộp thuế", "Cơ quan thuế quản lý", "Trạng thái MST"],
    "bhxh": ["Mã số BHXH", "Giới tính", "Năm sinh", "Mã hộ", "Địa chỉ"],
}
INPUT_HEADERS = {
    "mst": ["Mã số thuế / CCCD"],
    "bhxh": ["Tỉnh/TP", "CCCD", "Họ tên"],
}
DEFAULT_SHEET_ROWS = 20


def _blank_sheet(kind, n_rows=DEFAULT_SHEET_ROWS):
    cols = INPUT_HEADERS[kind]
    return pd.DataFrame([[""] * len(cols) for _ in range(n_rows)], columns=cols)


def _pad_sheet(df, kind, min_rows=DEFAULT_SHEET_ROWS):
    cols = INPUT_HEADERS[kind]
    out = df.reindex(columns=cols, fill_value="").fillna("").astype(str)
    if len(out) < min_rows:
        pad = pd.DataFrame(
            [[""] * len(cols) for _ in range(min_rows - len(out))],
            columns=cols,
        )
        out = pd.concat([out, pad], ignore_index=True)
    return out.reset_index(drop=True)


def _claim(user, key, default=None):
    try:
        return user.get(key, default)
    except Exception:
        return getattr(user, key, default)


def _google_identity():
    try:
        user = st.user
        if not getattr(user, "is_logged_in", False):
            return "", ""
        email = str(_claim(user, "email", "") or "").strip().lower()
        verified = _claim(user, "email_verified", False)
        issuer = str(_claim(user, "iss", "") or "")
        if str(verified).lower() not in ("true", "1"):
            return "", "Google chưa xác nhận email này đã được xác minh."
        if issuer and issuer not in ("https://accounts.google.com", "accounts.google.com"):
            return "", "Nhà cung cấp đăng nhập không hợp lệ. Chỉ chấp nhận tài khoản Google."
        if not email or "@" not in email:
            return "", "Google không trả về email hợp lệ."
        return email, ""
    except Exception:
        return "", "Chưa đăng nhập Google."


def _ensure_login():
    email, identity_error = _google_identity()
    if email:
        st.session_state["user_email"] = email
        return email

    st.title("🔎 Tra cứu MST & BHXH")
    st.info("Vui lòng đăng nhập bằng tài khoản Google đã được Admin cấp quyền.")
    if identity_error:
        st.warning(identity_error)
    if st.button("Đăng nhập Google", type="primary", use_container_width=True):
        try:
            st.login()
        except Exception as exc:
            st.error("Không thể khởi tạo đăng nhập Google. Kiểm tra cấu hình Secrets trên Streamlit Cloud. " + str(exc))
    st.caption("Chỉ xác thực email Google; không đọc hoặc xác thực tài khoản Windows.")
    st.stop()


def _check_user_access(email):
    status, perms, message = check_access(email)
    if status == "error":
        st.error(message or "Không kiểm tra được quyền truy cập.")
        st.stop()
    if status != "ok" or not any(perms.values()):
        st.error(message or (APP_DENIED + f"\n\nTài khoản: {email}"))
        st.stop()
    return perms


def _load_upload(uploaded_file, kind):
    if uploaded_file is None:
        return _blank_sheet(kind)
    name = uploaded_file.name.lower()
    try:
        if name.endswith(".csv"):
            try:
                df = pd.read_csv(uploaded_file, dtype=str, keep_default_na=False, encoding="utf-8-sig")
            except UnicodeDecodeError:
                uploaded_file.seek(0)
                df = pd.read_csv(uploaded_file, dtype=str, keep_default_na=False, encoding="cp1258")
        else:
            df = pd.read_excel(uploaded_file, dtype=str).fillna("")
    except Exception as exc:
        st.error(f"Không đọc được file: {exc}")
        return _blank_sheet(kind)

    expected = INPUT_HEADERS[kind]
    normalized = {strip_accents(str(c)).lower().replace(" ", "").replace("/", ""): c for c in df.columns}
    aliases = {
        "mst": [
            ("masothuecccd", "masothue", "mst", "cccd"),
        ],
        "bhxh": [
            ("tinhtp", "tinh", "thanhpho", "province"),
            ("cccd", "socccd", "cmnd", "sohochieu"),
            ("hoten", "hovaten", "ten", "fullname"),
        ],
    }
    mapped = {}
    for idx, options in enumerate(aliases[kind]):
        found = next((normalized[o] for o in options if o in normalized), None)
        if found is not None:
            mapped[expected[idx]] = df[found].astype(str)
        elif idx < len(df.columns):
            mapped[expected[idx]] = df.iloc[:, idx].astype(str)
        else:
            mapped[expected[idx]] = ""
    return _pad_sheet(pd.DataFrame(mapped).fillna(""), kind)


def _normalize_input(df, kind):
    cols = INPUT_HEADERS[kind]
    out = _pad_sheet(df, kind)
    if kind == "mst":
        out[cols[0]] = out[cols[0]].map(lambda x: mst_norm("code", x))
    else:
        out["Tỉnh/TP"] = out["Tỉnh/TP"].map(lambda x: bhxh_norm("tinh", x))
        out["CCCD"] = out["CCCD"].map(lambda x: bhxh_norm("cccd", x))
        out["Họ tên"] = out["Họ tên"].map(lambda x: bhxh_norm("ten", x))
    return out


def _validate_row(row, kind):
    if kind == "mst":
        return mst_validate([row.get("Mã số thuế / CCCD", "")])
    return bhxh_validate([
        row.get("Tỉnh/TP", ""),
        row.get("CCCD", ""),
        row.get("Họ tên", ""),
    ])


def _report_usage(count, email):
    try:
        usage_url = st.secrets.get("TRA_CUU_USAGE_URL", USAGE_URL)
        usage_key = st.secrets.get("TRA_CUU_USAGE_KEY", "")
    except Exception:
        usage_url, usage_key = USAGE_URL, ""
    if not usage_url or not usage_key or count <= 0:
        return
    try:
        requests.post(
            usage_url,
            timeout=15,
            json={
                "key": usage_key,
                "email": email,
                "count": int(count),
                "app": APP_NAME,
                "version": APP_VERSION,
            },
        )
    except Exception:
        pass


def _build_combined_sheet(input_df, records, kind):
    """Ghép cột nhập liệu + cột kết quả + trạng thái thành 1 bảng sheet thống nhất."""
    in_cols = INPUT_HEADERS[kind]
    out_cols = OUTPUT_HEADERS[kind]
    all_cols = ["STT"] + in_cols + out_cols + ["Kết quả tra cứu", "Ghi chú"]
    rec_by_row = {int(r.get("_row_id", 0)): r for r in records}

    rows = []
    for idx in range(len(input_df)):
        row_no = idx + 1
        in_vals = [str(input_df.iloc[idx][c] or "") for c in in_cols]
        rec = rec_by_row.get(row_no)
        if not rec:
            has_data = any(v.strip() for v in in_vals)
            err = _validate_row(dict(zip(in_cols, in_vals)), kind) if has_data else ""
            status_txt = err if err else ("Chưa xử lý" if has_data else "")
            rows.append([row_no] + in_vals + [""] * len(out_cols) + [status_txt, ""])
        else:
            res_list = rec.get("results") or [[]]
            for k, res in enumerate(res_list):
                st_label = STATUS_LABELS.get(rec.get("status"), rec.get("status", "")) if k == 0 else "↳ Kết quả phụ"
                note_txt = rec.get("note", "") if k == 0 else ""
                out_vals = [res[j] if j < len(res) else "" for j in range(len(out_cols))]
                rows.append([row_no if k == 0 else "↳"] + in_vals + out_vals + [st_label, note_txt])
    return pd.DataFrame(rows, columns=all_cols)


def _excel_bytes(df, kind):
    wb = Workbook()
    ws = wb.active
    ws.title = "Kết quả"
    ws.append(list(df.columns))
    for row in df.itertuples(index=False, name=None):
        ws.append([("" if pd.isna(v) else str(v)) for v in row])
    side = Side(style="thin", color="BFC9D6")
    border = Border(left=side, right=side, top=side, bottom=side)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E79")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
    ws.row_dimensions[1].height = 30
    stripe = PatternFill("solid", fgColor="F7F9FC")
    for ridx, row in enumerate(ws.iter_rows(min_row=2), 2):
        for cell in row:
            cell.border = border
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            if ridx % 2 == 1:
                cell.fill = stripe
    for col_cells in ws.columns:
        letter = col_cells[0].column_letter
        width = max(len(str(c.value or "")) for c in col_cells) + 3
        ws.column_dimensions[letter].width = min(max(10, width), 55)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)
    return bio.getvalue()


def _init_state():
    defaults = {
        "mst_base_df": _blank_sheet("mst"),
        "bhxh_base_df": _blank_sheet("bhxh"),
        "mst_editor_ver": 0,
        "bhxh_editor_ver": 0,
        "mst_results": [],
        "bhxh_results": [],
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def _render_lookup(kind, permitted, email):
    cfg = MST_CFG if kind == "mst" else BHXH_CFG
    title = cfg["tab"]
    base_key = f"{kind}_base_df"
    ver_key = f"{kind}_editor_ver"
    result_key = f"{kind}_results"

    st.subheader(title)
    if not permitted:
        st.warning("Tài khoản chưa được cấp quyền sử dụng chức năng này.")
        return

    with st.container(border=True):
        c_up, c_load, c_tpl, c_add = st.columns([2.6, 1.1, 1.1, 1.2])
        with c_up:
            uploaded = st.file_uploader(
                "Nạp nhanh từ file Excel / CSV",
                type=["xlsx", "xlsm", "xls", "csv"],
                key=f"{kind}_upload",
                label_visibility="collapsed",
            )
        with c_load:
            if st.button("Nạp file vào bảng", key=f"{kind}_load", use_container_width=True):
                if uploaded is None:
                    st.warning("Vui lòng chọn file trước khi nạp.")
                else:
                    st.session_state[base_key] = _normalize_input(_load_upload(uploaded, kind), kind)
                    st.session_state[result_key] = []
                    st.session_state[ver_key] += 1
                    st.rerun()
        with c_tpl:
            template_df = pd.DataFrame(columns=INPUT_HEADERS[kind])
            st.download_button(
                "Tải file mẫu",
                data=_excel_bytes(template_df, kind),
                file_name=f"Mau_Nhap_{kind.upper()}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key=f"{kind}_template",
                use_container_width=True,
            )
        with c_add:
            if st.button("+ Thêm 20 dòng", key=f"{kind}_add_rows", use_container_width=True):
                cur_df = _normalize_input(st.session_state.get(f"{kind}_live_df", st.session_state[base_key]), kind)
                extra = _blank_sheet(kind, 20)
                st.session_state[base_key] = pd.concat([cur_df, extra], ignore_index=True)
                st.session_state[ver_key] += 1
                st.rerun()

        st.markdown("**Bảng nhập liệu (nhập trực tiếp hoặc dán Ctrl+V từ Excel)**")
        # Tách riêng base_df (nguồn khởi tạo widget) và key động theo version để không bao giờ
        # ghi đè state đang nhập khi Streamlit rerun.
        editor_widget_key = f"{kind}_grid_v{st.session_state[ver_key]}"
        edited_df = st.data_editor(
            st.session_state[base_key],
            num_rows="dynamic",
            use_container_width=True,
            height=430,
            key=editor_widget_key,
            column_config={
                c: st.column_config.TextColumn(c, width="medium")
                for c in INPUT_HEADERS[kind]
            },
        )
        st.session_state[f"{kind}_live_df"] = edited_df

        b1, b2, b3 = st.columns([1.4, 1.3, 3.3])
        with b1:
            start = st.button("▶ Bắt đầu tra cứu", type="primary", key=f"{kind}_start", use_container_width=True)
        with b2:
            retry_all = st.button("↻ Tra cứu lại tất cả", key=f"{kind}_retry_all", use_container_width=True)
        with b3:
            clear = st.button("Xóa bảng nhập", key=f"{kind}_clear", use_container_width=True)

    if clear:
        st.session_state[base_key] = _blank_sheet(kind)
        st.session_state[f"{kind}_live_df"] = _blank_sheet(kind)
        st.session_state[result_key] = []
        st.session_state[ver_key] += 1
        st.rerun()

    if start or retry_all:
        norm_df = _normalize_input(edited_df, kind)
        st.session_state[base_key] = norm_df
        st.session_state[ver_key] += 1

        records_raw = norm_df.to_dict("records")
        non_empty = [(idx, r) for idx, r in enumerate(records_raw) if any(str(v).strip() for v in r.values())]

        if not non_empty:
            st.warning("Vui lòng nhập hoặc dán ít nhất một dòng dữ liệu.")
        else:
            rows = []
            invalid = []
            previous_records = {
                int(rec.get("_row_id", 0)): rec
                for rec in st.session_state.get(result_key, [])
            }
            preserved_records = {}

            for idx, row in non_empty:
                row_id = idx + 1
                values = [str(row.get(c, "") or "") for c in INPUT_HEADERS[kind]]
                err = _validate_row(row, kind)
                if err:
                    invalid.append(f"Dòng {row_id}: {err}")
                    continue
                old = previous_records.get(row_id)
                unchanged = bool(old) and old.get("_source_values") == values
                if not retry_all and unchanged and old.get("status") in ("ok", "none"):
                    preserved_records[row_id] = old
                    continue
                rows.append({
                    "id": row_id,
                    "vals": values,
                    "source": row,
                    "source_values": values,
                })

            if invalid:
                st.warning("Các dòng chưa hợp lệ sẽ được giữ lại và bỏ qua khi gửi tra cứu:")
                st.caption(" | ".join(invalid[:10]))

            if not rows:
                if preserved_records:
                    st.session_state[result_key] = [preserved_records[i] for i in sorted(preserved_records)]
                    st.info("Tất cả các dòng hợp lệ đã có kết quả. Bấm 'Tra cứu lại tất cả' nếu muốn quét lại.")
                else:
                    st.error("Không có dòng hợp lệ để tra cứu.")
            else:
                q = queue.Queue()
                stop_evt = threading.Event()
                sched = Scheduler(q)
                row_by_id = {r["id"]: r for r in rows}

                for row in rows:
                    item = cfg["make_item"](row)
                    if kind == "bhxh" and item.get("auto"):
                        plan = auto_province_plan(item["cccd"])
                        sched.add_auto(item, plan, ["todo"] * len(plan))
                    else:
                        sched.add_full(item)

                worker_count = min(N_WORKERS, len(rows))
                workers = [
                    threading.Thread(
                        target=run_worker,
                        args=(cfg, sched, q, stop_evt, i),
                        daemon=True,
                    )
                    for i in range(worker_count)
                ]

                progress = st.progress(0, text="Đang khởi tạo OCR & kết nối máy chủ...")
                status_box = st.empty()
                result_by_id = {}
                done_workers = 0
                completed_ids = set()
                reasons = []

                for w in workers:
                    w.start()

                while done_workers < worker_count:
                    try:
                        msg = q.get(timeout=0.25)
                    except queue.Empty:
                        continue

                    event = msg[0]
                    if event == "prov_found":
                        _, rid, province_name = msg
                        if rid in row_by_id:
                            row_by_id[rid]["source"]["Tỉnh/TP"] = province_name
                            st.session_state[base_key].at[rid - 1, "Tỉnh/TP"] = province_name
                    elif event == "result":
                        _, rid, result_rows, status, note = msg
                        source_row = dict(row_by_id.get(rid, {}).get("source", {}))
                        result_rows = [
                            [proper(x, j in (2, 3) if kind == "mst" else False) for j, x in enumerate(res)]
                            for res in (result_rows or [])
                        ]
                        result_by_id[rid] = {
                            **source_row,
                            "_row_id": rid,
                            "_source_values": [str(source_row.get(c, "") or "") for c in INPUT_HEADERS[kind]],
                            "results": result_rows,
                            "status": status,
                            "note": note,
                        }
                        completed_ids.add(rid)
                        progress.progress(
                            len(completed_ids) / max(1, len(rows)),
                            text=f"Đã xử lý {len(completed_ids)}/{len(rows)} dòng",
                        )
                        status_box.info(f"Dòng {rid}: {STATUS_LABELS.get(status, status)}")
                    elif event == "done":
                        done_workers += 1
                        reasons.append(msg[1])

                for w in workers:
                    w.join(timeout=1)

                merged_records = {**preserved_records, **result_by_id}
                st.session_state[result_key] = [merged_records[i] for i in sorted(merged_records)]
                if result_by_id:
                    _report_usage(len(result_by_id), email)

                if any(r == "ratelimit" for r in reasons):
                    status_box.warning("Máy chủ giới hạn tốc độ (HTTP 429). Vui lòng chờ ít phút rồi bấm tiếp tục.")
                else:
                    status_box.success(f"Hoàn tất tra cứu {len(result_by_id)} dòng.")
                st.rerun()

    # Hiển thị bảng tổng hợp đầy đủ các cột nhập + kết quả (giống ExcelGrid trên desktop)
    records = st.session_state.get(result_key, [])
    current_input = _normalize_input(st.session_state.get(f"{kind}_live_df", st.session_state[base_key]), kind)
    has_any_input = any(
        any(str(v).strip() for v in r.values())
        for r in current_input.to_dict("records")
    )

    if records or has_any_input:
        st.divider()
        combined_df = _build_combined_sheet(
            current_input[current_input.apply(lambda r: any(str(v).strip() for v in r), axis=1)].reset_index(drop=True)
            if not records else current_input.iloc[:max(len(records), len(current_input[current_input.apply(lambda r: any(str(v).strip() for v in r), axis=1)]))],
            records,
            kind,
        )
        # Chỉ giữ các dòng có dữ liệu nhập hoặc kết quả
        combined_df = combined_df[
            combined_df[INPUT_HEADERS[kind] + OUTPUT_HEADERS[kind] + ["Kết quả tra cứu"]]
            .apply(lambda r: any(str(v).strip() for v in r), axis=1)
        ].reset_index(drop=True)

        if records:
            ok_count = sum(1 for r in records if r["status"] == "ok")
            no_count = sum(1 for r in records if r["status"] == "none")
            err_count = len(records) - ok_count - no_count
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Tổng dòng đã tra", len(records))
            m2.metric("Thành công", ok_count)
            m3.metric("Không có dữ liệu", no_count)
            m4.metric("Lỗi / CAPTCHA", err_count)

        st.markdown("**Bảng kết quả tổng hợp (Cột nhập liệu + Cột kết quả 🔒)**")
        st.dataframe(combined_df, use_container_width=True, hide_index=True, height=450)

        if not combined_df.empty:
            filename = (
                f"{MST_CFG['prefix'] if kind == 'mst' else BHXH_CFG['prefix']}_"
                f"{dt.datetime.now():%Y%m%d_%H%M}.xlsx"
            )
            st.download_button(
                "⬇ Xuất file Excel (.XLSX)",
                data=_excel_bytes(combined_df, kind),
                file_name=filename,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key=f"{kind}_download",
            )


def main():
    email = _ensure_login()
    perms = _check_user_access(email)
    _init_state()

    st.markdown("""
    <style>
    .stApp { background: #F1F4F9; color: #1F2937; }
    [data-testid="stHeader"] { background: rgba(255,255,255,0.92); }
    .block-container { padding-top: 1.0rem; max-width: 1600px; padding-bottom: 2rem; }
    .app-banner {
        background: #1F4E79; color: white; padding: 14px 22px;
        border-radius: 8px; margin-bottom: 14px;
        display:flex; justify-content:space-between; align-items:center;
    }
    .app-banner-title { font-size: 1.35rem; font-weight: 700; }
    .app-banner-meta { color:#DCE7F3; font-size:.82rem; }
    div[data-testid="stMetric"] {
        background: white; border: 1px solid #DCE3EC; padding: 12px 16px;
        border-radius: 8px;
    }
    div[data-testid="stDataEditor"], div[data-testid="stDataFrame"] {
        border: 1px solid #DCE3EC; border-radius: 7px; overflow:hidden;
    }
    div.stButton > button[kind="primary"] {
        background:#16A34A; border-color:#16A34A; color:white; font-weight:600;
    }
    div.stButton > button { border-radius:6px; }
    section[data-testid="stSidebar"] { background:#FFFFFF; }
    </style>
    """, unsafe_allow_html=True)

    st.markdown(
        f'<div class="app-banner"><div class="app-banner-title">Tra cứu MST &amp; BHXH</div>'
        f'<div class="app-banner-meta">Phiên bản {APP_VERSION} · {fmt_date(APP_RELEASE_DATE)}</div></div>',
        unsafe_allow_html=True,
    )

    if "version_check_result" not in st.session_state:
        try:
            st.session_state["version_check_result"] = check_app_version()
        except Exception as exc:
            st.session_state["version_check_result"] = ("error", {}, str(exc))

    v_status, v_info, _ = st.session_state["version_check_result"]
    if v_status == "ok" and v_info.get("has_update"):
        mandatory = bool(v_info.get("mandatory"))
        update_text = (
            f"Đã có phiên bản mới **{v_info.get('latest_version', '')}** "
            f"(ngày {v_info.get('released_date', 'không rõ')})."
        )
        if mandatory:
            st.error(update_text + " Phiên bản hiện tại đã hết hiệu lực. Vui lòng cập nhật.")
            st.stop()
        else:
            st.info(update_text)

    with st.sidebar:
        st.markdown("### Tài khoản")
        st.write(email)
        st.markdown("### Quyền truy cập")
        st.write("MST: " + ("Được phép" if perms.get("mst") else "Chưa cấp quyền"))
        st.write("BHXH: " + ("Được phép" if perms.get("bhxh") else "Chưa cấp quyền"))
        if st.button("Đăng xuất", use_container_width=True):
            try:
                st.logout()
            except Exception:
                st.session_state.clear()
                st.rerun()
        st.divider()
        st.markdown("**Liên hệ Admin**")
        st.write(ADMIN_NAME)
        st.write(ADMIN_PHONE)
        st.divider()
        st.caption("Tra cứu MST & BHXH · " + APP_VERSION)

    tab_mst, tab_bhxh = st.tabs(["  🧾 Tra cứu MST  ", "  🛡️ Tra cứu BHXH  "])
    with tab_mst:
        _render_lookup("mst", bool(perms.get("mst")), email)
    with tab_bhxh:
        _render_lookup("bhxh", bool(perms.get("bhxh")), email)


if __name__ == "__main__":
    main()