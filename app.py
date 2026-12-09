from datetime import datetime, timedelta, timezone
import gspread
import pandas as pd
import streamlit as st

TW_TZ = timezone(timedelta(hours=8))

# ==========================================
# 1. 系統基本設定與檢核規則定義
# ==========================================
st.set_page_config(
    page_title="靈性諮商實習工時紀錄及查詢系統",
    page_icon="📋",
    layout="wide",
)

SHEET_ID = "1iX52_JmAP0WnmxMro6Jmsnukk7-vCeUo950q0yL-pzI"
CATEGORIES = [
    "1.研習課程",
    "2.抵免",
    "3.演講",
    "4.帶團體",
    "5.個別協談",
]

RULES = {
    "1.研習課程": {"type": "max", "limit": 60, "desc": "採計上限 60 小時"},
    "2.抵免": {"type": "max", "limit": 60, "desc": "採計上限 60 小時"},
    "3.演講": {"type": "min", "limit": 2, "desc": "門檻至少 2 小時"},
    "4.帶團體": {"type": "min", "limit": 4, "desc": "門檻至少 4 小時"},
    "5.個別協談": {"type": "min", "limit": 42, "desc": "門檻至少 42 小時"},
}
TOTAL_REQUIRED = 108

# ==========================================
# 2. 連接 Google Sheets 資料庫
# ==========================================
@st.cache_resource
def init_connection():
    try:
        if "gcp_service_account" in st.secrets:
            client = gspread.service_account_from_dict(
                st.secrets["gcp_service_account"]
            )
            return client.open_by_key(SHEET_ID)
    except Exception:
        pass

    client = gspread.service_account(filename="credentials.json")
    return client.open_by_key(SHEET_ID)

try:
    sheet = init_connection()
    users_ws = sheet.worksheet("users")
    logs_ws = sheet.worksheet("logs")
except Exception as e:
    st.error(f"無法連接至 Google 試算表，請檢查憑證與共用設定。錯誤訊息：{e}")
    st.stop()

def get_data():
    users_raw = users_ws.get_all_records()
    logs_raw = logs_ws.get_all_records()

    users_df = pd.DataFrame(users_raw)
    if not users_df.empty:
        users_df["sheet_row"] = users_df.index + 2
        users_df["account"] = users_df["account"].astype(str).str.strip()
        users_df["password"] = users_df["password"].astype(str).str.strip()
        users_df["name"] = users_df["name"].astype(str).str.strip()
        users_df["role"] = users_df["role"].astype(str).str.strip()

    logs_df = pd.DataFrame(logs_raw)
    if not logs_df.empty:
        logs_df["sheet_row"] = logs_df.index + 2
        logs_df["account"] = logs_df["account"].astype(str).str.strip()
        logs_df["hours"] = pd.to_numeric(
            logs_df["hours"], errors="coerce"
        ).fillna(0.0)

    return users_df, logs_df

# ==========================================
# 3. 5大類別上下限檢核與總時數計算
# ==========================================
def evaluate_hours(student_logs):
    summary = {}
    valid_total = 0.0
    raw_total = 0.0

    for cat in CATEGORIES:
        cat_sum = (
            float(student_logs[student_logs["category"] == cat]["hours"].sum())
            if not student_logs.empty
            else 0.0
        )
        raw_total += cat_sum
        rule = RULES[cat]

        if rule["type"] == "max":
            counted = min(cat_sum, float(rule["limit"]))
            if cat_sum > rule["limit"]:
                status = f"⚠️ 已達採計上限 (原始 {round(cat_sum, 1)}h，採計 {round(counted, 1)}h)"
            else:
                status = f"✅ 符合規範 (上限 {rule['limit']}h)"
        else:
            counted = cat_sum
            diff = rule["limit"] - cat_sum
            if cat_sum >= rule["limit"]:
                status = f"✅ 已達標 (門檻 {rule['limit']}h)"
            else:
                status = f"❌ 尚缺 {round(diff, 1)}h (門檻 {rule['limit']}h)"

        valid_total += counted
        summary[cat] = {
            "raw": round(cat_sum, 1),
            "counted": round(counted, 1),
            "status": status,
        }

    min_passed = all(
        summary[c]["raw"] >= RULES[c]["limit"]
        for c in CATEGORIES
        if RULES[c]["type"] == "min"
    )
    total_passed = round(valid_total, 1) >= TOTAL_REQUIRED
    is_qualified = min_passed and total_passed

    return summary, round(raw_total, 1), round(valid_total, 1), is_qualified

