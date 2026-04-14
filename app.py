import streamlit as st
import os
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import re
from datetime import datetime

# 設定頁面
st.set_page_config(page_title="AM 生產與停機可視化", layout="wide")

def parse_time(line):
    match = re.search(r'\d{4}[-/]\d{2}[-/]\d{2}\s+\d{2}:\d{2}:\d{2}', line)
    if match:
        time_str = match.group(0).replace('/', '-')
        return datetime.strptime(time_str, '%Y-%m-%d %H:%M:%S')
    return None

@st.cache_data(show_spinner=False)
def process_logs(uploaded_files):
    results = []
    markers_results = []
    pause_data = []
    powder_wait_data = []
    recoat_data = []
    defect_data = []
    laser_data = []
    workaxis_data = []
    
    if not uploaded_files:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), 0, 0

    def read_lines(file_obj):
        for raw_line in file_obj:
            try:
                line = raw_line.decode('utf-8')
            except UnicodeDecodeError:
                line = raw_line.decode('latin-1')
            yield line

    events = []
    for file_obj in uploaded_files:
        filename = file_obj.name
        is_waiting_powder = False
        powder_wait_start = None
        is_in_auto_process = False
        recoat_start = None
        defect_start = None
        laser_start = None
        workaxis_start = None
        
        for line in read_lines(file_obj):
            if 'Auto Process Start' in line:
                t = parse_time(line)
                is_in_auto_process = True
                if t: events.append({'time': t, 'type': 'start', 'file': filename})
            if 'Finish All Layer' in line:
                t = parse_time(line)
                is_in_auto_process = False
                if t: events.append({'time': t, 'type': 'finish', 'file': filename})
            if 'Auto Process Pause' in line:
                t = parse_time(line)
                is_in_auto_process = False
                if t: events.append({'time': t, 'type': 'pause', 'file': filename})
            if '<Step：-1_ProcessStop>' in line:
                if is_in_auto_process:
                    reason = line.split('<Step：-1_ProcessStop>')[-1].strip()
                    t = parse_time(line)
                    if t and reason: 
                        pause_data.append({'停機時間': t, '檔案名稱': filename, '原因': reason})
                        events.append({'time': t, 'type': 'error', 'reason': reason})
                    
            if 'Waiting for powder supply' in line:
                if not is_waiting_powder:
                    is_waiting_powder = True
                    powder_wait_start = parse_time(line)
            elif is_waiting_powder and '<Step：' in line and 'Waiting for powder supply' not in line:
                powder_wait_end = parse_time(line)
                if powder_wait_start and powder_wait_end:
                    wait_time = powder_wait_end - powder_wait_start
                    powder_wait_data.append({
                        '檔案名稱': filename,
                        '開始等待時間': powder_wait_start,
                        '結束等待時間': powder_wait_end,
                        '等待時長(秒)': int(wait_time.total_seconds()),
                        '等待時長': str(wait_time)
                    })
                is_waiting_powder = False
                powder_wait_start = None

            if '1_Process_PowderRecoat' in line:
                if recoat_start is None:
                    recoat_start = parse_time(line)
                    
            elif 'FinishPowderRecoat' in line:
                if 'Defect Detection' not in line:
                    # 第一筆 FinishPowderRecoat (鋪粉結束)
                    recoat_end = parse_time(line)
                    if recoat_start and recoat_end:
                        wait_time = recoat_end - recoat_start
                        recoat_data.append({
                            '檔案名稱': filename,
                            '層數': len(recoat_data) + 1,  
                            '開始時間': recoat_start,
                            '結束時間': recoat_end,
                            '耗時(秒)': int(wait_time.total_seconds()),
                            '耗時': str(wait_time)
                        })
                    recoat_start = None
                    defect_start = parse_time(line) # 開始算拍照時間
                else:
                    # 第二筆 FinishPowderRecoat (拍照結束)
                    defect_end = parse_time(line)
                    if defect_start and defect_end:
                        wait_time = defect_end - defect_start
                        defect_data.append({
                            '檔案名稱': filename,
                            '層數': len(defect_data) + 1,
                            '開始時間': defect_start,
                            '結束時間': defect_end,
                            '耗時(秒)': int(wait_time.total_seconds()),
                            '耗時': str(wait_time)
                        })
                    defect_start = None
                    
            if '<Step：StartLaserMelting>' in line:
                laser_start = parse_time(line)
                
            elif '<Step：CheckLaserMelting>' in line:
                laser_end = parse_time(line)
                if laser_start and laser_end:
                    wait_time = laser_end - laser_start
                    laser_data.append({
                        '檔案名稱': filename,
                        '層數': len(laser_data) + 1,  
                        '開始時間': laser_start,
                        '結束時間': laser_end,
                        '耗時(秒)': int(wait_time.total_seconds()),
                        '耗時': str(wait_time)
                    })
                laser_start = None
                
            if '<Step：MoveWorkAxisDown_1stPosition>' in line:
                if workaxis_start is None:
                    workaxis_start = parse_time(line)
                    
            elif '<Step：FinishWorkAxisDown>' in line:
                workaxis_end = parse_time(line)
                if workaxis_start and workaxis_end:
                    wait_time = workaxis_end - workaxis_start
                    workaxis_data.append({
                        '檔案名稱': filename,
                        '層數': len(workaxis_data) + 1,
                        '開始時間': workaxis_start,
                        '結束時間': workaxis_end,
                        '耗時(秒)': int(wait_time.total_seconds()),
                        '耗時': str(wait_time)
                    })
                workaxis_start = None
                
    events.sort(key=lambda x: x['time'])
    
    task_count = 1
    current_task_segments = []
    current_task_markers = []
    state = None
    segment_start = None
    
    for ev in events:
        if ev['type'] == 'start':
            if state == 'pause':
                current_task_segments.append({
                    "狀態": "暫停中",
                    "開始時間": segment_start['time'],
                    "結束時間": ev['time']
                })
            elif state == 'start':
                # 連續 Start 中間沒有 Pause (異常崩潰並重啟)，不要作廢前面的紀錄
                # 視為前一次的生產過程到這次重啟為止
                current_task_segments.append({
                    "狀態": "生產中",
                    "開始時間": segment_start['time'],
                    "結束時間": ev['time']
                })
            state = 'start'
            segment_start = ev
            current_task_markers.append({'time': ev['time'], 'label': '啟動 (Start)', 'symbol': 'triangle-right', 'color': '#3498DB'})
            
        elif ev['type'] == 'pause':
            if state == 'start':
                current_task_segments.append({
                    "狀態": "生產中",
                    "開始時間": segment_start['time'],
                    "結束時間": ev['time']
                })
            state = 'pause'
            segment_start = ev
            current_task_markers.append({'time': ev['time'], 'label': '觸發暫停 (Pause)', 'symbol': 'square', 'color': '#E74C3C'})
            
        elif ev['type'] == 'error':
            current_task_markers.append({'time': ev['time'], 'label': f"異常停機: {ev['reason']}", 'symbol': 'x', 'color': '#000000'})
            
        elif ev['type'] == 'finish':
            if state in ['start', 'pause']:
                current_task_segments.append({
                    "狀態": "生產中" if state == 'start' else "暫停中",
                    "開始時間": segment_start['time'],
                    "結束時間": ev['time']
                })
                current_task_markers.append({'time': ev['time'], 'label': '完成 (Finish)', 'symbol': 'star', 'color': '#F1C40F'})
                
                for seg in current_task_segments:
                    dur = seg['結束時間'] - seg['開始時間']
                    results.append({
                        "任務名稱": f"任務 {task_count}",
                        "狀態": seg['狀態'],
                        "開始時間": seg['開始時間'],
                        "結束時間": seg['結束時間'],
                        "持續時間": dur,
                        "階段檔案": ev.get('file', 'N/A')
                    })
                    
                for mk in current_task_markers:
                    markers_results.append({
                        "任務名稱": f"任務 {task_count}",
                        "時間": mk['time'],
                        "標籤": mk['label'],
                        "圖示": mk['symbol'],
                        "顏色": mk['color']
                    })
                task_count += 1
            
            current_task_segments = []
            current_task_markers = []
            state = None
            segment_start = None
            
    return pd.DataFrame(results), pd.DataFrame(markers_results), pd.DataFrame(pause_data), pd.DataFrame(powder_wait_data), pd.DataFrame(recoat_data), pd.DataFrame(defect_data), pd.DataFrame(laser_data), pd.DataFrame(workaxis_data), len(uploaded_files), len(events) + len(pause_data) + len(powder_wait_data) + len(recoat_data) + len(defect_data) + len(laser_data) + len(workaxis_data)

