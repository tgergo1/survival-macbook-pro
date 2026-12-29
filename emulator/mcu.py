"""The dock's microcontroller: firmware/dock/build/dock.elf runs instruction by instruction on an emulated Cortex-M0+ (Unicorn),
with the parts of the STM32G0B1 that the firmware uses around it.

Register addresses and bits come from firmware/dock/stm32g0b1.h, which was made from ST's own chip description. How each
part behaves was written for this emulator from ST's reference manual; anything the firmware does that this model does not
know raises an error instead of being ignored.

Time: an instruction counts 1.3 cycles (Cortex-M0+ average), waiting on a peripheral takes as long as the peripheral does."""
import re
import struct
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import UC_ARCH_ARM, UC_HOOK_MEM_INVALID, UC_MODE_MCLASS, UC_MODE_THUMB, Uc, UcError
from unicorn.arm_const import UC_ARM_REG_MSP, UC_ARM_REG_PC, UC_CPU_ARM_CORTEX_M0

FW = Path(__file__).resolve().parents[1] / "firmware/dock"
HZ = 16_000_000
POLL = 10                       # cycles one turn of a waiting loop takes
SLICE = 500                     # instructions run at a time


def header():
    """{'I2C_CR1_PE': value}, {'I2C': {offset: 'CR1'}}, {'I2C1': address} from the firmware's register header."""
    bits, regs, base, cur = {}, {}, {}, {}
    for ln in (FW / "stm32g0b1.h").read_text().splitlines():
        if m := re.match(r"#define (\w+) \(1u << (\d+)\)", ln):
            bits[m[1]] = 1 << int(m[2])
        elif m := re.match(r"#define (\w+_Pos) (\d+)", ln):
            bits[m[1]] = int(m[2])
        elif m := re.match(r"#define (\w+) \(\((\w+)_t \*\)(0x\w+)\)", ln):
            base[m[1]] = (m[2], int(m[3], 16))
        elif m := re.match(r"\s+volatile uint32_t (\w+);\s+/\* (0x\w+)", ln):
            cur[int(m[2], 16)] = m[1]
        elif m := re.match(r"\} (\w+)_t;", ln):
            regs[m[1]], cur = cur, {}
    return bits, regs, base


B, REGS, BASE = header()


class Unknown(Exception):
    pass