# ==========================================
# 4. 登入狀態管理與登入畫面
# ==========================================
if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
    st.session_state.user_info = {}

if not st.session_state.logged_in:
    st.title("🎓 靈性諮商實習工時紀錄及查詢系統")
    st.markdown("請輸入您的學號 / 職員編號與密碼登入系統：")

    with st.form("login_form"):
        acc = st.text_input("帳號 (學號 / 職員編號)").strip()
        pwd = st.text_input("密碼", type="password").strip()
        submitted = st.form_submit_button("登入系統")

        if submitted:
            users_df, _ = get_data()
            if users_df.empty:
                st.error("資料庫中尚無任何帳號資料，請聯繫管理員。")
            else:
                matched = users_df[
                    (users_df["account"] == acc) & (users_df["password"] == pwd)
                ]
                if not matched.empty:
                    st.session_state.logged_in = True
                    st.session_state.user_info = matched.iloc[0].to_dict()
                    st.rerun()
                else:
                    st.error("帳號或密碼錯誤，請重新輸入。")
    st.stop()

# ==========================================
# 5. 已登入主畫面與側邊欄
# ==========================================
user = st.session_state.user_info
users_df, logs_df = get_data()

with st.sidebar:
    st.header(f"👋 您好，{user['name']}")
    role_label = (
        "👨‍🏫 主管 / 老師職員" if user["role"] == "staff" else "🧑‍🎓 實習學員"
    )
    st.info(f"身分：{role_label}\n\n帳號：{user['account']}")

    if st.button("🚪 登出系統", use_container_width=True):
        st.session_state.logged_in = False
        st.session_state.user_info = {}
        st.rerun()

