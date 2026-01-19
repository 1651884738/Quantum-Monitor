import socket
import concurrent.futures
from datetime import datetime

# ================= 配置区域 =================
TARGET_IP = "111.31.173.137"
TIMEOUT = 0.5           # 超时时间(秒)，越短越快，但网络差时可能漏报
MAX_THREADS = 200       # 线程数量，建议 100-500 之间，取决于你的电脑和网络性能
# ===========================================

def scan_port(port):
    """
    扫描单个端口的函数
    返回: 开放的端口号 或 None
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(TIMEOUT)
    try:
        # connect_ex 返回 0 表示成功，其他值表示失败
        result = s.connect_ex((TARGET_IP, port))
        if result == 0:
            print(f"[+] 发现开放端口: {port}")
            s.close()
            return port
        s.close()
    except:
        pass
    return None

def main():
    print("-" * 50)
    print(f"开始扫描目标: {TARGET_IP}")
    print(f"扫描范围: 1 - 65535")
    print(f"并发线程: {MAX_THREADS}")
    print(f"开始时间: {datetime.now()}")
    print("-" * 50)

    open_ports = []

    # 使用线程池进行并发扫描
    # range(1, 65536) 包含端口 1 到 65535
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_THREADS) as executor:
        # 提交所有扫描任务
        # map 会按顺序返回结果，但这里我们需要尽快拿到结果，所以用 submit + as_completed 也可以
        # 这里为了代码简洁，使用 map，然后过滤掉 None
        results = executor.map(scan_port, range(1, 65536))
        
        for port in results:
            if port is not None:
                open_ports.append(port)

    print("-" * 50)
    print(f"扫描结束: {datetime.now()}")
    
    # 最终汇总
    if open_ports:
        open_ports.sort()
        print(f"\n[汇总] 目标 {TARGET_IP} 共开放了 {len(open_ports)} 个端口:")
        print(open_ports)
    else:
        print(f"\n[汇总] 未发现任何开放端口 (可能是防火墙拦截或所有端口关闭)。")

if __name__ == "__main__":
    main()