class I2C:
    """Master only, 7-bit addresses, with AUTOEND or a repeated start after TC: what the firmware uses."""

    def __init__(self, mcu, name):
        self.m, self.name, self.bus = mcu, name, {}
        self.stuck = 0                                         # a fault to try: a chip holds the data line low until it has seen so many clocks
        self.reset()

    def reset(self):
        self.cr1 = self.cr2 = self.timing = 0
        self.flags, self.left, self.busy_until, self.dev, self.pending, self.rx = 0, 0, 0, None, None, 0
        self.open = False

    def byte_cycles(self):
        t = self.timing
        one = ((t & 255) + 1 + (t >> 8 & 255) + 1) * ((t >> 28) + 1) + 6          # + synchronisation of the clock line
        return 9 * one

    def after(self, cycles, what):
        self.busy_until, self.pending = self.m.now + cycles, what

    def settle(self):
        if self.pending and self.m.now >= self.busy_until:
            p, self.pending = self.pending, None
            p()

    def _start(self):
        addr, read = self.cr2 >> 1 & 0x7F, bool(self.cr2 & B["I2C_CR2_RD_WRN"])
        self.left, self.read_ = self.cr2 >> B["I2C_CR2_NBYTES_Pos"] & 255, read
        dev = self.bus.get(addr)
        if self.stuck:                                         # the line is not free: no start condition, and no error either
            return
        self.open = True

        def addressed():
            self.cr2 &= ~B["I2C_CR2_START"]
            if dev is None or not dev.start(read):
                self.flags |= B["I2C_ISR_NACKF"]
                self.after(20, self._stop)
                return
            self.dev = dev
            self._next()
        self.after(self.byte_cycles(), addressed)

    def _next(self):
        if self.left == 0:
            if self.cr2 & B["I2C_CR2_AUTOEND"]:
                self.after(20, self._stop)
            else:
                self.flags |= B["I2C_ISR_TC"]
        elif self.read_:
            def got():
                self.rx = self.dev.read()
                self.flags |= B["I2C_ISR_RXNE"]
            self.after(self.byte_cycles(), got)
        else:
            self.flags |= B["I2C_ISR_TXIS"]

    def _stop(self):
        if self.dev:
            self.dev.stop()
        self.dev, self.open = None, False
        self.flags |= B["I2C_ISR_STOPF"]

    def read(self, r):
        self.settle()
        if r == "ISR":
            if not self.flags and self.pending:                 # nothing to see yet: the program would ask again and again until there is
                self.m.waited += max(0, self.busy_until - self.m.now)
                self.m.now = max(self.m.now, self.busy_until)
                self.settle()
            return self.flags | (B["I2C_ISR_BUSY"] if self.open else 0)
        if r == "RXDR":
            if not self.flags & B["I2C_ISR_RXNE"]:
                raise Unknown(f"{self.name}: read without a byte")
            self.flags &= ~B["I2C_ISR_RXNE"]
            v, self.left = self.rx, self.left - 1
            self._next()
            return v
        return {"CR1": self.cr1, "CR2": self.cr2, "TIMINGR": self.timing}[r]

    def write(self, r, v):
        self.settle()
        if r == "CR1":
            if self.cr1 & 1 and not v & 1:                      # disabled: state machine and flags reset, bus released
                if self.dev:
                    self.dev.stop()
                self.flags, self.pending, self.dev, self.open = 0, None, None, False
            self.cr1 = v
        elif r == "CR2":
            self.cr2 = v
            if v & B["I2C_CR2_START"]:
                if not self.cr1 & 1 or not self.timing:
                    raise Unknown(f"{self.name}: start while disabled or without timing")
                self.flags &= ~B["I2C_ISR_TC"]
                self._start()
        elif r == "TIMINGR":
            if self.cr1 & 1:
                raise Unknown(f"{self.name}: timing changed while enabled")
            self.timing = v
        elif r == "ICR":
            self.flags &= ~(v & 0x3F38)
        elif r == "TXDR":
            if not self.flags & B["I2C_ISR_TXIS"]:
                raise Unknown(f"{self.name}: written without room")
            self.flags &= ~B["I2C_ISR_TXIS"]

            def sent():
                if self.dev.write(v & 255):
                    self.left -= 1
                    self._next()
                else:
                    self.flags |= B["I2C_ISR_NACKF"]
                    self.after(20, self._stop)
            self.after(self.byte_cycles(), sent)
        else:
            raise Unknown(f"{self.name}: {r}")