# ==========================================
# 視角 A：實習學員介面 (增刪修 + 檢核 + 改密碼)
# ==========================================
if user["role"] == "student":
    st.title("📊 我的實習工時儀表板")

    my_logs = (
        logs_df[logs_df["account"] == user["account"]].copy()
        if not logs_df.empty
        else pd.DataFrame()
    )
    summary, raw_total, valid_total, is_qualified = evaluate_hours(my_logs)

    col1, col2, col3 = st.columns(3)
    col1.metric(
        "有效採計總時數 (目標 108h)",
        f"{valid_total} 小時",
        delta=(
            "已達 108h 門檻"
            if valid_total >= TOTAL_REQUIRED
            else f"尚缺 {round(TOTAL_REQUIRED - valid_total, 1)}h"
        ),
        delta_color="normal" if valid_total >= TOTAL_REQUIRED else "inverse",
    )
    col2.metric("原始登錄總時數", f"{raw_total} 小時")
    col3.metric(
        "實習畢業門檻總判定",
        "🎉 全部達標" if is_qualified else "⏳ 尚未達標",
    )

    st.progress(min(valid_total / TOTAL_REQUIRED, 1.0))

    st.subheader("📌 5 大類別上下限檢核")
    cat_cols = st.columns(5)
    for idx, cat in enumerate(CATEGORIES):
        with cat_cols[idx]:
            st.markdown(f"**{cat}**")
            st.write(f"採計：**{summary[cat]['counted']}** h")
            st.caption(summary[cat]["status"])

    st.divider()

    tab1, tab2, tab3 = st.tabs([
        "➕ 新增工時紀錄",
        "✏️ 查詢 / 修改 / 刪除明細",
        "🔑 修改個人密碼",
    ])

    # --- 分頁 1：新增工時 ---
    with tab1:
        with st.form("add_log_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            work_date = c1.date_input(
                "實習日期", datetime.now(TW_TZ), format="YYYY/MM/DD"
            )
            category = c2.selectbox("實習類別", CATEGORIES)
            hours = c3.number_input(
                "時數 (小時)",
                min_value=0.5,
                max_value=24.0,
                step=0.5,
                value=1.0,
            )
            notes = st.text_input("活動名稱 / 服務內容簡述 (必填)")

            submit_log = st.form_submit_button("✅ 送出登錄")
            if submit_log:
                if not notes.strip():
                    st.warning("⚠️ 請填寫活動名稱或服務內容簡述！")
                else:
                    now_str = datetime.now(TW_TZ).strftime("%Y/%m/%d %H:%M:%S")
                    work_date_str = work_date.strftime("%Y/%m/%d")
                    new_row = [
                        now_str,
                        user["account"],
                        user["name"],
                        work_date_str,
                        category,
                        float(hours),
                        notes.strip(),
                    ]
                    logs_ws.append_row(new_row)
                    st.success("✅ 工時已成功新增至雲端資料庫！")
                    st.rerun()

    # --- 分頁 2：查詢、修改、刪除已登錄明細 ---
    with tab2:
        if my_logs.empty:
            st.info("目前尚無任何登錄紀錄。")
        else:
            st.markdown("#### 📋 已登錄紀錄總表")
            display_df = my_logs[
                ["date", "category", "hours", "notes", "timestamp"]
            ].sort_values(by="date", ascending=False)
            display_df.columns = [
                "實習日期",
                "實習類別",
                "時數",
                "內容簡述",
                "最後更新時間",
            ]
            st.dataframe(display_df, use_container_width=True, hide_index=True)

            st.divider()
            st.markdown("#### 🛠️ 修改或刪除單筆紀錄")

            sorted_my_logs = my_logs.sort_values(
                by=["date", "sheet_row"], ascending=[False, False]
            )
            record_options = {
                f"{row['date']} ｜ {row['category']} ｜ {row['hours']}h ｜ {row['notes']} (列#{row['sheet_row']})": int(
                    row["sheet_row"]
                )
                for _, row in sorted_my_logs.iterrows()
            }

            selected_label = st.selectbox(
                "請選擇要修改或刪除的紀錄：", list(record_options.keys())
            )
            target_row_num = record_options[selected_label]
            target_record = sorted_my_logs[
                sorted_my_logs["sheet_row"] == target_row_num
            ].iloc[0]

            with st.form("edit_delete_form"):
                ec1, ec2, ec3 = st.columns(3)
                try:
                    default_date = pd.to_datetime(target_record["date"]).date()
                except Exception:
                    default_date = datetime.now(TW_TZ).date()

                new_date = ec1.date_input(
                    "修改日期", value=default_date, format="YYYY/MM/DD"
                )
                cat_idx = (
                    CATEGORIES.index(target_record["category"])
                    if target_record["category"] in CATEGORIES
                    else 0
                )
                new_cat = ec2.selectbox("修改類別", CATEGORIES, index=cat_idx)
                new_hours = ec3.number_input(
                    "修改時數 (小時)",
                    min_value=0.5,
                    max_value=24.0,
                    step=0.5,
                    value=float(target_record["hours"]),
                )
                new_notes = st.text_input(
                    "修改內容簡述", value=str(target_record["notes"])
                )

                btn_col1, btn_col2 = st.columns(2)
                save_btn = btn_col1.form_submit_button(
                    "💾 儲存修改", use_container_width=True
                )
                del_btn = btn_col2.form_submit_button(
                    "🗑️ 刪除此筆紀錄", use_container_width=True
                )

                if save_btn:
                    if not new_notes.strip():
                        st.warning("⚠️ 內容簡述不能為空白！")
                    else:
                        now_str = datetime.now(TW_TZ).strftime(
                            "%Y/%m/%d %H:%M:%S"
                        )
                        new_date_str = new_date.strftime("%Y/%m/%d")
                        logs_ws.update(
                            f"A{target_row_num}:G{target_row_num}",
                            [[
                                now_str,
                                user["account"],
                                user["name"],
                                new_date_str,
                                new_cat,
                                float(new_hours),
                                new_notes.strip(),
                            ]],
                        )
                        st.success("✅ 紀錄已成功更新！")
                        st.rerun()

                if del_btn:
                    logs_ws.delete_rows(target_row_num)
                    st.success("🗑️ 該筆紀錄已永久刪除！")
                    st.rerun()

    # --- 分頁 3：學員修改個人密碼 ---
    with tab3:
        st.markdown("#### 🔑 變更登入密碼")
        with st.form("change_password_form", clear_on_submit=True):
            old_pwd = st.text_input("請輸入目前舊密碼", type="password").strip()
            new_pwd = st.text_input("請輸入新密碼", type="password").strip()
            confirm_pwd = st.text_input(
                "請再次輸入新密碼確認", type="password"
            ).strip()
            pwd_submit = st.form_submit_button("確認變更密碼")

            if pwd_submit:
                latest_user = users_df[users_df["account"] == user["account"]]
                if latest_user.empty:
                    st.error("找不到您的帳號資料，請聯繫管理員。")
                else:
                    current_db_pwd = str(latest_user.iloc[0]["password"])
                    user_sheet_row = int(latest_user.iloc[0]["sheet_row"])

                    if old_pwd != current_db_pwd:
                        st.error("❌ 目前舊密碼輸入錯誤！")
                    elif not new_pwd:
                        st.warning("⚠️ 新密碼不能為空白！")
                    elif new_pwd != confirm_pwd:
                        st.error("❌ 兩次輸入的新密碼不一致！")
                    else:
                        users_ws.update_cell(user_sheet_row, 2, new_pwd)
                        st.session_state.user_info["password"] = new_pwd
                        st.success(
                            "✅ 密碼已成功變更！下次登入請使用新密碼。"
                        )

