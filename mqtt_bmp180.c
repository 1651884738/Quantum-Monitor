/**
 * BMP180 Driver - Industrial Grade Strict Version
 * Fixes: -Werror=sign-conversion, -Wstrict-prototypes, -Wconversion
 */

// 必须定义这个宏才能在标准 C99 模式下使用 usleep
#define _DEFAULT_SOURCE

#include <errno.h>
#include <fcntl.h>
#include <linux/i2c-dev.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

// --- Configuration ---
#define I2C_BUS_PATH "/dev/i2c-0"
#define BMP180_ADDR 0x77

// --- Registers ---
#define REG_CALIB_START 0xAA
#define REG_CTRL_MEAS 0xF4
#define REG_OUT_MSB 0xF6
#define REG_CHIP_ID 0xD0

// --- Commands ---
#define CMD_READ_TEMP 0x2E
#define CMD_READ_PRESS 0x34

// --- Structs ---
typedef struct {
  int16_t ac1, ac2, ac3;
  uint16_t ac4, ac5, ac6;
  int16_t b1, b2;
  int16_t mb, mc, md;
} bmp180_calib_t;

// --- Global Context ---
static int i2c_fd = -1;
static bmp180_calib_t calib;
static const int OSS = 3;

// --- Low Level I2C Functions ---

// 修复：使用 size_t 匹配 read/write 标准定义
int i2c_write_reg(uint8_t reg, uint8_t value) {
  uint8_t buf[2] = {reg, value};
  if (write(i2c_fd, buf, 2) != 2) {
    perror("Error writing to I2C");
    return -1;
  }
  return 0;
}

// 修复：len 类型改为 size_t，并进行安全的返回值比较
int i2c_read_reg(uint8_t reg, uint8_t *buf, size_t len) {
  if (write(i2c_fd, &reg, 1) != 1) {
    perror("Error writing register address");
    return -1;
  }
  // read 返回 ssize_t (有符号)，len 是 size_t (无符号)
  // 强制转换比较是安全的，因为 len 不会是负数
  if (read(i2c_fd, buf, len) != (ssize_t)len) {
    perror("Error reading data");
    return -1;
  }
  return 0;
}

// --- BMP180 Specific Functions ---

// 修复：参数列表明确为 (void)
int bmp180_read_calibration(void) {
  uint8_t buf[22];
  if (i2c_read_reg(REG_CALIB_START, buf, 22) != 0)
    return -1;

  // 显式转换确保位移操作符合预期
  calib.ac1 = (int16_t)((buf[0] << 8) | buf[1]);
  calib.ac2 = (int16_t)((buf[2] << 8) | buf[3]);
  calib.ac3 = (int16_t)((buf[4] << 8) | buf[5]);
  calib.ac4 = (uint16_t)((buf[6] << 8) | buf[7]);
  calib.ac5 = (uint16_t)((buf[8] << 8) | buf[9]);
  calib.ac6 = (uint16_t)((buf[10] << 8) | buf[11]);
  calib.b1 = (int16_t)((buf[12] << 8) | buf[13]);
  calib.b2 = (int16_t)((buf[14] << 8) | buf[15]);
  calib.mb = (int16_t)((buf[16] << 8) | buf[17]);
  calib.mc = (int16_t)((buf[18] << 8) | buf[19]);
  calib.md = (int16_t)((buf[20] << 8) | buf[21]);

  fprintf(stderr, "Calibration Loaded. AC1:%d, AC5:%u, MC:%d\n", calib.ac1,
          calib.ac5, calib.mc);
  return 0;
}

// 修复：参数列表明确为 (void)
int bmp180_init(void) {
  if ((i2c_fd = open(I2C_BUS_PATH, O_RDWR)) < 0) {
    perror("Failed to open I2C bus");
    return -1;
  }

  if (ioctl(i2c_fd, I2C_SLAVE, BMP180_ADDR) < 0) {
    perror("Failed to acquire bus access");
    return -1;
  }

  uint8_t id;
  if (i2c_read_reg(REG_CHIP_ID, &id, 1) == 0) {
    if (id != 0x55) {
      fprintf(stderr, "Device ID mismatch! Expected 0x55, got 0x%02X\n", id);
      return -1;
    }
    fprintf(stderr, "BMP180 Found (ID: 0x%02X)\n", id);
  }

  if (bmp180_read_calibration() != 0)
    return -1;

  return 0;
}

