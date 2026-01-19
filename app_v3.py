import subprocess
import json
import sqlite3
import time
import threading
import os
import re
from flask import Flask, render_template_string, jsonify

# --- 配置 ---
C_PROGRAM_PATH = './build/weather_logger'
DB_PATH = 'weather.db'
COLLECT_INTERVAL = 60
PING_INTERVAL = 10
PING_TARGET = "223.5.5.5"
TEMP_OFFSET = 20.0

app = Flask(__name__)

# --- 全局状态 ---
sys_status = {
    "ping_ms": 0, "ping_ok": False,
    "net_rx_rate": 0, "net_tx_rate": 0,
    
    # CPU 详情
    "cpu_usage": 0, "load_avg": "0.0 0.0 0.0", "cpu_temp": 0,
    "cpu_freq": 0, "procs": 0, "ctxt": 0,

    # RAM 详情
    "ram_percent": 0, "ram_used": 0, "ram_total": 0,
    "ram_buff_cache": 0, "swap_percent": 0, "swap_used": 0, "swap_total": 0,

    # Disk 详情
    "disk_percent": 0, "disk_used_gb": 0, "disk_total_gb": 0,
    
    "uptime": ""
}

# --- Linux 系统信息读取 (Native) ---

def get_cpu_temp():
    try:
        with open("/sys/class/thermal/thermal_zone0/temp", "r") as f:
            return int(f.read()) / 1000.0
    except: return 0.0

def get_cpu_freq():
    try:
        # 尝试读取第一个核心的频率
        with open("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq", "r") as f:
            return int(int(f.read()) / 1000) # MHz
    except: return 0

def get_uptime():
    try:
        with open("/proc/uptime", "r") as f:
            seconds = float(f.read().split()[0])
        m, s = divmod(int(seconds), 60)
        h, m = divmod(m, 60)
        d, h = divmod(h, 24)
        if d > 0: return f"{d}d {h}h {m}m"
        return f"{h}h {m}m"
    except: return "N/A"

def get_disk_details():
    try:
        st = os.statvfs('/')
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        used = total - free
        
        total_gb = round(total / (1024**3), 1)
        used_gb = round(used / (1024**3), 1)
        percent = round((used / total) * 100, 1)
        return percent, used_gb, total_gb
    except: return 0, 0, 0

def get_load_avg():
    try:
        with open("/proc/loadavg", "r") as f:
            data = f.read().split()
        return f"{data[0]} {data[1]} {data[2]}"
    except: return "0.0 0.0 0.0"

def get_proc_stats():
    # 获取进程数和上下文切换
    procs = 0
    ctxt = 0
    try:
        # 方法：简单计算 /proc 下数字文件夹的数量
        procs = len([name for name in os.listdir('/proc') if name.isdigit()])
        
        with open("/proc/stat", "r") as f:
            for line in f:
                if line.startswith('ctxt'):
                    ctxt = int(line.split()[1])
                    break
    except: pass
    return procs, ctxt

# CPU Usage
last_cpu_times = {'idle': 0, 'total': 0}
def get_cpu_usage():
    global last_cpu_times
    try:
        with open("/proc/stat", "r") as f:
            line = f.readline()
        parts = line.split()
        data = [int(x) for x in parts[1:8]]
        idle = data[3] + data[4]
        total = sum(data)
        diff_idle = idle - last_cpu_times['idle']
        diff_total = total - last_cpu_times['total']
        last_cpu_times['idle'] = idle
        last_cpu_times['total'] = total
        if diff_total == 0: return 0
        return round(100.0 * (1.0 - diff_idle / diff_total), 1)
    except: return 0

