import subprocess
import json
import sqlite3
import time
import threading
from flask import Flask, render_template_string, jsonify

# --- 配置 ---
C_PROGRAM_PATH = './build/weather_logger'
DB_PATH = 'weather.db'
COLLECT_INTERVAL = 60  # 60秒采集一次
TEMP_OFFSET = 20.0 

app = Flask(__name__)

# --- 数据库初始化 ---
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

# --- 后台采集任务 ---
def run_sensor_job():
    try:
        result = subprocess.run([C_PROGRAM_PATH], capture_output=True, text=True)
        if result.returncode != 0: return
        
        output_lines = result.stdout.strip().split('\n')
        json_line = output_lines[-1]
        data = json.loads(json_line)
        
        if "error" in data: return

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("INSERT INTO sensor_log (timestamp, temperature, pressure) VALUES (?, ?, ?)",
                  (int(time.time()), data['temperature'] - TEMP_OFFSET, data['pressure']))
        conn.commit()
        conn.close()
        # print(f"[Saved] {data['temperature']}C, {data['pressure']}hPa")

    except Exception as e:
        print(f"Error: {e}")

def background_loop():
    while True:
        run_sensor_job()
        time.sleep(COLLECT_INTERVAL)

# --- 核心算法：气象与健康建议 ---
def generate_advice(current_p, history_rows):
    """
    current_p: 当前气压
    history_rows: 数据库取出的历史记录 (timestamp, temp, press)
    """
    if not history_rows or len(history_rows) < 10:
        return {
            "title": "ANALYZING SYSTEM DATA...",
            "desc": "正在收集足够的数据基准，请稍后...",
            "level": "info" # info, success, warning, danger
        }

    # 寻找大约3小时前的数据 (180分钟 * 60秒 = 10800秒)
    # 因为采集间隔是60秒，我们尽量找 index 靠前的
    target_time = time.time() - (3 * 3600)
    
    # 简单的查找算法：找时间戳最接近 target_time 的那条数据
    past_p = None
    for r in history_rows:
        if r[0] >= target_time:
            past_p = r[2]
            break
    
    if past_p is None: past_p = history_rows[0][2] # 如果数据不够3小时，就拿最早的

    diff = current_p - past_p
    
    # 阈值判断 (3小时内的变化)
    if diff < -2.5:
        return {
            "title": "⚠️ LOW PRESSURE ALERT (气压急降)",
            "desc": "检测到气压快速下降。可能即将有降雨或大风。关节炎患者可能感到不适，易发偏头痛。建议室内活动。",
            "level": "danger"
        }
    elif diff < -0.5:
        return {
            "title": "📉 DOWNWARD TREND (缓慢下降)",
            "desc": "气压正在缓慢走低，天气可能转阴。人体感觉尚可，但敏感体质者请注意保暖。",
            "level": "warning"
        }
    elif diff > 1.5:
        return {
            "title": "🔵 HIGH PRESSURE SYSTEM (高压控制)",
            "desc": "气压显著上升，天气转晴。空气可能干燥，建议补水。心情通常较好。",
            "level": "primary"
        }
    else:
        return {
            "title": "✅ ATMOSPHERE STABLE (气象稳定)",
            "desc": "气压波动微小，气象条件平稳。适宜日常生活和户外运动。人体舒适度高。",
            "level": "success"
        }