// 修复：参数列表明确为 (void)
int32_t get_raw_temp(void) {
  uint8_t buf[2];
  i2c_write_reg(REG_CTRL_MEAS, CMD_READ_TEMP);
  usleep(5000);
  if (i2c_read_reg(REG_OUT_MSB, buf, 2) != 0)
    return -1;
  // 显式转换为 int32_t
  return (int32_t)((buf[0] << 8) | buf[1]);
}

// 修复：参数列表明确为 (void)
int32_t get_raw_pressure(void) {
  uint8_t buf[3];
  // 显式转换确保位运算不报警告
  uint8_t cmd = (uint8_t)(CMD_READ_PRESS | (OSS << 6));
  i2c_write_reg(REG_CTRL_MEAS, cmd);

  usleep(26000);

  if (i2c_read_reg(REG_OUT_MSB, buf, 3) != 0)
    return -1;

  // 这里的位运算稍微复杂，分步强制转换
  int32_t msb = (int32_t)buf[0];
  int32_t lsb = (int32_t)buf[1];
  int32_t xlsb = (int32_t)buf[2];

  return ((msb << 16) | (lsb << 8) | xlsb) >> (8 - OSS);
}

void read_sensor_data(float *temp_out, float *press_out) {
  int32_t ut = get_raw_temp();
  int32_t up = get_raw_pressure();

  if (ut < 0 || up < 0) {
    fprintf(stderr, "Sensor read error.\n");
    return;
  }

  // --- 温度计算 ---
  int32_t x1, x2, b5;
  // 强制类型转换，防止隐式符号扩展警告
  x1 = ((ut - (int32_t)calib.ac6) * (int32_t)calib.ac5) >> 15;
  x2 = ((int32_t)calib.mc << 11) / (x1 + calib.md);
  b5 = x1 + x2;

  // 修复：整数除以浮点数时，显式将整数转为 float
  *temp_out = (float)((b5 + 8) >> 4) / 10.0f;

  // --- 气压计算 (最复杂的混合运算部分) ---
  int32_t b3, b6, p;
  uint32_t b4, b7; // B4, B7 是无符号的，这是 Bosch 算法的规定

  b6 = b5 - 4000;

  // 所有的中间计算都显式转换，告诉编译器“我知道我在做什么”
  x1 = (calib.b2 * ((b6 * b6) >> 12)) >> 11;
  x2 = ((int32_t)calib.ac2 * b6) >> 11;
  int32_t x3 = x1 + x2;

  // b3 计算涉及 AC1 (signed)
  b3 = (((((int32_t)calib.ac1) * 4 + x3) << OSS) + 2) >> 2;

  x1 = ((int32_t)calib.ac3 * b6) >> 13;
  x2 = ((int32_t)calib.b1 * ((b6 * b6) >> 12)) >> 16;
  x3 = ((x1 + x2) + 2) >> 2;

  // b4 是 unsigned
  b4 = ((uint32_t)calib.ac4 * (uint32_t)(x3 + 32768)) >> 15;

  // 修复关键报错：((uint32_t)up - b3)
  // 编译器担心 b3 是有符号数，这里强制把 b3 当作无符号数参与运算
  // 在标准算法中，UP 通常大于 B3，或者依赖无符号溢出特性
  b7 = ((uint32_t)up - (uint32_t)b3) * (50000 >> OSS);

  if (b7 < 0x80000000) {
    // 修复：运算结果是 unsigned，赋值给 signed p 之前强制转换
    p = (int32_t)((b7 << 1) / b4);
  } else {
    p = (int32_t)((b7 / b4) << 1);
  }

  x1 = (p >> 8) * (p >> 8);
  x1 = (x1 * 3038) >> 16;
  x2 = (-7357 * p) >> 16;
  p = p + ((x1 + x2 + 3791) >> 4);

  // 修复：显式转 float
  *press_out = (float)p / 100.0f;
}

