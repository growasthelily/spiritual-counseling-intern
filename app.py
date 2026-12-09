from datetime import datetime
import gspread
import pandas as pd
import streamlit as st

# --- 1. 系統基本設定與規則定義 ---
st.set_page_config(page_title="實習工時紀錄及查詢系統", page_icon="📋", layout="wide")

SHEET_ID = "1iX52_JmAP0WnmxMro6Jmsnukk7-vCeUo950q0yL-pzI"
CATEGORIES = ["1.研習課程", "2.抵免", "3.演講", "4.帶團體", "5.個別協談"]

RULES = {
    "1.研習課程": {"type": "max", "limit": 60, "desc": "採計上限 60 小時"},
    "2.抵免": {"type": "max", "limit": 60, "desc": "採計上限 60 小時"},
    "3.演講": {"type": "min", "limit": 2, "desc": "門檻至少 2 小時"},
    "4.帶團體": {"type": "min", "limit": 4, "desc": "門檻至少 4 小時"},
    "5.個別協談": {"type": "min", "limit": 42, "desc": "門檻至少 42 小時"},
}
TOTAL_REQUIRED = 108

# --- 2. 連接 Google Sheets ---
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
    users_df = pd.DataFrame(users_ws.get_all_records())
    logs_df = pd.DataFrame(logs_ws.get_all_records())
    if not users_df.empty:
        users_df["account"] = users_df["account"].astype(str)
        users_df["password"] = users_df["password"].astype(str)
    if not logs_df.empty:
        logs_df["account"] = logs_df["account"].astype(str)
        logs_df["hours"] = pd.to_numeric(logs_df["hours"], errors="coerce").fillna(
            0
        )
    return users_df, logs_df



# --- 3. 計算時數與檢核函式 ---
def evaluate_hours(student_logs):
    summary = {}
    valid_total = 0.0  # 實際採計總時數
    raw_total = 0.0  # 原始登記總時數

    for cat in CATEGORIES:
        cat_sum = (
            student_logs[student_logs["category"] == cat]["hours"].sum()
            if not student_logs.empty
            else 0.0
        )
        raw_total += cat_sum
        rule = RULES[cat]

        if rule["type"] == "max":
            # 上限型：超過60小時僅採計60小時
            counted = min(cat_sum, rule["limit"])
            status = (
                f"⚠️ 已達上限 (原始 {cat_sum}h，採計 {counted}h)"
                if cat_sum > rule["limit"]
                else f"✅ 正常 (上限 {rule['limit']}h)"
            )
        else:
            # 下限型：必須大於等於門檻
            counted = cat_sum
            diff = rule["limit"] - cat_sum
            status = (
                "✅ 已達標"
                if cat_sum >= rule["limit"]
                else f"❌ 尚缺 {round(diff, 1)}h (門檻 {rule['limit']}h)"
            )

        valid_total += counted
        summary[cat] = {
            "raw": round(cat_sum, 1),
            "counted": round(counted, 1),
            "status": status,
        }

    return summary, round(raw_total, 1), round(valid_total, 1)


# --- 4. 登入狀態管理 ---
if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
    st.session_state.user_info = {}

# --- 5. 登入畫面 ---
if not st.session_state.logged_in:
    st.title("🎓 實習工時紀錄及查詢系統")
    st.markdown("請輸入您的學號/職員編號與密碼登入：")

    with st.form("login_form"):
        acc = st.text_input("帳號 (學號 / 職員編號)").strip()
        pwd = st.text_input("密碼", type="password").strip()
        submitted = st.form_submit_button("登入系統")

        if submitted:
            users_df, _ = get_data()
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

# --- 6. 已登入主畫面 ---
user = st.session_state.user_info
users_df, logs_df = get_data()

# 側邊欄資訊與登出
with st.sidebar:
    st.header(f"👋 您好，{user['name']}")
    role_label = (
        "👨‍🏫 老師 / 行政職員" if user["role"] == "staff" else "🧑‍🎓 實習學員"
    )
    st.info(f"身分：{role_label}\n\n帳號：{user['account']}")
    if st.button("登出系統", use_container_width=True):
        st.session_state.logged_in = False
        st.session_state.user_info = {}
        st.rerun()