# === UI 介面設計 ===
st.sidebar.title("⚙️ 設定")
uploaded_files = st.sidebar.file_uploader(
    "請上傳機器 Log 檔案", 
    accept_multiple_files=True,
    type=['log', 'txt']
)

if uploaded_files:
    with st.spinner(f"掃描並分析 {len(uploaded_files)} 個檔案中..."):
        df, df_markers, df_pause, df_powder, df_recoat, df_defect, df_laser, df_workaxis, total_files, total_events = process_logs(uploaded_files)
        
    st.title("🖨️ AM 設備生產與停機時程可視化")
    st.success(f"🔍 掃描了 {total_files} 個檔案，共提取到 {total_events} 筆關鍵事件。")
        
    if not df.empty:
        st.sidebar.markdown("---")
        st.sidebar.subheader("📊 生產統計")
        
        unique_tasks = df["任務名稱"].nunique()
        st.sidebar.metric("✅ 成功列印任務數", unique_tasks)
        
        task_start_times = df.groupby("任務名稱")["開始時間"].min()
        task_end_times = df.groupby("任務名稱")["結束時間"].max()
        task_durations = task_end_times - task_start_times
        avg_duration = task_durations.mean()
        avg_h_float = avg_duration.total_seconds() / 3600
        st.sidebar.metric("⏳ 平均總歷時 (時)", round(avg_h_float, 2))
        
        st.markdown("### 📈 生產任務甘特圖")
        
        df['持續時間(字串)'] = df['持續時間'].astype(str)
        fig = px.timeline(
            df, 
            x_start="開始時間", 
            x_end="結束時間", 
            y="任務名稱",
            color="狀態",
            color_discrete_map={"生產中": "#28B463", "暫停中": "#E74C3C"},
            hover_data={
                "任務名稱": False,
                "狀態": True,
                "開始時間": "|%Y-%m-%d %H:%M:%S",
                "結束時間": "|%Y-%m-%d %H:%M:%S",
                "持續時間(字串)": True
            }
        )
        
        # 覆疊獨立事件標記
        if not df_markers.empty:
            for label in df_markers['標籤'].unique():
                df_sub = df_markers[df_markers['標籤'] == label]
                symbol = df_sub['圖示'].iloc[0]
                color = df_sub['顏色'].iloc[0]
                fig.add_trace(go.Scatter(
                    x=df_sub['時間'],
                    y=df_sub['任務名稱'],
                    mode='markers',
                    name=label,
                    marker=dict(size=14, symbol=symbol, color=color, line=dict(width=1, color='white')),
                    hoverinfo='text',
                    text=df_sub['時間'].dt.strftime('%Y-%m-%d %H:%M:%S') + '<br>' + df_sub['標籤']
                ))

        fig.update_yaxes(autorange="reversed") 
        fig.update_layout(
            showlegend=True, 
            height=max(400, unique_tasks * 60),  # 加大高度以容納 markers 顯示空間
            margin=dict(l=20, r=20, t=20, b=20)
        )
        st.plotly_chart(fig, use_container_width=True)
        
        st.markdown("### 📋 完整任務區段數據")
        df_display = df.drop(columns=['持續時間(字串)'])
        df_display['持續時間'] = df_display['持續時間'].astype(str)
        st.dataframe(df_display, use_container_width=True, hide_index=True)
    else:
        st.info("此資料夾下沒有找到任何同時包含 Start 與 Finish 的成功製程紀錄。")

    st.markdown("---")
    st.markdown("### ⚠️ 異常停機紀錄")
    if not df_pause.empty:
        st.sidebar.markdown("---")
        st.sidebar.subheader("🛑 停機統計")
        st.sidebar.metric("⚠️ 總停機次數", len(df_pause))
        
        # 散佈圖標記發生時間
        fig_pause = px.scatter(
            df_pause, x="停機時間", y="原因", color="原因",
            title="停機事件分布",
            hover_data={"檔案名稱": True, "停機時間": "|%Y-%m-%d %H:%M:%S"}
        )
        fig_pause.update_traces(marker=dict(size=12))
        fig_pause.update_layout(showlegend=False, height=350, margin=dict(l=20, r=20, t=40, b=20))
        st.plotly_chart(fig_pause, use_container_width=True)

        st.dataframe(df_pause.sort_values(by="停機時間", ascending=False), use_container_width=True, hide_index=True)
    else:
        st.success("🎉 無異常停機紀錄！")

    st.markdown("---")
    st.markdown("### ⏳ 供粉等待紀錄")
    if not df_powder.empty:
        st.sidebar.markdown("---")
        st.sidebar.subheader("⏳ 供粉統計")
        st.sidebar.metric("🔄 總等待次數", len(df_powder))
        st.sidebar.metric("⏳ 平均等待時間 (秒)", round(df_powder['等待時長(秒)'].mean(), 1))
        st.sidebar.metric("⏱️ 總等待時間 (時)", round(df_powder['等待時長(秒)'].sum() / 3600, 2))

        # 原本的分佈圖
        fig_powder = px.histogram(
            df_powder, x="等待時長(秒)", nbins=20,
            title="等待粉末時長分布",
            labels={'等待時長(秒)': '等待時長(秒)', 'count': '次數'},
            color_discrete_sequence=['#F5B041']
        )
        fig_powder.update_layout(height=350, margin=dict(l=20, r=20, t=40, b=20))
        
        # 新增的時間趨勢圖
        fig_powder_trend = px.line(
            df_powder.sort_values(by="開始等待時間"), x="開始等待時間", y="等待時長(秒)",
            title="供粉等待時間趨勢", markers=True,
            labels={'開始等待時間': '發生時間', '等待時長(秒)': '等待時長(秒)'},
            color_discrete_sequence=['#F5B041']
        )
        fig_powder_trend.update_layout(height=350, margin=dict(l=20, r=20, t=40, b=20))

        # 兩欄排版
        col1, col2 = st.columns(2)
        with col1:
            st.plotly_chart(fig_powder_trend, use_container_width=True)
        with col2:
            st.plotly_chart(fig_powder, use_container_width=True)

        st.dataframe(df_powder.sort_values(by="開始等待時間", ascending=False), use_container_width=True, hide_index=True)
    else:
        st.success("🎉 沒有發生供粉等待狀況！")

    st.markdown("---")
    st.markdown("### 🛠️ 鋪粉作業紀錄")
    if not df_recoat.empty:
        st.sidebar.markdown("---")
        st.sidebar.subheader("🛠️ 鋪粉統計")
        st.sidebar.metric("🚜 總鋪粉層數", len(df_recoat))
        st.sidebar.metric("⏳ 平均鋪粉時間 (秒)", round(df_recoat['耗時(秒)'].mean(), 1))
        st.sidebar.metric("⏱️ 總鋪粉時間 (時)", round(df_recoat['耗時(秒)'].sum() / 3600, 2))

        # 原本的分佈圖
        fig_recoat = px.histogram(
            df_recoat, x="耗時(秒)", nbins=20,
            title="鋪粉耗時分布 (單層)",
            labels={'耗時(秒)': '過桶耗時(秒)', 'count': '筆數'},
            color_discrete_sequence=['#58D68D']
        )
        fig_recoat.update_layout(height=350, margin=dict(l=20, r=20, t=40, b=20))

        # 新增的時間趨勢圖
        fig_recoat_trend = px.line(
            df_recoat.sort_values(by="開始時間"), x="開始時間", y="耗時(秒)",
            title="鋪粉耗時趨勢", markers=True,
            labels={'開始時間': '發生時間', '耗時(秒)': '過桶耗時(秒)'},
            color_discrete_sequence=['#58D68D']
        )
        fig_recoat_trend.update_layout(height=350, margin=dict(l=20, r=20, t=40, b=20))

        # 兩欄排版
        col1, col2 = st.columns(2)
        with col1:
            st.plotly_chart(fig_recoat_trend, use_container_width=True)
        with col2:
            st.plotly_chart(fig_recoat, use_container_width=True)

        # 運用 IQR 方式捕捉過慢的離群值
        Q1 = df_recoat['耗時(秒)'].quantile(0.25)
        Q3 = df_recoat['耗時(秒)'].quantile(0.75)
        IQR = Q3 - Q1
        threshold = Q3 + 1.5 * IQR
        
        df_outliers = df_recoat[df_recoat['耗時(秒)'] > threshold].sort_values(by="耗時(秒)", ascending=False)
        
        if not df_outliers.empty:
            st.warning(f"⚠️ 偵測到 {len(df_outliers)} 筆鋪粉耗時明顯過長 (大於 {round(threshold, 1)} 秒) 的離群紀錄。")
            st.markdown("**(此處列出明顯離群的紀錄，最多顯示前 100 筆。)**")
            st.dataframe(df_outliers.head(100), use_container_width=True, hide_index=True)
        else:
            st.success("🎉 所有鋪粉耗時皆在正常範圍內，無明顯離群值！")
    else:
        st.info("尚未偵測到鋪粉作業。")

    st.markdown("---")
    st.markdown("### 📷拍照檢測 (Defect Detection) 紀錄")
    if not df_defect.empty:
        st.sidebar.markdown("---")
        st.sidebar.subheader("📷 拍照檢測統計")
        st.sidebar.metric("📸 總拍照動作次數", len(df_defect))
        st.sidebar.metric("⏳ 平均拍照時間 (秒)", round(df_defect['耗時(秒)'].mean(), 1))
        st.sidebar.metric("⏱️ 總拍照時間 (時)", round(df_defect['耗時(秒)'].sum() / 3600, 2))

        # 拍照時間分布圖
        fig_defect = px.histogram(
            df_defect, x="耗時(秒)", nbins=20,
            title="拍照檢測耗時分布",
            labels={'耗時(秒)': '檢測耗時(秒)', 'count': '筆數'},
            color_discrete_sequence=['#AF7AC5']
        )
        fig_defect.update_layout(height=350, margin=dict(l=20, r=20, t=40, b=20))

        # 拍照時間趨勢圖
        fig_defect_trend = px.line(
            df_defect.sort_values(by="開始時間"), x="開始時間", y="耗時(秒)",
            title="拍照檢測耗時趨勢", markers=True,
            labels={'開始時間': '發生時間', '耗時(秒)': '檢測耗時(秒)'},
            color_discrete_sequence=['#AF7AC5']
        )
        fig_defect_trend.update_layout(height=350, margin=dict(l=20, r=20, t=40, b=20))

        col1_d, col2_d = st.columns(2)
        with col1_d:
            st.plotly_chart(fig_defect_trend, use_container_width=True)
        with col2_d:
            st.plotly_chart(fig_defect, use_container_width=True)

        Q1_d = df_defect['耗時(秒)'].quantile(0.25)
        Q3_d = df_defect['耗時(秒)'].quantile(0.75)
        IQR_d = Q3_d - Q1_d
        threshold_d = Q3_d + 1.5 * IQR_d
        
        df_outliers_d = df_defect[df_defect['耗時(秒)'] > threshold_d].sort_values(by="耗時(秒)", ascending=False)
        
        if not df_outliers_d.empty:
            st.warning(f"⚠️ 偵測到 {len(df_outliers_d)} 筆拍照耗時明顯過長 (大於 {round(threshold_d, 1)} 秒) 的離群紀錄。")
            st.markdown("**(此處列出明顯離群的紀錄，最多顯示前 100 筆。)**")
            st.dataframe(df_outliers_d.head(100), use_container_width=True, hide_index=True)
        else:
            st.success("🎉 所有拍照耗時皆在正常範圍內，無明顯離群值！")
    else:
        st.info("尚未偵測到拍照檢測任務。")

    st.markdown("---")
    st.markdown("### ⚡ 雷射燒熔 (Laser Melting) 紀錄")
    if not df_laser.empty:
        st.sidebar.markdown("---")
        st.sidebar.subheader("⚡ 雷射燒熔統計")
        st.sidebar.metric("💥 總雷射層數", len(df_laser))
        st.sidebar.metric("⏳ 平均雷射時間 (秒)", round(df_laser['耗時(秒)'].mean(), 1))
        st.sidebar.metric("⏱️ 總雷射時間 (時)", round(df_laser['耗時(秒)'].sum() / 3600, 2))

        # 雷射時間分布圖
        fig_laser = px.histogram(
            df_laser, x="耗時(秒)", nbins=20,
            title="雷射燒熔耗時分布",
            labels={'耗時(秒)': '雷射耗時(秒)', 'count': '筆數'},
            color_discrete_sequence=['#F39C12']
        )
        fig_laser.update_layout(height=350, margin=dict(l=20, r=20, t=40, b=20))

        # 雷射時間趨勢圖
        fig_laser_trend = px.line(
            df_laser.sort_values(by="開始時間"), x="開始時間", y="耗時(秒)",
            title="雷射燒熔耗時趨勢", markers=True,
            labels={'開始時間': '發生時間', '耗時(秒)': '雷射耗時(秒)'},
            color_discrete_sequence=['#F39C12']
        )
        fig_laser_trend.update_layout(height=350, margin=dict(l=20, r=20, t=40, b=20))

        col1_l, col2_l = st.columns(2)
        with col1_l:
            st.plotly_chart(fig_laser_trend, use_container_width=True)
        with col2_l:
            st.plotly_chart(fig_laser, use_container_width=True)

        Q1_l = df_laser['耗時(秒)'].quantile(0.25)
        Q3_l = df_laser['耗時(秒)'].quantile(0.75)
        IQR_l = Q3_l - Q1_l
        threshold_l = Q3_l + 1.5 * IQR_l
        
        df_outliers_l = df_laser[df_laser['耗時(秒)'] > threshold_l].sort_values(by="耗時(秒)", ascending=False)
        
        if not df_outliers_l.empty:
            st.warning(f"⚠️ 偵測到 {len(df_outliers_l)} 筆雷射耗時明顯過長 (大於 {round(threshold_l, 1)} 秒) 的離群紀錄。")
            st.markdown("**(此處列出明顯離群的紀錄，最多顯示前 100 筆。)**")
            st.dataframe(df_outliers_l.head(100), use_container_width=True, hide_index=True)
        else:
            st.success("🎉 所有雷射耗時皆在正常範圍內，無明顯離群值！")
    else:
        st.info("尚未偵測到雷射燒熔任務。")

    st.markdown("---")
    st.markdown("### ⬇️ 工作軸下降 (Work Axis Down) 紀錄")
    if not df_workaxis.empty:
        st.sidebar.markdown("---")
        st.sidebar.subheader("⬇️ 工作軸統計")
        st.sidebar.metric("🔽 總下降次數", len(df_workaxis))
        st.sidebar.metric("⏳ 平均下降時間 (秒)", round(df_workaxis['耗時(秒)'].mean(), 1))
        st.sidebar.metric("⏱️ 總下降時間 (時)", round(df_workaxis['耗時(秒)'].sum() / 3600, 2))

        fig_workaxis = px.histogram(
            df_workaxis, x="耗時(秒)", nbins=20,
            title="工作軸下降耗時分布",
            labels={'耗時(秒)': '耗時(秒)', 'count': '筆數'},
            color_discrete_sequence=['#34495E']
        )
        fig_workaxis.update_layout(height=350, margin=dict(l=20, r=20, t=40, b=20))

        fig_workaxis_trend = px.line(
            df_workaxis.sort_values(by="開始時間"), x="開始時間", y="耗時(秒)",
            title="工作軸下降耗時趨勢", markers=True,
            labels={'開始時間': '發生時間', '耗時(秒)': '耗時(秒)'},
            color_discrete_sequence=['#34495E']
        )
        fig_workaxis_trend.update_layout(height=350, margin=dict(l=20, r=20, t=40, b=20))

        col1_w, col2_w = st.columns(2)
        with col1_w:
            st.plotly_chart(fig_workaxis_trend, use_container_width=True)
        with col2_w:
            st.plotly_chart(fig_workaxis, use_container_width=True)

        Q1_w = df_workaxis['耗時(秒)'].quantile(0.25)
        Q3_w = df_workaxis['耗時(秒)'].quantile(0.75)
        IQR_w = Q3_w - Q1_w
        threshold_w = Q3_w + 1.5 * IQR_w
        
        df_outliers_w = df_workaxis[df_workaxis['耗時(秒)'] > threshold_w].sort_values(by="耗時(秒)", ascending=False)
        
        if not df_outliers_w.empty:
            st.warning(f"⚠️ 偵測到 {len(df_outliers_w)} 筆工作軸下降耗時明顯過長 (大於 {round(threshold_w, 1)} 秒) 的離群紀錄。")
            st.markdown("**(此處列出明顯離群的紀錄，最多顯示前 100 筆。)**")
            st.dataframe(df_outliers_w.head(100), use_container_width=True, hide_index=True)
        else:
            st.success("🎉 所有工作軸下降耗時皆在正常範圍內，無明顯離群值！")
    else:
        st.info("尚未偵測到工作軸下降任務。")

else:
    st.title("🖨️ AM 設備生產與停機時程可視化")
    st.info("👈 請在左側面板上傳您的 Log 檔案 (可一次選擇多個) 以開始分析。")