int main(void) {
  // 1. 初始化
  if (bmp180_init() != 0) {
    // 输出 JSON 格式的错误信息，方便 Python 解析
    fprintf(stderr, "{\"error\": \"init_failed\"}\n");
    return EXIT_FAILURE;
  }

// 2. 10次采样取平均 (保留之前的工业级滤波逻辑)
#define SAMPLE_COUNT 10
  double temp_sum = 0.0;
  double press_sum = 0.0;
  int valid = 0;

  for (int i = 0; i < SAMPLE_COUNT; i++) {
    float t, p;
    read_sensor_data(&t, &p);
    if (p > 300.0f) {
      temp_sum += (double)t;
      press_sum += (double)p;
      valid++;
    }
    usleep(50000); // 50ms 间隔
  }

  close(i2c_fd);

  if (valid == 0) {
    fprintf(stderr, "{\"error\": \"read_failed\"}\n");
    return EXIT_FAILURE;
  }

  // 3. 输出标准 JSON (关键步骤)
  double avg_temp = temp_sum / valid;
  double avg_press = press_sum / valid;

  // 输出格式： {"temperature": 26.50, "pressure": 1013.25}
  printf("{\"temperature\": %.2f, \"pressure\": %.2f}\n", avg_temp, avg_press);

  return EXIT_SUCCESS;
}

// // 修复：main 参数明确为 (void)
// int main(void) {
//   printf("Starting BMP180 Industrial Driver...\n");

//   if (bmp180_init() != 0) {
//     return EXIT_FAILURE;
//   }

//   // --- 采样配置 ---
// #define SAMPLE_COUNT 10          // 采样次数
// #define SAMPLE_INTERVAL_US 50000 // 采样间隔 50ms (微秒)

//   // 使用 double 累加，防止多次累加后的浮点精度丢失
//   double temp_sum = 0.0;
//   double press_sum = 0.0;
//   int valid_samples = 0;
//   // printf("Sampling %d times to filter noise...\n", SAMPLE_COUNT); //
//   // 调试时可开启

//   for (int i = 0; i < SAMPLE_COUNT; i++) {
//     float t_inst, p_inst;

//     // 读取瞬时值
//     read_sensor_data(&t_inst, &p_inst);

//     // 简单的异常值过滤 (Sanity Check)
//     // 气压不可能小于 300hPa (除非你在台风眼中或万米高空)，也不可能为 0
//     if (p_inst > 300.0f) {
//       temp_sum += (double)t_inst;
//       press_sum += (double)p_inst;
//       valid_samples++;
//     } else {
//       fprintf(stderr, "Warning: Skipped invalid sample #%d\n", i + 1);
//     }

//     // 稍微延时，避免 I2C 总线拥堵和传感器自热
//     if (i < SAMPLE_COUNT - 1) {
//       usleep(SAMPLE_INTERVAL_US);
//     }
//   }

//   // 检查是否所有采样都失败了
//   if (valid_samples == 0) {
//     fprintf(stderr, "Error: No valid samples collected.\n");
//     close(i2c_fd);
//     return EXIT_FAILURE;
//   }

//   // 计算平均值
//   float temperature, pressure;
//   temperature = (float)(temp_sum / valid_samples);
//   pressure = (float)(press_sum / valid_samples);

//   //   float temperature, pressure;

//   //   while (1) {
//   //     read_sensor_data(&temperature, &pressure);

//   //     printf("[Sensor Data] Temp: %6.2f C | Pressure: %8.2f hPa \r",
//   //            (double)temperature, (double)pressure);
//   //     fflush(stdout);

//   //     sleep(1);
//   //   }

//   close(i2c_fd);
//   return EXIT_SUCCESS;
// }