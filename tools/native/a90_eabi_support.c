/* Self-contained ARM EABI runtime helpers for the offline factory bridge.
 *
 * The bridge is linked -nostdlib against three exact target libraries and then
 * audited for self-containment: every undefined dynamic symbol must be resolved
 * by those libraries (build_a90_factory_bridge.py:audit). The i.MX6 Cortex-A9
 * has no hardware integer divide, so the compiler lowers an unsigned division by
 * a runtime divisor to a libgcc call (__aeabi_uidiv). libgcc is not linked, so
 * that would appear as an unexpected import. Defining the helper here, with
 * hidden visibility, resolves the reference inside the shared object at link time
 * (it never enters .dynsym and adds no dependency) with identical behaviour.
 *
 * Implemented with shift/subtract only - no C '/' or '%' - so this translation
 * unit does not itself emit __aeabi_uidiv. Must be compiled with unwind tables
 * disabled, like the rest of the bridge.
 */

__attribute__((visibility("hidden")))
unsigned __aeabi_uidiv(unsigned numerator, unsigned denominator)
{
    if (denominator == 0u) {
        return 0xffffffffu; /* libgcc leaves this undefined; avoid a trap */
    }
    unsigned quotient = 0u;
    unsigned remainder = 0u;
    int bit;
    for (bit = 31; bit >= 0; --bit) {
        remainder = (remainder << 1) | ((numerator >> bit) & 1u);
        if (remainder >= denominator) {
            remainder -= denominator;
            quotient |= (1u << bit);
        }
    }
    return quotient;
}
