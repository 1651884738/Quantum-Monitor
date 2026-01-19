# ==============================================================================
# Automotive/Industrial Grade Makefile for NanoPi R2S Sensor Project
# ==============================================================================
# Target Binary Name
TARGET      := weather_logger

# ------------------------------------------------------------------------------
# Toolchain Configuration (Cross-Compile Support)
# ------------------------------------------------------------------------------
# Use "CROSS_COMPILE=aarch64-linux-gnu-" make to cross-compile
CROSS_COMPILE ?=
CC          := $(CROSS_COMPILE)gcc
STRIP       := $(CROSS_COMPILE)strip

# ------------------------------------------------------------------------------
# Directories
# ------------------------------------------------------------------------------
BUILD_DIR   := build
SRC_DIR     := .

# ------------------------------------------------------------------------------
# Source Files & Object Files
# ------------------------------------------------------------------------------
# Automatically find all .c files in the directory
SRCS        := $(wildcard $(SRC_DIR)/*.c)
OBJS        := $(SRCS:$(SRC_DIR)/%.c=$(BUILD_DIR)/%.o)
DEPS        := $(OBJS:.o=.d)

# ------------------------------------------------------------------------------
# Libraries & Includes
# ------------------------------------------------------------------------------
# -lm: Math library, -lsqlite3: SQLite database
# LIBS        := -lsqlite3 -lm
LIBS        := -lm
INCLUDES    := -I.

# ------------------------------------------------------------------------------
# Compiler Flags (Strict Quality Control)
# ------------------------------------------------------------------------------
# -std=c99                  : Use C99 standard
# -Wall -Wextra             : Enable all standard warnings
# -Werror                   : Treat warnings as errors (Zero Tolerance Policy)
# -Wshadow                  : Warn when a local variable shadows another
# -Wconversion              : Warn for implicit type conversions (Crucial for embedded)
# -Wstrict-prototypes       : Enforce function prototypes
# -fstack-protector-strong  : Stack overflow protection (Security)
# -D_FORTIFY_SOURCE=2       : Buffer overflow detection
# ------------------------------------------------------------------------------
CFLAGS      := -std=c99 -Wall -Wextra -Werror \
               -Wshadow -Wconversion -Wstrict-prototypes \
               -fstack-protector-strong -D_FORTIFY_SOURCE=2 \
               $(INCLUDES)

# ------------------------------------------------------------------------------
# Build Profiles
# ------------------------------------------------------------------------------
# Default to Release build
BUILD_TYPE ?= release

ifeq ($(BUILD_TYPE),debug)
    CFLAGS += -O0 -g3 -DDEBUG
else
    CFLAGS += -O2 -DNDEBUG
endif

# ==============================================================================
# Build Rules
# ==============================================================================

.PHONY: all clean check help install

all: $(BUILD_DIR)/$(TARGET)

# Link the target
$(BUILD_DIR)/$(TARGET): $(OBJS)
	@echo "  [LINK]    $@"
	@$(CC) $(CFLAGS) $(OBJS) -o $@ $(LIBS)
ifeq ($(BUILD_TYPE),release)
	@echo "  [STRIP]   $@"
	@$(STRIP) $@
endif
	@echo "  [SUCCESS] Built target: $@"

# Compile source files to object files
$(BUILD_DIR)/%.o: $(SRC_DIR)/%.c
	@mkdir -p $(dir $@)
	@echo "  [CC]      $<"
	@$(CC) $(CFLAGS) -MMD -MP -c $< -o $@

# Static Analysis (Optional, requires cppcheck)
check:
	@echo "  [CHECK]   Running static analysis..."
	@cppcheck --enable=all --inconclusive --std=c99 $(SRCS)

# Clean build artifacts
clean:
	@echo "  [CLEAN]   Removing build artifacts..."
	@rm -rf $(BUILD_DIR)

# Install to system (Optional)
install: all
	@echo "  [INSTALL] Installing to /usr/local/bin..."
	@sudo cp $(BUILD_DIR)/$(TARGET) /usr/local/bin/

# Help message
help:
	@echo "Usage:"
	@echo "  make                 : Build Release version (Default)"
	@echo "  make BUILD_TYPE=debug: Build Debug version (with symbols)"
	@echo "  make clean           : Remove build files"
	@echo "  make check           : Run static code analysis (needs cppcheck)"
	@echo "  make install         : Install binary to /usr/local/bin"

# Include dependency files (auto-generated)
-include $(DEPS)