def get_ram_details():
    try:
        mem = {}
        with open("/proc/meminfo", "r") as f:
            for line in f:
                parts = line.split(':')
                if len(parts) == 2:
                    mem[parts[0].strip()] = int(parts[1].split()[0]) # kB
        
        total = mem.get('MemTotal', 1)
        free = mem.get('MemFree', 0)
        buffers = mem.get('Buffers', 0)
        cached = mem.get('Cached', 0)
        s_reclaim = mem.get('SReclaimable', 0)
        
        # 真实可用内存逻辑
        buff_cache = buffers + cached + s_reclaim
        available = mem.get('MemAvailable', free + buff_cache)
        used = total - available
        
        swap_total = mem.get('SwapTotal', 0)
        swap_free = mem.get('SwapFree', 0)
        swap_used = swap_total - swap_free
        
        return {
            "ram_percent": round((used / total) * 100, 1),
            "ram_used": int(used / 1024),
            "ram_total": int(total / 1024),
            "ram_buff_cache": int(buff_cache / 1024),
            "swap_percent": round((swap_used / swap_total * 100) if swap_total > 0 else 0, 1),
            "swap_used": int(swap_used / 1024),
            "swap_total": int(swap_total / 1024)
        }
    except:
        return {"ram_percent":0, "ram_used":0, "ram_total":0, "ram_buff_cache":0, "swap_percent":0, "swap_used":0, "swap_total":0}

# 网络速率
last_net_io = {'time': 0, 'rx': 0, 'tx': 0}
def update_net_rates():
    global last_net_io, sys_status
    try:
        current_time = time.time()
        rx_total = 0; tx_total = 0
        with open("/proc/net/dev", "r") as f:
            lines = f.readlines()[2:]
            for line in lines:
                parts = line.split(':')
                if len(parts) < 2: continue
                if parts[0].strip() == 'lo': continue
                data = parts[1].split()
                rx_total += int(data[0]); tx_total += int(data[8])
        
        duration = current_time - last_net_io['time']
        if duration > 0 and last_net_io['time'] != 0:
            rx_diff = rx_total - last_net_io['rx']
            tx_diff = tx_total - last_net_io['tx']
            sys_status['net_rx_rate'] = round((rx_diff / duration) / 1024, 1)
            sys_status['net_tx_rate'] = round((tx_diff / duration) / 1024, 1)
        last_net_io = {'time': current_time, 'rx': rx_total, 'tx': tx_total}
    except: pass

