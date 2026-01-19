import requests
import pandas as pd
import time
import schedule
import os
from datetime import datetime

# --- 配置 ---
# 目标数据接口
API_URL = "http://www.nmc.cn/f/rest/passed/all"
# 必须先访问的主页（用来获取 Cookie）
REFERER_URL = "http://www.nmc.cn/publish/observations/china/dm/weatherchart-h000.htm"

def fetch_pressure_data():
    current_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    print(f"\n[{current_time}] 正在初始化会话 (模拟浏览器登录)...")
    
    try:
        # 1. 创建一个 Session 对象 (它会自动保存 Cookies)
        session = requests.Session()
        
        # 2. 设置通用的浏览器 Header
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'application/json, text/javascript, */*; q=0.01',
            'Accept-Language': 'zh-CN,zh;q=0.9',
            'Referer': 'http://www.nmc.cn/',
            'X-Requested-With': 'XMLHttpRequest'
        }
        session.headers.update(headers)

        # 3. 【关键步骤】先访问一下主页，骗取 Cookie
        print(">>> 正在访问主页获取通行证(Cookie)...")
        session.get(REFERER_URL, timeout=10)
        
        # 4. 带着 Cookie 访问真正的数据接口
        print(">>> 正在抓取气象数据...")
        params = {
            'limit': 9999,  # 尝试请求更多数据
            '_': int(time.time() * 1000)
        }
        response = session.get(API_URL, params=params, timeout=10)
        response.raise_for_status()
        
        data = response.json()

        # 5. 校验数据
        if not data:
            print("❌ 依然返回空数据。可能原因：")
            print("   1. IP 被暂时封禁（建议切换 Wi-Fi/手机热点再试）")
            print("   2. 该时段官网确实无数据更新")
            return

        print(f"✅ 成功获取到 {len(data)} 条原始数据，正在解析...")

        # 6. 解析数据
        rows = []
        for item in data:
            if not isinstance(item, dict): continue
            
            station = item.get('station', {})
            # 注意：不同接口字段可能不同，这里针对 passed/all 接口
            pressure = item.get('pressure') 
            
            if pressure is not None and pressure != 9999 and pressure != '':
                rows.append({
                    '时间': datetime.now().strftime('%Y-%m-%d %H:%M'),
                    '省份': station.get('province', ''),
                    '城市': station.get('city', ''),
                    '站号': station.get('code', ''),
                    '海平面气压(hPa)': pressure,
                    '气温': item.get('temperature', '')
                })

        if not rows:
            print("❌ 数据解析后为空 (所有站点均无有效气压数据)。")
            return

        # 7. 保存
        df = pd.DataFrame(rows)
        file_name = f"pressure_data_{datetime.now().strftime('%Y%m%d')}.csv"
        script_dir = os.path.dirname(os.path.abspath(__file__))
        file_path = os.path.join(script_dir, file_name)
        
        if not os.path.isfile(file_path):
            df.to_csv(file_path, index=False, encoding='utf-8-sig')
        else:
            df.to_csv(file_path, mode='a', index=False, header=False, encoding='utf-8-sig')
            
        print(f"✅ 完美！数据已写入: {file_path}")

    except Exception as e:
        print(f"❌ 发生异常: {e}")

# --- 立即执行一次测试 ---
fetch_pressure_data()

# --- 定时任务 (如果你只跑一次，下面可以忽略) ---
# schedule.every().day.at("08:35").do(fetch_pressure_data)
# while True:
#     schedule.run_pending()
#     time.sleep(10)