# --- 页面路由 ---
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
    <link href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@300;500;700&family=JetBrains+Mono:wght@400;700&display=swap" rel="stylesheet">
    <style>
        :root {
            --neon-blue: #22d3ee;
            --neon-rose: #fb7185;
            --neon-purple: #c084fc;
            --glass-bg: rgba(255, 255, 255, 0.03);
            --glass-border: rgba(255, 255, 255, 0.1);
            --text-main: #f8fafc;
            --text-dim: #94a3b8;
        }

        @keyframes bg-breathing {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }

        @keyframes pulse-dot {
            0% { transform: scale(1); opacity: 1; }
            100% { transform: scale(2.5); opacity: 0; }
        }

        @keyframes fade-in-up {
            from { opacity: 0; transform: translateY(20px); }
            to { opacity: 1; transform: translateY(0); }
        }

        body {
            margin: 0;
            padding: 0;
            font-family: 'Space Grotesk', sans-serif;
            background: radial-gradient(circle at 50% 50%, #1e1b4b, #0f172a, #020617);
            background-size: 200% 200%;
            animation: bg-breathing 15s ease infinite;
            color: var(--text-main);
            min-height: 100vh;
            display: flex;
            justify-content: center;
            overflow-x: hidden;
        }

        .container {
            width: 100%;
            max-width: 1100px;
            padding: 40px 20px;
            display: grid;
            grid-template-columns: repeat(2, 1fr);
            gap: 25px;
            animation: fade-in-up 0.8s cubic-bezier(0.16, 1, 0.3, 1);
        }

        /* 顶部导航与状态 */
        .header {
            grid-column: 1 / -1;
            display: flex;
            justify-content: space-between;
            align-items: flex-end;
            margin-bottom: 10px;
        }

        .header h1 {
            font-size: 1.8rem;
            margin: 0;
            background: linear-gradient(to right, var(--neon-blue), var(--neon-purple));
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            font-weight: 700;
            letter-spacing: -1px;
        }

        .status-pill {
            display: flex;
            align-items: center;
            gap: 10px;
            background: var(--glass-bg);
            border: 1px solid var(--glass-border);
            padding: 6px 14px;
            border-radius: 100px;
            font-size: 0.8rem;
            font-family: 'JetBrains Mono';
            color: var(--neon-blue);
        }

        .pulse-core {
            width: 6px;
            height: 6px;
            background: var(--neon-blue);
            border-radius: 50%;
            position: relative;
        }

        .pulse-ring {
            position: absolute;
            width: 100%;
            height: 100%;
            background: var(--neon-blue);
            border-radius: 50%;
            animation: pulse-dot 2s infinite;
        }

        /* 玻璃卡片通用 */
        .glass-card {
            background: var(--glass-bg);
            backdrop-filter: blur(25px);
            -webkit-backdrop-filter: blur(25px);
            border: 1px solid var(--glass-border);
            border-radius: 24px;
            padding: 30px;
            transition: all 0.4s cubic-bezier(0.175, 0.885, 0.32, 1.275);
            position: relative;
            overflow: hidden;
        }

        .glass-card:hover {
            transform: translateY(-8px);
            border-color: rgba(255, 255, 255, 0.2);
            box-shadow: 0 20px 40px rgba(0,0,0,0.4);
        }

        .glass-card::before {
            content: '';
            position: absolute;
            top: 0; left: -100%;
            width: 100%; height: 100%;
            background: linear-gradient(90deg, transparent, rgba(255,255,255,0.05), transparent);
            transition: 0.5s;
        }

        .glass-card:hover::before {
            left: 100%;
        }

        /* 数值显示 */
        .metric-title {
            font-size: 0.75rem;
            color: var(--text-dim);
            text-transform: uppercase;
            letter-spacing: 2px;
            margin-bottom: 5px;
            display: flex;
            align-items: center;
            gap: 8px;
        }

        .metric-value {
            font-family: 'JetBrains Mono';
            font-size: 3.5rem;
            font-weight: 700;
            display: flex;
            align-items: baseline;
            transition: all 0.3s;
        }

        .metric-unit {
            font-size: 1.2rem;
            color: var(--text-dim);
            margin-left: 8px;
            font-weight: 300;
        }

        /* AI 建议区域 */
        .advice-section {
            grid-column: 1 / -1;
            display: grid;
            grid-template-columns: 80px 1fr;
            align-items: center;
            padding: 24px;
            background: linear-gradient(135deg, rgba(34, 211, 238, 0.05), rgba(192, 132, 252, 0.05));
        }

        .advice-icon-wrap {
            font-size: 2.5rem;
            display: flex;
            justify-content: center;
            filter: drop-shadow(0 0 10px rgba(255,255,255,0.2));
        }

        .advice-text h3 {
            margin: 0 0 8px 0;
            font-size: 1.1rem;
            letter-spacing: 1px;
        }

        .advice-text p {
            margin: 0;
            color: var(--text-dim);
            line-height: 1.6;
            font-size: 0.95rem;
        }

        /* 图表容器 */
        .chart-box {
            grid-column: 1 / -1;
            height: 450px;
            padding: 20px;
        }

        .footer {
            grid-column: 1 / -1;
            text-align: center;
            padding: 20px;
            color: #475569;
            font-size: 0.7rem;
            font-family: 'JetBrains Mono';
            letter-spacing: 1px;
        }

        /* 移动端适配 */
        @media (max-width: 768px) {
            .container { grid-template-columns: 1fr; padding: 20px 15px; }
            .header h1 { font-size: 1.4rem; }
            .metric-value { font-size: 2.8rem; }
            .chart-box { height: 350px; }
            .advice-section { grid-template-columns: 1fr; text-align: center; gap: 15px; }
        }
    </style>
</head>
<body>
    <div class="container" id="main-content">
        <header class="header">
            <div>
                <h1>QUANTUM_MONITOR v2.5</h1>
                <div style="font-size: 0.7rem; color: var(--text-dim); margin-top: 4px;">NANOPI R2S // INDUSTRIAL_KERNEL</div>
            </div>
            <div class="status-pill">
                <div class="pulse-core"><div class="pulse-ring"></div></div>
                LIVE_FEED
            </div>
        </header>

        <!-- AI 建议 -->
        <div class="glass-card advice-section" id="advice-card">
            <div class="advice-icon-wrap" id="advice-icon">🧬</div>
            <div class="advice-text">
                <h3 id="advice-title" style="color: var(--neon-blue);">KERNEL ANALYZING...</h3>
                <p id="advice-desc">System is syncing with BMP180 sensor data to generate atmosphere environmental report...</p>
            </div>
        </div>

        <!-- 温度卡片 -->
        <div class="glass-card">
            <div class="metric-title">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="var(--neon-rose)" stroke-width="2.5"><path d="M14 4v10.54a4 4 0 1 1-4 0V4a2 2 0 0 1 4 0Z"/></svg>
                Chassis Temperature
            </div>
            <div class="metric-value" style="color: var(--neon-rose); text-shadow: 0 0 20px rgba(251, 113, 133, 0.3);">
                <span id="temp-val">--</span><span class="metric-unit">°C</span>
            </div>
        </div>

        <!-- 气压卡片 -->
        <div class="glass-card">
            <div class="metric-title">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="var(--neon-blue)" stroke-width="2.5"><circle cx="12" cy="12" r="10"/><path d="m16 12-4-4-4 4M12 16V8"/></svg>
                Barometric Pressure
            </div>
            <div class="metric-value" style="color: var(--neon-blue); text-shadow: 0 0 20px rgba(34, 211, 238, 0.3);">
                <span id="press-val">--</span><span class="metric-unit">hPa</span>
            </div>
        </div>

        <!-- 图表 -->
        <div class="glass-card chart-box">
            <div id="metric-chart" style="width: 100%; height: 100%;"></div>
        </div>

        <footer class="footer">
            [SYS_UPTIME: STABLE] | [BUS: I2C-1] | [TARGET: weather_logger] | REF_INT: {{ interval }}S
        </footer>
    </div>

    <script>
        const chartDom = document.getElementById('metric-chart');
        const myChart = echarts.init(chartDom, null, { renderer: 'canvas' });

        const chartOption = {
            backgroundColor: 'transparent',
            tooltip: {
                trigger: 'axis',
                backgroundColor: 'rgba(15, 23, 42, 0.8)',
                borderColor: 'rgba(255, 255, 255, 0.1)',
                borderWidth: 1,
                textStyle: { color: '#f8fafc', fontFamily: 'JetBrains Mono' },
                axisPointer: { lineStyle: { color: 'rgba(34, 211, 238, 0.3)', width: 2 } }
            },
            grid: { top: '10%', left: '3%', right: '4%', bottom: '3%', containLabel: true },
            xAxis: {
                type: 'category',
                boundaryGap: false,
                axisLine: { lineStyle: { color: 'rgba(255, 255, 255, 0.1)' } },
                axisLabel: { color: '#64748b', fontFamily: 'JetBrains Mono', fontSize: 10 },
                splitLine: { show: false }
            },
            yAxis: {
                type: 'value',
                min: 'dataMin',
                max: 'dataMax',
                axisLine: { show: false },
                axisLabel: { color: '#64748b', fontFamily: 'JetBrains Mono' },
                splitLine: { lineStyle: { color: 'rgba(255, 255, 255, 0.05)', type: 'dashed' } }
            },
            series: [{
                name: 'Pressure',
                type: 'line',
                smooth: 0.4,
                showSymbol: false,
                lineStyle: {
                    width: 4,
                    color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [
                        { offset: 0, color: '#3b82f6' },
                        { offset: 1, color: '#22d3ee' }
                    ]),
                    shadowColor: 'rgba(34, 211, 238, 0.5)',
                    shadowBlur: 15
                },
                areaStyle: {
                    color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                        { offset: 0, color: 'rgba(34, 211, 238, 0.15)' },
                        { offset: 1, color: 'rgba(34, 211, 238, 0)' }
                    ])
                },
                data: []
            }]
        };

        myChart.setOption(chartOption);

        function updateData() {
            fetch('/api/data').then(res => res.json()).then(data => {
                if(!data.current) return;

                // 更新仪表数值
                document.getElementById('temp-val').innerText = data.current.temp.toFixed(1);
                document.getElementById('press-val').innerText = data.current.press.toFixed(1);

                // 更新建议卡片
                const adv = data.advice;
                const card = document.getElementById('advice-card');
                const title = document.getElementById('advice-title');
                const desc = document.getElementById('advice-desc');
                const icon = document.getElementById('advice-icon');

                title.innerText = adv.title;
                desc.innerText = adv.desc;

                // 颜色映射
                const colors = {
                    'success': 'var(--neon-blue)',
                    'warning': 'var(--neon-purple)',
                    'danger': 'var(--neon-rose)',
                    'primary': 'var(--neon-blue)',
                    'info': 'var(--text-dim)'
                };
                title.style.color = colors[adv.level] || colors.info;
                card.style.borderLeft = `4px solid ${colors[adv.level] || 'transparent'}`;

                // 更新图标
                const icons = { 'success': '🟢', 'warning': '⚡', 'danger': '🚨', 'primary': '🌤️', 'info': '🧬' };
                icon.innerText = icons[adv.level] || '🧬';

                // 更新折线图
                myChart.setOption({
                    xAxis: { data: data.history.map(h => h.time) },
                    series: [{ data: data.history.map(h => h.press) }]
                });
            });
        }

        updateData();
        setInterval(updateData, 5000);
        window.addEventListener('resize', () => myChart.resize());
    </script>
</body>
</html>
''', interval=COLLECT_INTERVAL)

@app.route('/api/data')
def get_data():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    # 取24小时数据
    limit = int(time.time()) - 86400
    c.execute("SELECT timestamp, temperature, pressure FROM sensor_log WHERE timestamp > ? ORDER BY timestamp ASC", (limit,))
    rows = c.fetchall()
    conn.close()

    history = []
    current_p = 0
    current_t = 0
    
    if rows:
        # 降采样，防止前端卡顿
        step = 1 if len(rows) < 200 else 5
        for i in range(0, len(rows), step):
            r = rows[i]
            history.append({
                "time": time.strftime("%H:%M", time.localtime(r[0])),
                "press": r[2]
            })
        
        current_t = rows[-1][1]
        current_p = rows[-1][2]

    # 生成建议 (传入当前气压 和 原始历史数据)
    advice = generate_advice(current_p, rows)

    return jsonify({
        "current": {"temp": current_t, "press": current_p},
        "history": history,
        "advice": advice
    })

if __name__ == '__main__':
    init_db()
    t = threading.Thread(target=background_loop, daemon=True)
    t.start()
    print("Dashboard running at http://0.0.0.0:5000")
    app.run(host='0.0.0.0', port=5000, debug=False)