# ==========================================
# 視角 A：實習學員介面
# ==========================================
if user["role"] == "student":
    st.title("📊 我的實習工時儀表板")

    my_logs = (
        logs_df[logs_df["account"] == user["account"]]
        if not logs_df.empty
        else pd.DataFrame()
    )
    summary, raw_total, valid_total = evaluate_hours(my_logs)

    # 總進度顯示
    col1, col2, col3 = st.columns(3)
    col1.metric("有效採計總時數 (目標 108h)", f"{valid_total} 小時")
    col2.metric("原始登錄總時數", f"{raw_total} 小時")

    # 檢查是否全部條件皆符合
    min_passed = all(
        summary[c]["raw"] >= RULES[c]["limit"]
        for c in CATEGORIES
        if RULES[c]["type"] == "min"
    )
    is_qualified = (valid_total >= TOTAL_REQUIRED) and min_passed
    col3.metric(
        "實習畢業門檻狀態", "🎉 全部達標" if is_qualified else "⏳ 進行中"
    )

    st.progress(min(valid_total / TOTAL_REQUIRED, 1.0))

    # 各類別明細表
    st.subheader("📌 5 大類別時數檢核")
    cat_cols = st.columns(5)
    for idx, cat in enumerate(CATEGORIES):
        with cat_cols[idx]:
            st.markdown(f"**{cat}**")
            st.write(f"採計：**{summary[cat]['counted']}** h")
            st.caption(summary[cat]["status"])

    st.divider()

    # 分頁：新增紀錄 vs 查詢歷史紀錄
    tab1, tab2 = st.tabs(["➕ 登錄新工時", "📜 我的已登錄明細"])

    with tab1:
        with st.form("add_log_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            work_date = c1.date_input("實習日期", datetime.now())
            category = c2.selectbox("實習類別", CATEGORIES)
            hours = c3.number_input(
                "時數 (小時)", min_value=0.5, max_value=24.0, step=0.5, value=1.0
            )
            notes = st.text_input("活動名稱 / 服務內容簡述 (必填)")

            submit_log = st.form_submit_button("送出登錄")
            if submit_log:
                if not notes.strip():
                    st.warning("請填寫活動名稱或服務內容簡述！")
                else:
                    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    new_row = [
                        now_str,
                        user["account"],
                        user["name"],
                        str(work_date),
                        category,
                        hours,
                        notes.strip(),
                    ]
                    logs_ws.append_row(new_row)
                    st.success("✅ 工時已成功寫入雲端資料庫！")
                    st.rerun()

    with tab2:
        if my_logs.empty:
            st.info("目前尚無登錄紀錄。")
        else:
            display_df = my_logs[
                ["date", "category", "hours", "notes", "timestamp"]
            ].sort_values(by="date", ascending=False)
            display_df.columns = [
                "實習日期",
                "實習類別",
                "時數",
                "內容簡述",
                "登錄時間",
            ]
            st.dataframe(display_df, use_container_width=True, hide_index=True)

# ==========================================
# 視角 B：老師 / 職員管理介面
# ==========================================
elif user["role"] == "staff":
    st.title("🏫 師長管理後台：全體學員實習時數總覽")

    students = users_df[users_df["role"] == "student"]

    if students.empty:
        st.warning("目前 users 資料表中沒有任何學員資料。")
    else:
        # 彙整所有學員的達標狀態表
        overview_list = []
        for _, stu in students.iterrows():
            s_acc = stu["account"]
            s_name = stu["name"]
            s_logs = (
                logs_df[logs_df["account"] == s_acc]
                if not logs_df.empty
                else pd.DataFrame()
            )
            summary, raw_tot, valid_tot = evaluate_hours(s_logs)

            min_passed = all(
                summary[c]["raw"] >= RULES[c]["limit"]
                for c in CATEGORIES
                if RULES[c]["type"] == "min"
            )
            is_ok = (valid_tot >= TOTAL_REQUIRED) and min_passed

            overview_list.append({
                "學號": s_acc,
                "姓名": s_name,
                "1.研習(<=60)": summary["1.研習課程"]["counted"],
                "2.抵免(<=60)": summary["2.抵免"]["counted"],
                "3.演講(>=2)": summary["3.演講"]["raw"],
                "4.帶團體(>=4)": summary["4.帶團體"]["raw"],
                "5.個別協談(>=42)": summary["5.個別協談"]["raw"],
                "有效總時數(>=108)": valid_tot,
                "整體狀態": "✅ 達標" if is_ok else "❌ 未達標",
            })

        overview_df = pd.DataFrame(overview_list)
        st.subheader("📋 全體學員時數檢核總表")
        st.dataframe(overview_df, use_container_width=True, hide_index=True)

        # 提供一鍵下載總表 CSV
        csv_overview = overview_df.to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            "📥 下載全體學員檢核總表 (CSV)",
            csv_overview,
            f"實習總表_{datetime.now().strftime('%Y%m%d')}.csv",
            "text/csv",
        )

        st.divider()

        # 查詢單一學員或全部原始明細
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
