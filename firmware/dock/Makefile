# apt install gcc-arm-none-eabi libnewlib-arm-none-eabi
CC = arm-none-eabi-gcc
CFLAGS = -mcpu=cortex-m0plus -mthumb -Os -g -std=c11 -Wall -Wextra -Werror -ffunction-sections -ffreestanding -fno-tree-loop-distribute-patterns
build/dock.elf: main.c logic.c start.c logic.h config.h stm32g0b1.h link.ld Makefile
	mkdir -p build
	$(CC) $(CFLAGS) -T link.ld -nostartfiles --specs=nano.specs -Wl,--gc-sections main.c logic.c start.c -o $@
	arm-none-eabi-size $@
config.h: gen_config.py ../../scripts/sled_config.py ../../scripts/dock_logic.py ../../hardware/dock/build_schematic.py
	python3 gen_config.py
