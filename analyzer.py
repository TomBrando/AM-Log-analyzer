import os
import pandas as pd
import re
from datetime import datetime

def parse_time(line):
    match = re.search(r'\d{4}[-/]\d{2}[-/]\d{2}\s+\d{2}:\d{2}:\d{2}', line)
    if match:
        time_str = match.group(0).replace('/', '-')
        return datetime.strptime(time_str, '%Y-%m-%d %H:%M:%S')
    return None

def analyze_am_logs(folder_path, output_csv="am_logs_analysis.csv"):
    results = []
    
    def read_lines(path):
        try:
            with open(path, 'r', encoding='utf-8') as f:
                yield from f
        except UnicodeDecodeError:
            with open(path, 'r', encoding='latin-1') as f:
                yield from f

    filepaths = []
    for root, dirs, files in os.walk(folder_path):
        for filename in files:
            if filename.lower().endswith(('.log', '.txt')):
                filepaths.append((filename, os.path.join(root, filename)))

    for filename, filepath in filepaths:
        start_time = None
        end_time = None
        pause_records = []
        
        is_waiting_powder = False
        powder_wait_start = None
        total_powder_wait = 0
        is_in_auto_process = False
        recoat_start = None
        total_recoat_time = 0
        recoat_count = 0
        
        defect_start = None
        total_defect_time = 0
        defect_count = 0
        
        laser_start = None
        total_laser_time = 0
        laser_count = 0
        
        is_paused = False
        pause_block_start = None
        total_pause_time = 0
        
        workaxis_start = None
        total_workaxis_time = 0
        workaxis_count = 0
        
        for line in read_lines(filepath):
            if 'Auto Process Pause' in line:
                pause_block_start = parse_time(line)
                is_in_auto_process = False
                is_paused = True
                
            if 'Auto Process Start' in line:
                if is_paused and pause_block_start:
                    pause_block_end = parse_time(line)
                    if pause_block_end:
                        total_pause_time += (pause_block_end - pause_block_start).total_seconds()
                is_paused = False
                pause_block_start = None
                
                if start_time is None:
                    start_time = parse_time(line)
                is_in_auto_process = True
            if 'Finish All Layer' in line:
                end_time = parse_time(line) 
                is_in_auto_process = False
            if '<Step：-1_ProcessStop>' in line:
                if is_in_auto_process:
                    reason = line.split('<Step：-1_ProcessStop>')[-1].strip()
                    if reason:
                        pause_time = parse_time(line)
                        pause_time_str = pause_time.strftime('%Y-%m-%d %H:%M:%S') if pause_time else "未知時間"
                        pause_records.append(f"[{pause_time_str}] {reason}")
                    
            if 'Waiting for powder supply' in line:
                if not is_waiting_powder:
                    is_waiting_powder = True
                    powder_wait_start = parse_time(line)
            elif is_waiting_powder and '<Step：' in line and 'Waiting for powder supply' not in line:
                powder_wait_end = parse_time(line)
                if powder_wait_start and powder_wait_end:
                    wait_time = powder_wait_end - powder_wait_start
                    total_powder_wait += wait_time.total_seconds()
                is_waiting_powder = False
                powder_wait_start = None

            if '1_Process_PowderRecoat' in line:
                if recoat_start is None:
                    recoat_start = parse_time(line)
            elif 'FinishPowderRecoat' in line:
                if 'Defect Detection' not in line:
                    recoat_end = parse_time(line)
                    if recoat_start and recoat_end:
                        wait_time = recoat_end - recoat_start
                        total_recoat_time += wait_time.total_seconds()
                        recoat_count += 1
                    recoat_start = None
                    defect_start = parse_time(line)
                else:
                    defect_end = parse_time(line)
                    if defect_start and defect_end:
                        wait_time = defect_end - defect_start
                        total_defect_time += wait_time.total_seconds()
                        defect_count += 1
                    defect_start = None
                    
            if '<Step：StartLaserMelting>' in line:
                laser_start = parse_time(line)
                
            elif '<Step：CheckLaserMelting>' in line:
                laser_end = parse_time(line)
                if laser_start and laser_end:
                    wait_time = laser_end - laser_start
                    total_laser_time += wait_time.total_seconds()
                    laser_count += 1
                laser_start = None
                
            if '<Step：MoveWorkAxisDown_1stPosition>' in line:
                if workaxis_start is None:
                    workaxis_start = parse_time(line)
                    
            elif '<Step：FinishWorkAxisDown>' in line:
                workaxis_end = parse_time(line)
                if workaxis_start and workaxis_end:
                    wait_time = workaxis_end - workaxis_start
                    total_workaxis_time += wait_time.total_seconds()
                    workaxis_count += 1
                workaxis_start = None

        duration = "Not Found"
        if start_time and end_time:
            duration = end_time - start_time
            
        results.append({
            "檔案名稱": filename,
            "開始時間": start_time if start_time else "Not Found",
            "結束時間": end_time if end_time else "Not Found",
            "總耗時": duration,
            "任務中暫停總時長(秒)": int(total_pause_time) if total_pause_time > 0 else 0,
            "停機紀錄": " \n ".join(pause_records) if pause_records else "無",
            "等待供粉總時長(秒)": int(total_powder_wait) if total_powder_wait > 0 else 0,
            "總鋪粉次數": recoat_count,
            "總鋪粉時長(秒)": int(total_recoat_time) if total_recoat_time > 0 else 0,
            "總拍照次數": defect_count,
            "總拍照時長(秒)": int(total_defect_time) if total_defect_time > 0 else 0,
            "總雷射次數": laser_count,
            "總雷射時長(秒)": int(total_laser_time) if total_laser_time > 0 else 0,
            "總工作軸下降次數": workaxis_count,
            "總工作軸下降時長(秒)": int(total_workaxis_time) if total_workaxis_time > 0 else 0
        })
        
    df = pd.DataFrame(results)
    df.to_csv(os.path.join(folder_path, output_csv), index=False, encoding='utf-8-sig') 
    return df

if __name__ == "__main__":
    folder_path = "20260312-0318_log_export"
    output_file = "am_logs_analysis.csv"
    print(f"開始分析資料夾: {folder_path} ...")
    df = analyze_am_logs(folder_path, output_file)
    print(f"\n分析完成！結果已儲存至: {os.path.join(folder_path, output_file)}")
    print(df)