# --- 数据库 ---
def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS sensor_log
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  timestamp INTEGER,
                  temperature REAL,
                  pressure REAL)''')
    conn.commit()
    conn.close()

def get_24h_extremes():
    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        limit = int(time.time()) - 86400
        c.execute("SELECT MAX(pressure), MIN(pressure), MAX(temperature), MIN(temperature) FROM sensor_log WHERE timestamp > ?", (limit,))
        row = c.fetchone()
        conn.close()
        if row and row[0] is not None:
            return {"max_p": row[0], "min_p": row[1], "max_t": row[2], "min_t": row[3]}
    except: pass
    return {"max_p": 0, "min_p": 0, "max_t": 0, "min_t": 0}

# --- 线程 ---
def thread_sensor():
    while True:
        try:
            result = subprocess.run([C_PROGRAM_PATH], capture_output=True, text=True)
            if result.returncode == 0:
                output_lines = result.stdout.strip().split('\n')
                json_line = ""
                for line in reversed(output_lines):
                    if line.startswith('{') and line.endswith('}'):
                        json_line = line; break
                if json_line:
                    data = json.loads(json_line)
                    if "error" not in data:
                        conn = sqlite3.connect(DB_PATH)
                        c = conn.cursor()
                        real_temp = data['temperature'] - TEMP_OFFSET
                        c.execute("INSERT INTO sensor_log (timestamp, temperature, pressure) VALUES (?, ?, ?)",
                                  (int(time.time()), real_temp, data['pressure']))
                        conn.commit()
                        conn.close()
        except: pass
        time.sleep(COLLECT_INTERVAL)

def thread_ping():
    global sys_status
    while True:
        try:
            cmd = ["ping", "-c", "1", "-W", "1", PING_TARGET]
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode == 0:
                match = re.search(r'time=([\d\.]+)', res.stdout)
                if match: sys_status['ping_ms'] = int(float(match.group(1))); sys_status['ping_ok'] = True
                else: sys_status['ping_ms'] = 0; sys_status['ping_ok'] = True
            else: sys_status['ping_ok'] = False
        except: sys_status['ping_ok'] = False
        time.sleep(PING_INTERVAL)

# --- Web ---
@app.route('/')
def index():
    return render_template_string('''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>R2S QUANTUM MONITOR</title>
    <script src="https://cdn.jsdelivr.net/npm/echarts@5.4.3/dist/echarts.min.js"></script>
    <link href="https://fonts.googleapis.com/css2?family=Rajdhani:wght@400;600;700&family=JetBrains+Mono:wght@400;700&display=swap" rel="stylesheet">
    <style>
        :root {
            --bg-dark: #020617;
            --panel-bg: rgba(15, 23, 42, 0.7);
            --border: rgba(148, 163, 184, 0.1);
            --accent-blue: #0ea5e9;
            --accent-cyan: #22d3ee;
            --accent-rose: #f43f5e;
            --accent-purple: #8b5cf6;
            --accent-green: #10b981;
            --text-main: #f1f5f9;
            --text-mute: #64748b;
        }

        body {
            background-color: var(--bg-dark);
            background-image: 
                radial-gradient(at 0% 0%, rgba(14, 165, 233, 0.1) 0px, transparent 50%),
                radial-gradient(at 100% 100%, rgba(244, 63, 94, 0.08) 0px, transparent 50%);
            color: var(--text-main);
            font-family: 'Rajdhani', sans-serif;
            margin: 0; padding: 20px;
            min-height: 100vh; overflow-x: hidden;
        }

        .header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; padding: 0 10px; }
        .header h1 { margin: 0; font-size: 24px; letter-spacing: 2px; text-transform: uppercase; background: linear-gradient(90deg, #fff, #94a3b8); -webkit-background-clip: text; -webkit-text-fill-color: transparent;}
        .ping-box { font-family: 'JetBrains Mono'; font-size: 12px; display: flex; align-items: center; gap: 8px; padding: 4px 12px; background: rgba(0,0,0,0.3); border-radius: 4px; border: 1px solid var(--border); }
        .ping-dot { width: 8px; height: 8px; border-radius: 50%; background: #333; }
        .status-ok { background: var(--accent-green); box-shadow: 0 0 8px var(--accent-green); }
        .status-fail { background: var(--accent-rose); box-shadow: 0 0 8px var(--accent-rose); animation: blink 1s infinite; }
        @keyframes blink { 50% { opacity: 0.5; } }

        .grid-container {
            display: grid;
            grid-template-columns: 260px 1fr 300px; /* 右栏加宽 */
            gap: 20px;
            height: calc(100vh - 100px); min-height: 640px;
        }

        .panel {
            background: var(--panel-bg);
            border: 1px solid var(--border);
            backdrop-filter: blur(12px);
            border-radius: 12px;
            padding: 24px;
            display: flex; flex-direction: column;
            box-shadow: 0 4px 20px rgba(0,0,0,0.2);
        }
        .panel-title { font-size: 13px; color: var(--accent-cyan); letter-spacing: 1.5px; margin-bottom: 15px; text-transform: uppercase; font-weight: 700; border-bottom: 1px solid var(--border); padding-bottom: 10px; display:flex; justify-content:space-between;}

        /* 左栏 */
        .env-card { margin-bottom: 25px; }
        .big-val { font-family: 'JetBrains Mono'; font-size: 36px; font-weight: 700; color: #fff; line-height: 1; margin: 5px 0; }
        .sub-val { font-size: 11px; color: var(--text-mute); font-weight: 600; letter-spacing: 1px; }
        .unit { font-size: 16px; color: var(--text-mute); font-weight: 400; }
        .extreme-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; font-size: 11px; font-family: 'JetBrains Mono'; color: var(--text-mute); background: rgba(0,0,0,0.3); padding: 12px; border-radius: 6px; }
        .ex-val { color: var(--text-main); font-weight: bold; }

        /* 中栏 */
        .chart-tabs { display: flex; gap: 10px; margin-bottom: 15px; }
        .tab-btn { background: rgba(255,255,255,0.03); border: 1px solid var(--border); color: var(--text-mute); padding: 6px 16px; border-radius: 6px; cursor: pointer; font-family: 'Rajdhani'; font-weight: 600; letter-spacing: 1px; transition: all 0.3s; font-size: 12px;}
        .tab-btn.active { background: var(--accent-blue); color: #fff; border-color: var(--accent-blue); box-shadow: 0 0 15px rgba(14, 165, 233, 0.3); }
        #main-chart { flex-grow: 1; width: 100%; min-height: 300px; }

        /* 右栏：系统状态 (深度优化版) */
        .stat-block { background: rgba(255,255,255,0.02); border-radius: 8px; padding: 12px; margin-bottom: 12px; border: 1px solid transparent; transition:0.3s;}
        .stat-block:hover { border-color: rgba(255,255,255,0.05); background: rgba(255,255,255,0.04); }
        
        .stat-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
        .stat-label { font-size: 11px; font-weight: 700; color: var(--text-mute); letter-spacing: 1px; }
        .stat-highlight { font-family: 'JetBrains Mono'; font-size: 12px; font-weight: bold; }
        
        /* 进度条样式 */
        .bar-container { height: 6px; background: rgba(255,255,255,0.1); border-radius: 3px; overflow: hidden; margin-bottom: 8px; }
        .bar-fill { height: 100%; border-radius: 3px; transition: width 0.6s ease; }
        
        /* 详情网格 */
        .detail-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; font-size: 11px; color: var(--text-mute); }
        .detail-item { display: flex; flex-direction: column; }
        .detail-val { font-family: 'JetBrains Mono'; color: #e2e8f0; margin-top: 2px; }

        .uptime-tag { 
            display: flex; justify-content: center; align-items: center; gap: 8px;
            font-family: 'JetBrains Mono'; font-size: 12px; color: var(--accent-green); 
            background: rgba(16, 185, 129, 0.1); padding: 12px; border-radius: 8px; 
            margin-top: auto; border: 1px solid rgba(16, 185, 129, 0.2); 
            letter-spacing: 0.5px;
        }

        @media (max-width: 1024px) {
            .grid-container { grid-template-columns: 1fr; height: auto; }
            .panel { min-height: 250px; }
            #main-chart { min-height: 350px; }
        }
    </style>
</head>
<body>
    <header class="header">
        <h1>Quantum Monitor <span style="font-size:12px; color:var(--accent-cyan)">v5.0</span></h1>
        <div class="ping-box">
            <div id="ping-dot" class="ping-dot"></div>
            <span id="ping-val">PING: --ms</span>
        </div>
    </header>

    <div class="grid-container">
        <!-- 左栏 -->
        <aside class="panel">
            <div class="panel-title"><span>Environment</span> <span>SENSOR: BMP180</span></div>
            <div class="env-card">
                <div class="sub-val">CHASSIS TEMP</div>
                <div class="big-val" style="color: var(--accent-rose)"><span id="val-temp">--</span><span class="unit">°C</span></div>
                <div class="sub-val" style="color: #fda4af">⚗️ Boiling Pt: <span id="val-boil">--</span>°C</div>
            </div>
            <div class="env-card">
                <div class="sub-val">BAROMETRIC PRESSURE</div>
                <div class="big-val" style="color: var(--accent-cyan)"><span id="val-press">--</span><span class="unit">hPa</span></div>
                <div class="sub-val" style="color: #7dd3fc">⛰️ Altitude: <span id="val-alt">--</span>m</div>
            </div>
            <div style="margin-top:auto">
                <div class="panel-title" style="border:none; font-size:11px; margin-bottom:5px">24H Extremes</div>
                <div class="extreme-grid">
                    <span>P.MAX:</span> <span class="ex-val" id="ex-p-max">--</span>
                    <span>T.MAX:</span> <span class="ex-val" id="ex-t-max">--</span>
                    <span>P.MIN:</span> <span class="ex-val" id="ex-p-min">--</span>
                    <span>T.MIN:</span> <span class="ex-val" id="ex-t-min">--</span>
                </div>
            </div>
        </aside>

        <!-- 中栏 -->
        <main class="panel">
            <div class="chart-tabs">
                <button class="tab-btn active" onclick="switchTab('press')">PRESSURE HISTORY</button>
                <button class="tab-btn" onclick="switchTab('net')">NETWORK TRAFFIC</button>
            </div>
            <div id="main-chart"></div>
        </main>

        <!-- 右栏：系统状态重构 -->
        <aside class="panel">
            <div class="panel-title"><span>System Resources</span> <span id="cpu-freq-top" style="color:var(--text-mute)">-- MHz</span></div>

            <!-- CPU 板块 -->
            <div class="stat-block">
                <div class="stat-header">
                    <span class="stat-label">CPU CORE</span>
                    <span class="stat-highlight" style="color:var(--accent-blue)" id="cpu-usage-text">0%</span>
                </div>
                <div class="bar-container">
                    <div id="bar-cpu" class="bar-fill" style="width: 0%; background: var(--accent-blue)"></div>
                </div>
                <div class="detail-grid">
                    <div class="detail-item">
                        <span>Load Avg</span>
                        <span class="detail-val" id="val-loadavg">0.0 0.0 0.0</span>
                    </div>
                    <div class="detail-item">
                        <span>Temp / Procs</span>
                        <span class="detail-val"><span id="cpu-temp-val">--</span>°C / <span id="proc-count">--</span></span>
                    </div>
                </div>
            </div>

            <!-- RAM 板块 -->
            <div class="stat-block">
                <div class="stat-header">
                    <span class="stat-label">MEMORY</span>
                    <span class="stat-highlight" style="color:var(--accent-purple)" id="ram-usage-text">0/0 MB</span>
                </div>
                <div class="bar-container">
                    <div id="bar-ram" class="bar-fill" style="width: 0%; background: var(--accent-purple)"></div>
                </div>
                <div class="detail-grid">
                    <div class="detail-item">
                        <span>Buff/Cache</span>
                        <span class="detail-val" id="ram-buff">0 MB</span>
                    </div>
                    <div class="detail-item">
                        <span>Swap Used</span>
                        <span class="detail-val" id="swap-val">0 MB (0%)</span>
                    </div>
                </div>
            </div>

            <!-- DISK 板块 -->
            <div class="stat-block">
                <div class="stat-header">
                    <span class="stat-label">STORAGE (root)</span>
                    <span class="stat-highlight" style="color:var(--accent-green)" id="disk-usage-text">0/0 GB</span>
                </div>
                <div class="bar-container">
                    <div id="bar-disk" class="bar-fill" style="width: 0%; background: var(--accent-green)"></div>
                </div>
                <div class="detail-grid">
                    <div class="detail-item">
                        <span>Usage</span>
                        <span class="detail-val" id="disk-percent-text">0%</span>
                    </div>
                    <div class="detail-item">
                        <span>Free Space</span>
                        <span class="detail-val" id="disk-free-val">-- GB</span>
                    </div>
                </div>
            </div>

            <div class="uptime-tag" id="uptime-box">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg>
                <span id="uptime-text">--</span>
            </div>
        </aside>
    </div>

    <script>
        var myChart = echarts.init(document.getElementById('main-chart'));
        var currentTab = 'press';
        var netDataRX = []; var netDataTX = []; var timeLabels = [];

        function getOption(type, data) {
            const commonGrid = { top: 30, right: 20, bottom: 20, left: 50, containLabel: true, borderColor: '#334155' };
            const commonTooltip = { trigger: 'axis', backgroundColor: 'rgba(15,23,42,0.9)', borderColor: '#475569', textStyle: {color:'#fff'} };
            
            if (type === 'press') {
                const vals = data.map(i => i.p);
                const min = Math.min(...vals); const max = Math.max(...vals); const pad = (max - min) * 0.2;
                return {
                    grid: commonGrid, tooltip: commonTooltip,
                    xAxis: { type: 'category', data: data.map(i => i.t), boundaryGap: false, axisLine: {lineStyle:{color:'#475569'}} },
                    yAxis: { type: 'value', min: (min-pad).toFixed(1), max: (max+pad).toFixed(1), splitLine: {lineStyle:{color:'rgba(255,255,255,0.05)'}} },
                    series: [{
                        type: 'line', smooth: true, showSymbol: false,
                        lineStyle: { width: 3, color: '#22d3ee' },
                        areaStyle: { color: new echarts.graphic.LinearGradient(0,0,0,1,[{offset:0, color:'rgba(34,211,238,0.3)'}, {offset:1, color:'rgba(34,211,238,0)'}]) },
                        data: vals
                    }]
                };
            } else {
                return {
                    grid: commonGrid, tooltip: commonTooltip,
                    legend: { data: ['Download', 'Upload'], textStyle: {color: '#94a3b8'}, top: 0 },
                    xAxis: { type: 'category', data: timeLabels, boundaryGap: false },
                    yAxis: { type: 'value', splitLine: {lineStyle:{color:'rgba(255,255,255,0.05)'}}, axisLabel: {formatter: '{value} KB/s'} },
                    series: [
                        { name: 'Download', type: 'line', smooth: true, showSymbol: false, lineStyle: {width:2, color:'#10b981'}, areaStyle: {opacity:0.2, color:'#10b981'}, data: netDataRX },
                        { name: 'Upload', type: 'line', smooth: true, showSymbol: false, lineStyle: {width:2, color:'#8b5cf6'}, areaStyle: {opacity:0.2, color:'#8b5cf6'}, data: netDataTX }
                    ]
                };
            }
        }

        function switchTab(tab) {
            currentTab = tab;
            document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
            event.target.classList.add('active');
            updateUI();
        }

        function updateUI() {
            fetch('/api/data').then(r => r.json()).then(d => {
                if (d.sensor_current) {
                    const temp = d.sensor_current.temp;
                    const press = d.sensor_current.press;
                    document.getElementById('val-temp').innerText = temp.toFixed(1);
                    document.getElementById('val-press').innerText = press.toFixed(1);
                    
                    const bp = 100 + ((press - 1013.25) * 0.028);
                    document.getElementById('val-boil').innerText = bp.toFixed(1);
                    const alt = 44330 * (1 - Math.pow(press / 1013.25, 1/5.255));
                    document.getElementById('val-alt').innerText = alt.toFixed(0);

                    document.getElementById('ex-p-max').innerText = d.extremes.max_p.toFixed(0);
                    document.getElementById('ex-p-min').innerText = d.extremes.min_p.toFixed(0);
                    document.getElementById('ex-t-max').innerText = (d.extremes.max_t - 20).toFixed(0);
                    document.getElementById('ex-t-min').innerText = (d.extremes.min_t - 20).toFixed(0);
                }

                // --- 右侧栏深度优化 ---
                
                // 1. CPU
                document.getElementById('cpu-freq-top').innerText = d.sys.cpu_freq + " MHz";
                document.getElementById('cpu-usage-text').innerText = Math.round(d.sys.cpu_usage) + "%";
                document.getElementById('bar-cpu').style.width = d.sys.cpu_usage + "%";
                document.getElementById('val-loadavg').innerText = d.sys.load_avg;
                document.getElementById('cpu-temp-val').innerText = d.sys.cpu_temp.toFixed(1);
                document.getElementById('proc-count').innerText = d.sys.procs;

                // 2. RAM
                const ram = d.sys.ram_detail;
                document.getElementById('ram-usage-text').innerText = `${ram.ram_used} / ${ram.ram_total} MB`;
                document.getElementById('bar-ram').style.width = ram.ram_percent + "%";
                document.getElementById('ram-buff').innerText = ram.ram_buff_cache + " MB";
                document.getElementById('swap-val').innerText = `${ram.swap_used} MB`;

                // 3. Disk
                const disk = d.sys.disk_detail;
                document.getElementById('disk-usage-text').innerText = `${disk.used_gb} / ${disk.total_gb} GB`;
                document.getElementById('bar-disk').style.width = disk.percent + "%";
                document.getElementById('disk-percent-text').innerText = disk.percent + "%";
                document.getElementById('disk-free-val').innerText = (disk.total_gb - disk.used_gb).toFixed(1) + " GB";

                // Uptime
                document.getElementById('uptime-text').innerText = d.sys.uptime;

                // Ping
                const pingDot = document.getElementById('ping-dot');
                if (d.sys.ping_ok) {
                    pingDot.className = 'ping-dot status-ok';
                    document.getElementById('ping-val').innerText = `PING: ${d.sys.ping_ms}ms`;
                } else {
                    pingDot.className = 'ping-dot status-fail';
                    document.getElementById('ping-val').innerText = `PING: FAIL`;
                }

                // Chart
                const now = new Date();
                const timeStr = now.getHours() + ":" + (now.getMinutes()<10?'0':'') + now.getMinutes() + ":" + (now.getSeconds()<10?'0':'') + now.getSeconds();
                netDataRX.push(d.sys.net_rx_rate);
                netDataTX.push(d.sys.net_tx_rate);
                timeLabels.push(timeStr);
                if (netDataRX.length > 60) { netDataRX.shift(); netDataTX.shift(); timeLabels.shift(); }

                if (currentTab === 'press') {
                    myChart.setOption(getOption('press', d.sensor_history), true);
                } else {
                    myChart.setOption(getOption('net', null), true);
                }
            });
        }

        setInterval(updateUI, 2000);
        updateUI();
        window.onresize = () => myChart.resize();
    </script>
</body>
</html>
    ''')

@app.route('/api/data')
def get_data():
    update_net_rates()
    sys_status['cpu_usage'] = get_cpu_usage()
    sys_status['ram_detail'] = get_ram_details()
    sys_status['load_avg'] = get_load_avg()
    sys_status['cpu_temp'] = get_cpu_temp()
    sys_status['uptime'] = get_uptime()
    
    # 新增详情
    sys_status['cpu_freq'] = get_cpu_freq()
    p, c = get_proc_stats()
    sys_status['procs'] = p
    sys_status['ctxt'] = c
    
    disk_p, disk_u, disk_t = get_disk_details()
    sys_status['disk_detail'] = {"percent": disk_p, "used_gb": disk_u, "total_gb": disk_t}

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    limit = int(time.time()) - 86400
    c.execute("SELECT timestamp, pressure, temperature FROM sensor_log WHERE timestamp > ? ORDER BY timestamp ASC", (limit,))
    rows = c.fetchall()
    conn.close()

    sensor_hist = []
    sensor_curr = None
    if rows:
        step = 1 if len(rows) < 200 else 5
        for i in range(0, len(rows), step):
            t_str = time.strftime("%H:%M", time.localtime(rows[i][0]))
            sensor_hist.append({"t": t_str, "p": rows[i][1]})
        last = rows[-1]
        sensor_curr = {"temp": last[2], "press": last[1]}

    return jsonify({
        "sys": sys_status,
        "sensor_current": sensor_curr,
        "sensor_history": sensor_hist,
        "extremes": get_24h_extremes()
    })

if __name__ == '__main__':
    init_db()
    t1 = threading.Thread(target=thread_sensor, daemon=True)
    t1.start()
    t2 = threading.Thread(target=thread_ping, daemon=True)
    t2.start()
    print("R2S Quantum Monitor v5.0 Started on port 5000")
    app.run(host='0.0.0.0', port=15000, debug=False)