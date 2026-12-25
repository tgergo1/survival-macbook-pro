/* Vector table and start-up. No interrupt handlers: main.c runs with interrupts masked and only wakes by them. */
#include <stdint.h>
extern uint32_t _sdata, _edata, _sidata, _sbss, _ebss, _estack;
int main(void);

__attribute__((noreturn)) void reset(void) {
    __asm volatile("cpsid i");
    for (uint32_t *s = &_sidata, *d = &_sdata; d < &_edata;) *d++ = *s++;
    for (uint32_t *d = &_sbss; d < &_ebss;) *d++ = 0;
    main();
    for (;;) {}
}

__attribute__((noreturn)) static void fault(void) {
    for (;;) {}                                          /* the watchdog restarts the chip */
}

__attribute__((section(".vectors"), used)) static void *const vectors[] = {&_estack, reset, fault, fault};
