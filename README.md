# NanoPi R2S 工业级实时气象站

![Status](https://img.shields.io/badge/Status-Industrial%20Grade-blue)
![Platform](https://img.shields.io/badge/Platform-NanoPi%20R2S-orange)
![License](https://img.shields.io/badge/License-MIT-green)

本项目是一个专为 NanoPi R2S 设计的工业级实时气象监控系统。它结合了严格的 C 语言底层驱动、Python Flask 后台逻辑以及 ECharts 可视化前端，能够精确采集并记录环境温度与气压数据。

## 🌟 核心特性

- **工业级 C 驱动**: `mqtt_bmp180.c` 遵循严格的类型检查和异常处理逻辑，支持 10 次采样滤波算法。
- **自动化采集**: Python 后台定时调用 C 程序，实现 7*24 小时不间断数据记录。
- **可视化仪表盘**: 基于 Flask 的 Web 服务，实时展示气象趋势图。
- **本地存储**: 使用 SQLite3 数据库，轻量且可靠。

---

## 🏗️ 项目架构

```mermaid
graph TD
    A[BMP180 传感器] -- I2C 总线 --> B[C 驱动程序: weather_logger]
    B -- JSON 输出 --> C[Python 后台: app.py]
    C -- 存储 --> D[(SQLite3 DB: weather.db)]
    C -- 渲染 --> E[Web 仪表盘]
    E -- 交互 --> F[用户浏览器]
```

---

## 🛠️ Linux (Armbian) I2C 设备加载指南

在 NanoPi R2S (Armbian) 上，加载 I2C 设备需要经过以下关键步骤：

### 1. 启用硬件适配器 (Overlays)
由于 R2S 的 I2C 引脚默认可能未激活，需要通过设备树插件启用：
1.  运行 `sudo armbian-config`。
2.  进入 **System** -> **Hardware**。
3.  勾选 `i2c0` (或对应的 I2C 接口)。
4.  保存并重启。
*注：也可以手动编辑 `/boot/armbianEnv.txt`，在 `overlays=` 后面添加 `i2c0`。*

### 2. 加载内核模块
确保 `i2c-dev` 用户级驱动模块已加载：
```bash
sudo modprobe i2c-dev
# 如果希望开机自动加载，请将其添加到 /etc/modules
echo "i2c-dev" | sudo tee -a /etc/modules
```

### 3. 验证设备节点
生成的设备文件通常位于 `/dev/i2c-0`。使用 `i2c-tools` 验证：
```bash
# 查看所有 I2C 总线
i2cdetect -l

# 扫描总线 0 上的设备 (BMP180 默认地址为 0x77)
sudo i2cdetect -y 0
```
如果在 `0x77` 位置显示数字，说明物理连接与驱动加载均已成功。

---

## 🚀 快速开始

### 硬件链接
- VCC -> 3.3V
- GND -> GND
- SCL -> I2C_SCL (R2S Pin 5)
- SDA -> I2C_SDA (R2S Pin 3)

### 编译驱动
```bash
make clean
make
```
编译生成的二进制文件位于 `build/weather_logger`。

### 部署 Web 服务
1. 安装 Python 依赖：
   ```bash
   pip3 install flask
   ```
2. 启动服务：
   ```bash
   python3 app.py
   ```
3. 访问 Web 页面：`http://[Your-IP]:5000`

---

## 📂 文件说明

- `mqtt_bmp180.c`: 传感器核心驱动，负责 I2C 通信与 Bosch 补偿算法。
- `app.py`: Web Server 与数据采集调度器。
- `Makefile`: 自动化构建脚本，包含严格的编译参数（如 `-Werror`, `-Wconversion`）。
- `weather.db`: 自动生成的数据库文件。

---

> [!NOTE]
> 本项目的 C 驱动模块在设计时考虑了鲁棒性。若启动时发现 `init_failed`，请检查硬件接线或 I2C 总线权限（通常需要 root 权限或将用户加入 `i2c` 组）。
