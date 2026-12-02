# Needs arm-none-eabi-gcc to build and pyocd (with the Puya PY32F0 pack) to
# flash over SWD:
#
#   brew install arm-none-eabi-gcc arm-none-eabi-binutils
#   uv tool install pyocd && pyocd pack install PY32F002Bx5
#
# Flashing uses a slow SWD clock and connects under reset: at the default
# clock the write failed part-way with an SWD ACK error on the prototype.
#
#   make          build build/tree.elf and build/tree.bin
#   make flash    program the board through a CMSIS-DAP probe
#   make program  programming station: press the spring-pin probe on a board,
#                 it programs and checks it and says when to let go (needs uv)
#   make diagnose show what the probe sees on the SWD wires, once a second
#
# Bring-up build that lights up straight after reset, without a long press:
#
#   make clean flash EXTRA_CFLAGS=-DSTART_ON

CROSS  ?= arm-none-eabi-
TARGET ?= py32f002bx5
BUILD  := build

CFLAGS  := -mcpu=cortex-m0plus -mthumb -Os -g -std=gnu11 -Wall -Wextra -Wno-override-init \
           -ffreestanding -ffunction-sections -fdata-sections \
           -fno-tree-loop-distribute-patterns
LDFLAGS := -nostdlib -T py32f002bx5.ld -Wl,--gc-sections -Wl,-Map=$(BUILD)/tree.map

all: $(BUILD)/tree.bin

$(BUILD)/tree.elf: main.c py32f002b.h py32f002bx5.ld Makefile
	@mkdir -p $(BUILD)
	$(CROSS)gcc $(CFLAGS) $(EXTRA_CFLAGS) $(LDFLAGS) main.c -o $@
	$(CROSS)size $@

$(BUILD)/tree.bin: $(BUILD)/tree.elf
	$(CROSS)objcopy -O binary $< $@

flash: $(BUILD)/tree.elf
	pyocd flash -t $(TARGET) -f 200k -O connect_mode=under-reset $<

program: $(BUILD)/tree.bin
	./program.py --debug-log $(BUILD)/program.log $<

diagnose:
	./program.py --diagnose

clean:
	rm -rf $(BUILD)

.PHONY: all flash program diagnose clean