# ==========================================
# 視角 B：主管 / 老師職員管理介面
# ==========================================
elif user["role"] == "staff":
    st.title("🏫 主管查詢後台：全體學員實習時數總覽")

    students = users_df[users_df["role"] == "student"]

    if students.empty:
        st.warning(
            "目前 users 資料表中沒有任何學員資料 (role 需設為 student)。"
        )
    else:
        overview_list = []
        for _, stu in students.iterrows():
            s_acc = stu["account"]
            s_name = stu["name"]
            s_logs = (
                logs_df[logs_df["account"] == s_acc]
                if not logs_df.empty
                else pd.DataFrame()
            )
            summary, raw_tot, valid_tot, is_ok = evaluate_hours(s_logs)

            overview_list.append({
                "學號": s_acc,
                "姓名": s_name,
                "1.研習(<=60)": summary["1.研習課程"]["counted"],
                "2.抵免(<=60)": summary["2.抵免"]["counted"],
                "3.演講(>=2)": summary["3.演講"]["raw"],
                "4.帶團體(>=4)": summary["4.帶團體"]["raw"],
                "5.個別協談(>=42)": summary["5.個別協談"]["raw"],
                "有效總時數(>=108)": valid_tot,
                "原始總時數": raw_tot,
                "畢業門檻狀態": "✅ 達標" if is_ok else "❌ 未達標",
            })

        overview_df = pd.DataFrame(overview_list)
        st.subheader("📋 全體學員時數檢核總表")
        st.dataframe(overview_df, use_container_width=True, hide_index=True)

        csv_overview = overview_df.to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            "📥 下載全體學員檢核總表 (CSV)",
            csv_overview,
            f"靈性諮商實習總表_{datetime.now(TW_TZ).strftime('%Y%m%d')}.csv",
            "text/csv",
        )

        st.divider()

        st.subheader("🔍 查詢詳細登錄紀錄")
        filter_options = ["全部學員"] + [
            f"{row['account']} - {row['name']}" for _, row in students.iterrows()
        ]
        selected_filter = st.selectbox("選擇要檢視的學員：", filter_options)

        if not logs_df.empty:
            filtered_logs = logs_df.copy()
            if selected_filter != "全部學員":
                target_acc = selected_filter.split(" - ")[0]
                filtered_logs = filtered_logs[
                    filtered_logs["account"] == target_acc
                ]

            show_logs = filtered_logs[
                ["account", "name", "date", "category", "hours", "notes"]
            ].sort_values(by="date", ascending=False)
            show_logs.columns = [
                "學號",
                "姓名",
                "實習日期",
                "實習類別",
                "時數",
                "內容簡述",
            ]
            st.dataframe(show_logs, use_container_width=True, hide_index=True)
        else:
            st.info("目前尚無任何工時登錄紀錄。")
