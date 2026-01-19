import subprocess
import json
import sqlite3
import time
import threading
from flask import Flask, render_template_string, jsonify

# --- 配置 ---
C_PROGRAM_PATH = './build/weather_logger' # C程序的路径
DB_PATH = 'weather.db'
COLLECT_INTERVAL = 60 # 采集间隔(秒)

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

# --- 核心：调用 C 程序并存库 ---
def run_sensor_job():
    try:
        # 1. 调用 C 程序 (像在命令行执行一样)
        result = subprocess.run([C_PROGRAM_PATH], capture_output=True, text=True)
        
        if result.returncode != 0:
            print(f"Error: C program failed: {result.stderr}")
            return

        # 2. 解析 JSON 输出
        # C 程序输出的是: {"temperature": 26.50, "pressure": 1013.25}
        raw_output = result.stdout.strip()
        data = json.loads(raw_output)

        if "error" in data:
            print(f"Sensor Error: {data['error']}")
            return

        temp = data['temperature']
        press = data['pressure']

        # 3. 存入数据库
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("INSERT INTO sensor_log (timestamp, temperature, pressure) VALUES (?, ?, ?)",
                  (int(time.time()), temp, press))
        conn.commit()
        conn.close()

        print(f"[Saved] T={temp}°C, P={press}hPa")

    except json.JSONDecodeError:
        print(f"Error: Invalid JSON from C program: {raw_output}")
    except Exception as e:
        print(f"System Error: {e}")

# --- 后台定时线程 ---
def background_loop():
    while True:
        run_sensor_job()
        time.sleep(COLLECT_INTERVAL)

# --- Web 路由 ---
@app.route('/')
def index():
    return render_template_string('''
<!DOCTYPE html>
<html>
<head>
    <title>NanoPi R2S 实时气象站</title>
    <script src="https://cdn.jsdelivr.net/npm/echarts@5.4.3/dist/echarts.min.js"></script>
    <style>
        body { font-family: sans-serif; padding: 20px; background: #f0f2f5; }
        .card { background: white; padding: 20px; margin-bottom: 20px; border-radius: 8px; box-shadow: 0 2px 5px rgba(0,0,0,0.1); }
        .value-display { font-size: 2em; font-weight: bold; color: #333; }
        .unit { font-size: 0.5em; color: #666; }
    </style>
</head>
<body>
    <div class="card">
        <h3>当前状态 (每{{ interval }}秒更新)</h3>
        <div id="live-data">加载中...</div>
    </div>
    <div class="card">
        <h3>24小时气压趋势</h3>
        <div id="chart" style="width: 100%; height: 350px;"></div>
    </div>

    <script>
        var myChart = echarts.init(document.getElementById('chart'));
        
        function refreshData() {
            fetch('/api/data')
                .then(r => r.json())
                .then(data => {
                    // 更新大字读数
                    if(data.current) {
                        document.getElementById('live-data').innerHTML = 
                            `🌡️ ${data.current.temp} <span class="unit">°C</span> &nbsp;&nbsp; ` +
                            `⏲️ ${data.current.press} <span class="unit">hPa</span>`;
                    }

                    // 更新图表
                    myChart.setOption({
                        tooltip: { trigger: 'axis' },
                        xAxis: { type: 'category', data: data.history.map(i => i.time) },
                        yAxis: { type: 'value', min: 'dataMin' },
                        series: [{
                            data: data.history.map(i => i.press),
                            type: 'line',
                            smooth: true,
                            areaStyle: {}
                        }]
                    });
                });
        }

        // 页面加载后立即刷新，然后定时刷新
        refreshData();
        setInterval(refreshData, 5000); // 网页端每5秒去 Python 那里问一次最新数据
    </script>
</body>
</html>
    ''', interval=COLLECT_INTERVAL)

@app.route('/api/data')
def get_data():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    # 获取最近24小时的数据 (假设每分钟一条，取最近1440条)
    # 也可以按需降采样
    limit_time = int(time.time()) - 86400
    c.execute("SELECT timestamp, temperature, pressure FROM sensor_log WHERE timestamp > ? ORDER BY timestamp ASC", (limit_time,))
    rows = c.fetchall()
    conn.close()

    history = []
    current = None
    
    if rows:
        # 格式化时间
        for r in rows:
            t_str = time.strftime("%H:%M", time.localtime(r[0]))
            history.append({"time": t_str, "temp": r[1], "press": r[2]})
        
        last_row = rows[-1]
        current = {"temp": last_row[1], "press": last_row[2]}

    return jsonify({"current": current, "history": history})

if __name__ == '__main__':
    # 1. 初始化数据库
    init_db()
    
    # 2. 启动后台采集线程 (Daemon模式，随主线程退出而退出)
    t = threading.Thread(target=background_loop, daemon=True)
    t.start()
    
    # 3. 启动 Web 服务
    print("Web server started on port 5000...")
    app.run(host='0.0.0.0', port=5000, debug=False) 
    # 注意：在生产环境用 debug=True 可能会导致 线程启动两次，建议设为 False