class Mcu:
    """pins(mcu): called when an output changes. volts(net pin): voltage at an input. serial_out(byte), serial_in: bytearray."""

    def __init__(self, volts, changed=lambda: None, elf=FW / "build/dock.elf"):
        self.volts, self.changed = volts, changed
        self.serial_in, self.serial_out = bytearray(), lambda b: None
        with open(elf, "rb") as f:
            e = ELFFile(f)
            self.image = [(s["p_paddr"], s.data()) for s in e.iter_segments() if s["p_type"] == "PT_LOAD" and s["p_filesz"]]
            self.symbols = {s.name: s["st_value"] for s in e.get_section_by_name(".symtab").iter_symbols()}
        self.i2c = {"I2C1": I2C(self, "I2C1"), "I2C2": I2C(self, "I2C2")}
        self.now = 0                                           # cycles of the 16 MHz clock since power came
        self.resets, self.powered, self.hang = [], False, False
        self.used = 0                                          # cycles the last tick took

    # ---------------------------------------------------------------- power and reset
    def power(self, on):
        if on and not self.powered:
            self.powered = True
            self.now = 0
            self.restart("power")
        elif not on and self.powered:
            self.powered = False
            self._clear()
            self.changed()

    def _clear(self):
        self.reg = {}
        for p in "ABCDF":
            self.reg[f"GPIO{p}", "MODER"] = 0xFFFFFFFF if p != "A" else 0xEBFFFFFF
        for q in self.i2c.values():
            q.reset()
        self.adc_ready, self.adc_done, self.adc_ch = 0, 0, None
        self.adc_flags = 0
        self.tx, self.rx, self.tx_free, self.rx_next, self.overrun = [], [], 0, 0, False
        self.tick_at, self.uif = None, False
        self.fell, self.was = 0, {}                            # EXTI: falls seen, level of each watched pin
        self.dog, self.dog_len = None, None

    def restart(self, why):
        self.resets.append((self.now / HZ, why))
        memory = bytes(self.uc.mem_read(0x20000000, 144 << 10)) if why == "watchdog" else None      # a reset leaves the memory as it is, switching off does not
        self._clear()
        self.reg["RCC", "CSR"] = B["RCC_CSR_IWDGRSTF" if memory else "RCC_CSR_PWRRSTF"]
        uc = self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        uc.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M0)
        uc.mem_map(0x08000000, 128 << 10)
        uc.mem_map(0x20000000, 144 << 10)
        for a, d in self.image:
            uc.mem_write(a, d)
        if memory:
            uc.mem_write(0x20000000, memory)
        self.error = None
        for base, size in ((0x40000000, 0x24000), (0x50000000, 0x2000), (0xE000E000, 0x1000)):
            uc.mmio_map(base, size, self._read, base, self._write, base)
        uc.hook_add(UC_HOOK_MEM_INVALID, self._stray)
        sp, pc = struct.unpack("<II", bytes(uc.mem_read(0x08000000, 8)))
        uc.reg_write(UC_ARM_REG_MSP, sp)
        self.pc = pc & ~1
        self.changed()

    def _stray(self, uc, access, address, size, value, _):
        self.error = Unknown(f"access outside memory: {address:#x}")
        return False

    # ---------------------------------------------------------------- registers
    def _find(self, addr):
        for name, (kind, base) in BASE.items():
            if base <= addr < base + 0x400 and addr - base in REGS[kind]:
                return name, kind, REGS[kind][addr - base]
        raise Unknown(f"register {addr:#x} is not modelled")

    def _guard(self, f, *a):
        try:
            return f(*a) or 0
        except Unknown as e:
            self.error = self.error or e
            self.uc.emu_stop()
            return 0

    def _read(self, uc, off, size, base):
        self.now += POLL
        self.waited += POLL
        return self._guard(self._get, base + off)

    def _write(self, uc, off, size, value, base):
        self.now += 2
        self.waited += 2
        self._guard(self._put, base + off, value)

    def clocked(self, name):
        bus = {"I2C1": ("APBENR1", "RCC_APBENR1_I2C1EN"), "I2C2": ("APBENR1", "RCC_APBENR1_I2C2EN"), "TIM3": ("APBENR1", "RCC_APBENR1_TIM3EN"), "TIM6": ("APBENR1", "RCC_APBENR1_TIM6EN"),
               "DAC": ("APBENR1", "RCC_APBENR1_DAC1EN"), "ADC": ("APBENR2", "RCC_APBENR2_ADCEN"), "USART1": ("APBENR2", "RCC_APBENR2_USART1EN"), "SYSCFG": ("APBENR2", "RCC_APBENR2_SYSCFGEN"),
               **{f"GPIO{p}": ("IOPENR", f"RCC_IOPENR_GPIO{p}EN") for p in "ABCDF"}}.get(name)
        return bus is None or self.reg.get(("RCC", bus[0]), 0) & B[bus[1]]

    def _get(self, addr):
        if addr >= 0xE0000000:
            raise Unknown(f"core register {addr:#x} read")
        name, kind, r = self._find(addr)
        if not self.clocked(name):
            raise Unknown(f"{name} used without its clock")
        if kind == "I2C":
            return self.i2c[name].read(r)
        if kind == "GPIO" and r == "IDR":
            p = name[-1]
            return sum(1 << n for n in range(16) if self._level(p, n))
        if name == "TIM6" and r == "SR":
            self._timers()
            return int(self.uif)
        if name == "EXTI" and r == "FPR1":
            return self.fell
        if name == "ADC":
            if r == "ISR":
                f = self.adc_flags
                if self.adc_done:                               # as for I2C: skip the waiting
                    self.waited += max(0, self.adc_done - self.now)
                    self.now = max(self.now, self.adc_done)
                    f |= B["ADC_ISR_EOC"] | B["ADC_ISR_EOS"]
                return f
            if r == "DR":
                self.adc_done = 0
                return self.adc_value
        if name == "USART1":
            self._uart()
            if r == "ISR":
                return (B["USART_ISR_RXFNE"] if self.rx else 0) | (B["USART_ISR_TXFNF"] if len(self.tx) < 8 else 0) | (B["USART_ISR_ORE"] if self.overrun else 0)
            if r == "RDR":
                return self.rx.pop(0) if self.rx else 0
        return self.reg.get((name, r), 0)

    def _put(self, addr, v):
        if addr >= 0xE0000000:
            if addr not in (0xE000E100, 0xE000E280):
                raise Unknown(f"core register {addr:#x} written")
            return
        name, kind, r = self._find(addr)
        if not self.clocked(name):
            raise Unknown(f"{name} used without its clock")
        key = (name, r)
        if kind == "I2C":
            self.i2c[name].write(r, v)
        elif kind == "GPIO":
            if r == "BSRR":
                o, before = self.reg.get((name, "ODR"), 0), {bus: self.drive(p, scl) for (p, _), (bus, scl) in self.LINES.items()}
                new = (o & ~(v >> 16)) | (v & 0xFFFF)
                self.reg[name, "ODR"] = new
                self._clocks(before)
                if new != o:
                    self.changed()
            else:
                self.reg[key] = v
                if r in ("MODER", "ODR"):
                    self.changed()
        elif name == "ADC":
            if r == "ISR":
                self.adc_flags &= ~v | B["ADC_ISR_ADRDY"]
                if v & B["ADC_ISR_EOC"]:
                    self.adc_done = 0
            elif r == "CHSELR":
                self.reg[key] = v
                self.adc_flags |= B["ADC_ISR_CCRDY"]
            elif r == "CR":
                if v & B["ADC_CR_ADEN"]:
                    self.adc_flags |= B["ADC_ISR_ADRDY"]
                if v & B["ADC_CR_ADSTART"]:
                    ch = self.reg.get(("ADC", "CHSELR"), 0)
                    if not self.adc_flags & B["ADC_ISR_ADRDY"] or ch.bit_count() != 1:
                        raise Unknown("ADC started while off, or without exactly one channel")
                    n = ch.bit_length() - 1
                    if n > 7 or self._mode("A", n) != 3:
                        raise Unknown(f"ADC input {n} is not an analog pin")
                    self.adc_value = max(0, min(4095, round(self.volts("A", n) / 3.3 * 4095)))
                    self.adc_done = self.now + (173 * 2)
                self.reg[key] = v & ~(B["ADC_CR_ADCAL"] | B["ADC_CR_ADSTART"])
            else:
                self.reg[key] = v
        elif name == "USART1":
            self._uart()
            if r == "TDR":
                self.tx.append(v & 255)
                if len(self.tx) == 1:
                    self.tx_free = self.now + self._char()
            elif r == "ICR":
                self.overrun = self.overrun and not v & B["USART_ICR_ORECF"]
            else:
                self.reg[key] = v
        elif name == "EXTI":
            if r == "FPR1":
                self.fell &= ~v
            else:
                self.reg[key] = v
                self.was = {}
                self.watch()
        elif name == "TIM6":
            self.reg[key] = v
            if r == "SR":
                self._timers()
                self.uif = self.uif and bool(v & 1)
            if r == "CR1" and v & 1 and self.tick_at is None:
                self.tick_at = self.now + self._period()
        elif name == "IWDG":
            if r == "KR" and v & 0xFFFF == 0xCCCC:
                self.dog_len = 4 * 4096
                self.dog = self.now
            elif r == "KR" and v & 0xFFFF == 0xAAAA:
                self.dog = self.now
            else:
                self.reg[key] = v
            if self.dog is not None:
                self.dog_len = (4 << self.reg.get(("IWDG", "PR"), 0)) * (self.reg.get(("IWDG", "RLR"), 4095) + 1)
        else:
            self.reg[key] = v
            if name in ("DAC", "TIM3"):
                self.changed()

    def _period(self):
        return (self.reg.get(("TIM6", "PSC"), 0) + 1) * (self.reg.get(("TIM6", "ARR"), 65535) + 1)

    def _timers(self):
        while self.tick_at is not None and self.now >= self.tick_at:
            self.uif = True
            self.tick_at += self._period()

    def _char(self):
        return 10 * self.reg.get(("USART1", "BRR"), 1667)

    def _uart(self):
        while self.tx and self.now >= self.tx_free:
            self.serial_out(self.tx.pop(0))
            self.tx_free += self._char()
        if not self.reg.get(("USART1", "CR1"), 0) & 1:
            return
        while self.serial_in and self.now >= self.rx_next:
            b = self.serial_in.pop(0)
            self.rx_next = max(self.rx_next, self.now - self._char()) + self._char()
            if len(self.rx) < 8:
                self.rx.append(b)
            else:
                self.overrun = True

    # ---------------------------------------------------------------- pins
    def _mode(self, p, n):
        return self.reg.get((f"GPIO{p}", "MODER"), 0xFFFFFFFF) >> 2 * n & 3

    LINES = {("B", 9): ("I2C1", 8), ("B", 11): ("I2C2", 10)}        # data line: its bus, and the pin of the clock

    def _clocks(self, before):
        """Clocks that the program makes by hand on a bus whose data line is held low."""
        for (p, _), (bus, scl) in self.LINES.items():
            if self.i2c[bus].stuck and before[bus] == 0 and self.drive(p, scl) is None:
                self.i2c[bus].stuck -= 1

    def _level(self, p, n):
        if (p, n) in self.LINES and self.i2c[self.LINES[p, n][0]].stuck:
            return False
        if (p, n) in (("A", 8), ("B", 15), ("D", 0), ("D", 2)) and not self.reg.get(("SYSCFG", "CFGR1"), 0) & B[f"SYSCFG_CFGR1_UCPD{1 if p in 'AB' else 2}_STROBE"] and self.drive(p, n) is None:
            return False                                       # 5.1 kohm to ground for an empty battery, until the program takes them off
        d = self.drive(p, n)
        return bool(d) if d is not None else self.volts(p, n) > 1.65

    def drive(self, p, n):
        """What the chip drives a pin to: 0, 1, or None if it lets go."""
        if not self.powered or self._mode(p, n) != 1:
            return None
        v = self.reg.get((f"GPIO{p}", "ODR"), 0) >> n & 1
        return None if v and self.reg.get((f"GPIO{p}", "OTYPER"), 0) >> n & 1 else v

    def watch(self):
        """The board calls this when levels have changed: EXTI remembers every fall of a pin it was told to watch."""
        for n in range(16):
            if self.reg.get(("EXTI", "FTSR1"), 0) >> n & 1:
                if n > 3:
                    raise Unknown("EXTI: only pins 0 to 3 are modelled")
                v = self._level("ABCD"[self.reg.get(("EXTI", "EXTICR1"), 0) >> 8 * n & 7], n)
                if self.was.get(n) and not v:
                    self.fell |= 1 << n
                self.was[n] = v

    def dac(self):
        return self.reg.get(("DAC", "DHR12R1"), 0) / 4095 * 3.3 if self.powered and self.reg.get(("DAC", "CR"), 0) & 1 else None

    def pwm(self):
        """Duty of TIM3's first output."""
        return self.reg.get(("TIM3", "CCR1"), 0) / (self.reg.get(("TIM3", "ARR"), 0) + 1) if self.powered and self.reg.get(("TIM3", "CR1"), 0) & 1 else 0.0

    # ---------------------------------------------------------------- running
    def tick(self):
        """Wake at the next timer tick and run until the program sleeps again. Returns seconds since power came."""
        if not self.powered:
            return None
        if self.tick_at is not None:
            self.now = max(self.now, self.tick_at)
        begin = self.now
        if self.hang:                                           # a fault to try: the program is stuck
            self.now = begin + 80000
        while not self.hang:
            self.waited = 0
            try:
                self.uc.emu_start(self.pc | 1, 0xFFFFFFFE, count=SLICE)
            except UcError as e:
                raise self.error or Unknown(f"{e} at {self.uc.reg_read(UC_ARM_REG_PC):#x}") from None
            if self.error:
                raise self.error
            self.pc = self.uc.reg_read(UC_ARM_REG_PC)
            op = int.from_bytes(self.uc.mem_read(self.pc - 2, 2), "little")
            if op == 0xBF30:                                    # wfi
                self.now += max(0, SLICE // 4 - self.waited)
                self._timers()
                if self.uif:
                    continue                                    # the tick is due already: the core does not sleep
                break
            self.now += max(0, int(SLICE * 1.3) - self.waited)
            if self.dog is not None and self.now - self.dog > self.dog_len * HZ / 32000:
                break
        self.used = self.now - begin
        if self.dog is not None and self.now - self.dog > self.dog_len * HZ / 32000:
            self.hang = False
            self.restart("watchdog")
        return self.now / HZ
